#include "wifi_manager.h"

#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "esp_check.h"
#include "esp_event.h"
#include "esp_log.h"
#include "esp_netif.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/event_groups.h"
#include "freertos/task.h"
#include "mdns.h"
#include "nvs_flash.h"

#define STA_GOT_IP_BIT       BIT0
#define STA_DISCONNECTED_BIT BIT1
#define READY_BIT            BIT2

#define AP_PASSWORD_MIN_LENGTH 8
#define STA_RETRY_PAUSE_MS     500
#define AP_START_RETRY_MS      5000

_Static_assert(sizeof(CONFIG_WIFI_MANAGER_AP_SSID) > 1,
               "WIFI_MANAGER_AP_SSID darf nicht leer sein");
_Static_assert(sizeof(CONFIG_WIFI_MANAGER_AP_PASSWORD) == 1 ||
                   sizeof(CONFIG_WIFI_MANAGER_AP_PASSWORD) > AP_PASSWORD_MIN_LENGTH,
               "WIFI_MANAGER_AP_PASSWORD braucht mindestens 8 Zeichen oder muss leer sein");

static const char *TAG = "wifi_manager";

static EventGroupHandle_t s_events;
static esp_netif_t *s_ap_netif;
static volatile wifi_manager_mode_t s_mode = WIFI_MANAGER_MODE_NONE;
static volatile uint32_t s_ip_addr;
static volatile uint8_t s_disconnect_reason;
static bool s_wifi_started;

static void on_event(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        const wifi_event_sta_disconnected_t *event = data;
        s_disconnect_reason = event->reason;
        xEventGroupSetBits(s_events, STA_DISCONNECTED_BIT);
    } else if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        const ip_event_got_ip_t *event = data;
        s_ip_addr = event->ip_info.ip.addr;
        xEventGroupSetBits(s_events, STA_GOT_IP_BIT);
    }
}

static esp_err_t ensure_wifi_started(void)
{
    if (!s_wifi_started) {
        ESP_RETURN_ON_ERROR(esp_wifi_start(), TAG, "esp_wifi_start");
        s_wifi_started = true;
    }
    return ESP_OK;
}

static void log_ip(const char *prefix)
{
    char text[16];
    if (wifi_manager_get_ip(text, sizeof(text))) {
        ESP_LOGI(TAG, "%s, IP %s", prefix, text);
    }
}

static void set_active_network(wifi_manager_mode_t mode)
{
    s_mode = mode;
    xEventGroupSetBits(s_events, READY_BIT);
}

static void clear_active_network(void)
{
    s_mode = WIFI_MANAGER_MODE_NONE;
    xEventGroupClearBits(s_events, READY_BIT);
}

