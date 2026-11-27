#include "ota_update.h"
#include <stdatomic.h>
#include <stdlib.h>
#include <string.h>
#include "esp_app_desc.h"
#include "esp_app_format.h"
#include "esp_log.h"
#include "esp_ota_ops.h"
#include "esp_timer.h"

/* Kommt beim Bauen aus firmware/ota_password.txt (main/CMakeLists.txt). */
#ifndef BRILLE_OTA_PASSWORD
#define BRILLE_OTA_PASSWORD ""
#endif

#define CHUNK_SIZE 4096
#define BLOCK_AFTER_FAILURE_US (5 * 1000000LL)
/* So viele Bytes braucht es, um die App-Beschreibung im Image zu lesen. */
#define DESC_OFFSET (sizeof(esp_image_header_t) + sizeof(esp_image_segment_header_t))

static const char *TAG = "ota";
static const char s_password[] = BRILLE_OTA_PASSWORD;
static int64_t s_blocked_until_us;
static atomic_bool s_busy;

static void respond(httpd_req_t *req, const char *status, const char *message)
{
    httpd_resp_set_status(req, status);
    httpd_resp_set_type(req, "text/plain; charset=utf-8");
    httpd_resp_set_hdr(req, "Cache-Control", "no-store");
    httpd_resp_sendstr(req, message);
}

bool ota_update_authorized(httpd_req_t *req)
{
    const size_t len = sizeof(s_password) - 1;
    if (len == 0) {
        respond(req, "503 Service Unavailable", "OTA aus: Firmware wurde ohne ota_password.txt gebaut");
        return false;
    }
    const int64_t now = esp_timer_get_time();
    if (now < s_blocked_until_us) {
        respond(req, "429 Too Many Requests", "Falsches Passwort, 5 s warten");
        return false;
    }
    char given[65] = {0};
    unsigned mismatch = httpd_req_get_hdr_value_len(req, "X-OTA-Password") != len
        || httpd_req_get_hdr_value_str(req, "X-OTA-Password", given, sizeof(given)) != ESP_OK;
    /* Immer alle Zeichen vergleichen, damit die Laufzeit nichts verraet. */
    for (size_t i = 0; i < len; i++) mismatch |= (unsigned char)given[i] ^ (unsigned char)s_password[i];
    memset(given, 0, sizeof(given));
    if (mismatch) {
        s_blocked_until_us = now + BLOCK_AFTER_FAILURE_US;
        ESP_LOGW(TAG, "Update abgelehnt: falsches Passwort");
        respond(req, "403 Forbidden", "Falsches OTA-Passwort");
        return false;
    }
    return true;
}

/* Liest genau want Bytes. Kurze Funkpausen (Timeout) werden einige Male toleriert. */
static bool recv_exact(httpd_req_t *req, char *buf, size_t want)
{
    size_t got = 0;
    int timeouts = 0;
    while (got < want) {
        int n = httpd_req_recv(req, buf + got, want - got);
        if (n == HTTPD_SOCK_ERR_TIMEOUT && ++timeouts < 5) continue;
        if (n <= 0) return false;
        got += n;
        timeouts = 0;
    }
    return true;
}

/* Nur App-Images fuer diesen Chip und dieses Projekt, nicht etwa bootloader.bin. */
static const esp_app_desc_t *matching_app(const char *buf, size_t len)
{
    if (len < DESC_OFFSET + sizeof(esp_app_desc_t)) return NULL;
    const esp_image_header_t *image = (const esp_image_header_t *)buf;
    const esp_app_desc_t *app = (const esp_app_desc_t *)(buf + DESC_OFFSET);
    const esp_app_desc_t *running = esp_app_get_description();
    if (image->magic != ESP_IMAGE_HEADER_MAGIC || image->chip_id != CONFIG_IDF_FIRMWARE_CHIP_ID
        || app->magic_word != ESP_APP_DESC_MAGIC_WORD
        || strncmp(app->project_name, running->project_name, sizeof(app->project_name)) != 0)
        return NULL;
    return app;
}

bool ota_update_receive(httpd_req_t *req)
{
    if (atomic_exchange(&s_busy, true)) {
        respond(req, "503 Service Unavailable", "Es laeuft schon ein Update");
        return false;
    }
    const esp_partition_t *target = esp_ota_get_next_update_partition(NULL);
    const size_t total = req->content_len;
    char *buf = malloc(CHUNK_SIZE);
    esp_ota_handle_t handle = 0;
    bool begun = false;
    const char *status = "400 Bad Request", *problem = NULL;

    if (!target) {
        status = "503 Service Unavailable";
        problem = "Keine zweite App-Partition: einmal per USB mit der neuen Partitionstabelle flashen";
    } else if (!buf) {
        status = "503 Service Unavailable";
        problem = "Kein Speicher frei";
    } else if (total < DESC_OFFSET + sizeof(esp_app_desc_t) || total > target->size) {
        problem = "Dateigroesse passt nicht zu einer App (build/smart_glasses.bin)";
    } else if (esp_ota_begin(target, OTA_WITH_SEQUENTIAL_WRITES, &handle) != ESP_OK) {
        status = "500 Internal Server Error";
        problem = "Update konnte nicht beginnen";
    } else begun = true;

    ESP_LOGI(TAG, "Update: %u Bytes nach %s", (unsigned)total, target ? target->label : "-");
    size_t received = 0;
    while (!problem && received < total) {
        size_t want = total - received < CHUNK_SIZE ? total - received : CHUNK_SIZE;
        if (!recv_exact(req, buf, want)) { problem = "Upload abgebrochen"; break; }
        if (received == 0) {
            const esp_app_desc_t *app = matching_app(buf, want);
            if (!app) { problem = "Keine Firmware fuer diese Brille (falsche Datei?)"; break; }
            ESP_LOGI(TAG, "Neue Firmware: %.32s vom %.16s %.16s", app->version, app->date, app->time);
        }
        if (esp_ota_write(handle, buf, want) != ESP_OK) {
            status = "500 Internal Server Error";
            problem = "Schreiben in den Flash fehlgeschlagen";
            break;
        }
        received += want;
    }
    if (!problem) {
        begun = false; /* esp_ota_end gibt den Handle in jedem Fall frei */
        if (esp_ota_end(handle) != ESP_OK) problem = "Image unvollstaendig oder beschaedigt";
        else if (esp_ota_set_boot_partition(target) != ESP_OK) {
            status = "500 Internal Server Error";
            problem = "Neue Firmware konnte nicht gewaehlt werden";
        }
    }
    if (begun) esp_ota_abort(handle);
    free(buf);

    if (problem) {
        ESP_LOGW(TAG, "Update fehlgeschlagen: %s", problem);
        respond(req, status, problem);
        atomic_store(&s_busy, false);
        return false;
    }
    ESP_LOGI(TAG, "Update in %s gespeichert, Neustart folgt", target->label);
    respond(req, "200 OK", "Update gespeichert, Brille startet neu");
    return true; /* s_busy bleibt gesetzt: bis zum Neustart kein zweites Update */
}

void ota_update_confirm(void)
{
    const esp_partition_t *running = esp_ota_get_running_partition();
    esp_ota_img_states_t state;
    if (esp_ota_get_state_partition(running, &state) != ESP_OK || state != ESP_OTA_IMG_PENDING_VERIFY) return;
    if (esp_ota_mark_app_valid_cancel_rollback() == ESP_OK)
        ESP_LOGI(TAG, "Neue Firmware in %s bestaetigt, kein Rollback mehr", running->label);
    else
        ESP_LOGW(TAG, "Neue Firmware konnte nicht bestaetigt werden");
}