// Versucht das Standardnetz. mode ist WIFI_MODE_STA oder, wenn das eigene Netz
// parallel weiterlaufen soll, WIFI_MODE_APSTA.
static bool connect_station(wifi_mode_t mode)
{
    wifi_config_t config = {0};
    strlcpy((char *)config.sta.ssid, CONFIG_WIFI_MANAGER_STA_SSID, sizeof(config.sta.ssid));
    strlcpy((char *)config.sta.password, CONFIG_WIFI_MANAGER_STA_PASSWORD,
            sizeof(config.sta.password));
    config.sta.threshold.authmode =
        config.sta.password[0] != '\0' ? WIFI_AUTH_WPA2_PSK : WIFI_AUTH_OPEN;
    config.sta.sae_pwe_h2e = WPA3_SAE_PWE_BOTH;
    config.sta.pmf_cfg.capable = true;
    config.sta.pmf_cfg.required = false;

    esp_err_t err = esp_wifi_set_mode(mode);
    if (err == ESP_OK) err = esp_wifi_set_config(WIFI_IF_STA, &config);
    if (err == ESP_OK) err = ensure_wifi_started();
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "WLAN-Station konnte nicht gestartet werden: %s", esp_err_to_name(err));
        return false;
    }

    xEventGroupClearBits(s_events, STA_GOT_IP_BIT | STA_DISCONNECTED_BIT);

    const TickType_t total = pdMS_TO_TICKS(CONFIG_WIFI_MANAGER_STA_TIMEOUT_MS);
    const TickType_t started_at = xTaskGetTickCount();
    bool connected = false;

    for (int attempt = 1; attempt <= CONFIG_WIFI_MANAGER_STA_MAX_ATTEMPTS; ++attempt) {
        TickType_t elapsed = xTaskGetTickCount() - started_at;
        if (attempt > 1 && elapsed >= total) {
            break;
        }

        ESP_LOGI(TAG, "Verbinde mit '%s' (Versuch %d/%d)", CONFIG_WIFI_MANAGER_STA_SSID, attempt,
                 CONFIG_WIFI_MANAGER_STA_MAX_ATTEMPTS);

        err = esp_wifi_connect();
        if (err == ESP_OK) {
            elapsed = xTaskGetTickCount() - started_at;
            TickType_t remaining = elapsed < total ? total - elapsed : 0;
            EventBits_t bits = xEventGroupWaitBits(
                s_events, STA_GOT_IP_BIT | STA_DISCONNECTED_BIT, pdFALSE, pdFALSE, remaining);

            if (bits & STA_GOT_IP_BIT) {
                connected = true;
                break;
            }
            if (!(bits & STA_DISCONNECTED_BIT)) {
                ESP_LOGW(TAG, "Zeitueberschreitung beim Verbinden mit '%s'",
                         CONFIG_WIFI_MANAGER_STA_SSID);
                break;
            }
            ESP_LOGW(TAG, "Verbindung fehlgeschlagen (Grund %d)", (int)s_disconnect_reason);
            xEventGroupClearBits(s_events, STA_DISCONNECTED_BIT);
        } else {
            ESP_LOGW(TAG, "esp_wifi_connect fehlgeschlagen: %s", esp_err_to_name(err));
        }
        vTaskDelay(pdMS_TO_TICKS(STA_RETRY_PAUSE_MS));
    }

    if (!connected) {
        esp_wifi_disconnect();
        return false;
    }

    if (mode == WIFI_MODE_APSTA) {
        // Standardnetz ist wieder da: das eigene Netz wird nicht mehr gebraucht.
        err = esp_wifi_set_mode(WIFI_MODE_STA);
        if (err != ESP_OK) {
            ESP_LOGE(TAG, "Wechsel in den Stationsmodus fehlgeschlagen: %s", esp_err_to_name(err));
        }
    }
    set_active_network(WIFI_MANAGER_MODE_STATION);
    log_ip("Verbunden mit dem Standardnetz");
    return true;
}

// Blockiert, solange die Verbindung zum Standardnetz steht.
static void wait_for_connection_loss(void)
{
    for (;;) {
        xEventGroupWaitBits(s_events, STA_DISCONNECTED_BIT, pdTRUE, pdFALSE, portMAX_DELAY);

        // Verspaetet eingetroffene Meldungen frueherer Versuche ignorieren.
        wifi_ap_record_t info;
        if (esp_wifi_sta_get_ap_info(&info) != ESP_OK) {
            break;
        }
    }
    ESP_LOGW(TAG, "Verbindung zum Standardnetz verloren (Grund %d)", (int)s_disconnect_reason);
    clear_active_network();
}

static esp_err_t start_access_point(void)
{
    wifi_config_t config = {
        .ap = {
            .channel = CONFIG_WIFI_MANAGER_AP_CHANNEL,
            .max_connection = CONFIG_WIFI_MANAGER_AP_MAX_CONNECTIONS,
            .authmode = WIFI_AUTH_WPA2_PSK,
            .pmf_cfg = {
                .required = false,
            },
        },
    };
    strlcpy((char *)config.ap.ssid, CONFIG_WIFI_MANAGER_AP_SSID, sizeof(config.ap.ssid));
    strlcpy((char *)config.ap.password, CONFIG_WIFI_MANAGER_AP_PASSWORD,
            sizeof(config.ap.password));
    config.ap.ssid_len = strlen((const char *)config.ap.ssid);
    if (config.ap.password[0] == '\0') {
        config.ap.authmode = WIFI_AUTH_OPEN;
    }

    ESP_RETURN_ON_ERROR(esp_wifi_set_mode(WIFI_MODE_AP), TAG, "esp_wifi_set_mode");
    ESP_RETURN_ON_ERROR(esp_wifi_set_config(WIFI_IF_AP, &config), TAG, "esp_wifi_set_config");
    ESP_RETURN_ON_ERROR(ensure_wifi_started(), TAG, "ensure_wifi_started");

    esp_netif_ip_info_t ip_info;
    ESP_RETURN_ON_ERROR(esp_netif_get_ip_info(s_ap_netif, &ip_info), TAG, "esp_netif_get_ip_info");
    s_ip_addr = ip_info.ip.addr;

    set_active_network(WIFI_MANAGER_MODE_ACCESS_POINT);
    ESP_LOGW(TAG, "Standardnetz nicht erreichbar, eigenes Netz '%s' (%s) gestartet",
             CONFIG_WIFI_MANAGER_AP_SSID,
             config.ap.authmode == WIFI_AUTH_OPEN ? "offen" : "WPA2");
    log_ip("Eigenes Netz aktiv");
    return ESP_OK;
}

// Macht den ESP im Standardnetz und im eigenen Netz als <Name>.local bekannt,
// damit der Laptop ihn ohne IP-Adresse findet. Ein Fehler hier ist nicht
// schlimm: Der Stream laeuft trotzdem, nur muss man dann die IP angeben.
static void start_mdns(void)
{
    esp_err_t err = mdns_init();
    if (err == ESP_OK) {
        err = mdns_hostname_set(CONFIG_WIFI_MANAGER_HOSTNAME);
    }
    if (err == ESP_OK) {
        err = mdns_instance_name_set("Ampel-ESP Kamera");
    }
    if (err == ESP_OK) {
        ESP_LOGI(TAG, "Erreichbar als %s.local", CONFIG_WIFI_MANAGER_HOSTNAME);
    } else {
        ESP_LOGW(TAG, "mDNS nicht verfuegbar (%s), ESP nur ueber seine IP erreichbar",
                 esp_err_to_name(err));
    }
}

static bool access_point_in_use(void)
{
    wifi_sta_list_t clients;
    return esp_wifi_ap_get_sta_list(&clients) != ESP_OK || clients.num > 0;
}

// Blockiert, bis das Standardnetz erneut versucht werden soll.
static void wait_before_station_retry(void)
{
#if CONFIG_WIFI_MANAGER_RETRY_STA_IN_AP_MODE
    for (;;) {
        vTaskDelay(pdMS_TO_TICKS(CONFIG_WIFI_MANAGER_RETRY_INTERVAL_S * 1000));
        if (!access_point_in_use()) {
            return;
        }
    }
#else
    vTaskSuspend(NULL);
#endif
}

static void manager_task(void *arg)
{
    const bool have_station = CONFIG_WIFI_MANAGER_STA_SSID[0] != '\0';
    bool access_point_up = false;

    if (!have_station) {
        ESP_LOGW(TAG, "Kein Standardnetz eingestellt (menuconfig: WLAN-Manager)");
    }

    for (;;) {
        if (have_station) {
            if (connect_station(access_point_up ? WIFI_MODE_APSTA : WIFI_MODE_STA)) {
                access_point_up = false;
                wait_for_connection_loss();
                continue;
            }
            if (access_point_up) {
                // Fehlgeschlagener Hintergrundversuch: wieder nur das eigene Netz.
                esp_wifi_set_mode(WIFI_MODE_AP);
            }
        }

        if (!access_point_up) {
            if (start_access_point() != ESP_OK) {
                ESP_LOGE(TAG, "Eigenes Netz konnte nicht gestartet werden");
                vTaskDelay(pdMS_TO_TICKS(AP_START_RETRY_MS));
                continue;
            }
            access_point_up = true;
        }

        wait_before_station_retry();
    }
}

esp_err_t wifi_manager_start(void)
{
    if (s_events != NULL) {
        return ESP_ERR_INVALID_STATE;
    }

    esp_err_t err = nvs_flash_init();
    if (err == ESP_ERR_NVS_NO_FREE_PAGES || err == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_RETURN_ON_ERROR(nvs_flash_erase(), TAG, "nvs_flash_erase");
        err = nvs_flash_init();
    }
    ESP_RETURN_ON_ERROR(err, TAG, "nvs_flash_init");

    ESP_RETURN_ON_ERROR(esp_netif_init(), TAG, "esp_netif_init");
    err = esp_event_loop_create_default();
    if (err != ESP_OK && err != ESP_ERR_INVALID_STATE) {
        ESP_RETURN_ON_ERROR(err, TAG, "esp_event_loop_create_default");
    }

    s_events = xEventGroupCreate();
    ESP_RETURN_ON_FALSE(s_events != NULL, ESP_ERR_NO_MEM, TAG, "xEventGroupCreate");

    esp_netif_t *sta_netif = esp_netif_create_default_wifi_sta();
    ESP_RETURN_ON_FALSE(sta_netif != NULL, ESP_FAIL, TAG, "esp_netif_create_default_wifi_sta");
    // Unter diesem Namen taucht der ESP auch in der Geraeteliste des Routers auf.
    ESP_RETURN_ON_ERROR(esp_netif_set_hostname(sta_netif, CONFIG_WIFI_MANAGER_HOSTNAME), TAG,
                        "esp_netif_set_hostname");
    s_ap_netif = esp_netif_create_default_wifi_ap();
    ESP_RETURN_ON_FALSE(s_ap_netif != NULL, ESP_FAIL, TAG, "esp_netif_create_default_wifi_ap");
    start_mdns();

    wifi_init_config_t init_config = WIFI_INIT_CONFIG_DEFAULT();
    ESP_RETURN_ON_ERROR(esp_wifi_init(&init_config), TAG, "esp_wifi_init");
    // Zugangsdaten stehen nur in der Firmware, nicht im Flash-Speicher des WLAN-Treibers.
    ESP_RETURN_ON_ERROR(esp_wifi_set_storage(WIFI_STORAGE_RAM), TAG, "esp_wifi_set_storage");
    // Ohne Stromsparmodus laeuft der Kamerastream deutlich fluessiger.
    ESP_RETURN_ON_ERROR(esp_wifi_set_ps(WIFI_PS_NONE), TAG, "esp_wifi_set_ps");

    ESP_RETURN_ON_ERROR(esp_event_handler_register(WIFI_EVENT, WIFI_EVENT_STA_DISCONNECTED,
                                                   &on_event, NULL),
                        TAG, "esp_event_handler_register(WIFI_EVENT)");
    ESP_RETURN_ON_ERROR(esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, &on_event, NULL),
                        TAG, "esp_event_handler_register(IP_EVENT)");

    ESP_RETURN_ON_FALSE(xTaskCreate(manager_task, "wifi_manager", 4096, NULL, 5, NULL) == pdPASS,
                        ESP_ERR_NO_MEM, TAG, "xTaskCreate");
    return ESP_OK;
}

bool wifi_manager_wait_ready(TickType_t timeout)
{
    if (s_events == NULL) {
        return false;
    }
    return (xEventGroupWaitBits(s_events, READY_BIT, pdFALSE, pdFALSE, timeout) & READY_BIT) != 0;
}

wifi_manager_mode_t wifi_manager_get_mode(void)
{
    return s_mode;
}

bool wifi_manager_get_ip(char *buffer, size_t size)
{
    if (buffer == NULL || s_mode == WIFI_MANAGER_MODE_NONE) {
        return false;
    }
    esp_ip4_addr_t ip = {.addr = s_ip_addr};
    int length = snprintf(buffer, size, IPSTR, IP2STR(&ip));
    return length > 0 && (size_t)length < size;
}
