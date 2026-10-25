/*
 * Smart Glasses - Firmware für den ESP32-S3
 *
 * Der ESP macht sein eigenes WLAN auf und schickt das Kamerabild als MJPEG-Stream an ein Handy oder
 * Notebook, das mit diesem WLAN verbunden ist. Dort läuft später die Ampelerkennung.
 * Zum Testen gibt es eine Webseite mit Livebild und Messwerten:
 *
 *   http://192.168.4.1/            Webseite (index.html)
 *   http://192.168.4.1/status      Messwerte als JSON
 *   http://192.168.4.1/speedtest   4 MB Download, damit die Webseite den Durchsatz messen kann
 *   http://192.168.4.1:81/stream   MJPEG-Stream
 */
#include <stdatomic.h>
#include <stdio.h>
#include "freertos/FreeRTOS.h"
#include "esp_camera.h"
#include "esp_event.h"
#include "esp_http_server.h"
#include "esp_log.h"
#include "esp_netif.h"
#include "esp_wifi.h"
#include "nvs_flash.h"

// Eigenes WLAN vom ESP. Der ESP hat darin immer die IP 192.168.4.1 (Standard bei ESP-IDF).
#define WIFI_SSID "ESP32S3-CAM"
#define WIFI_PASSWORD "esp32cam"  // WPA2 braucht mindestens 8 Zeichen
#define WIFI_CHANNEL 6

static const char *TAG = "glasses";

// Kamera-Einstellungen, die Pins sind die gleichen wie beim Seeed XIAO ESP32S3 Sense
static const camera_config_t CAMERA_CONFIG = {
    .pin_pwdn = -1, .pin_reset = -1, .pin_xclk = 10, .pin_sccb_sda = 40, .pin_sccb_scl = 39,
    .pin_d7 = 48, .pin_d6 = 11, .pin_d5 = 12, .pin_d4 = 14, .pin_d3 = 16, .pin_d2 = 18, .pin_d1 = 17, .pin_d0 = 15,
    .pin_vsync = 38, .pin_href = 47, .pin_pclk = 13,
    .xclk_freq_hz = 20000000,
    .pixel_format = PIXFORMAT_JPEG,     // die Kamera macht das JPEG selbst, der ESP schickt es nur weiter
    .frame_size = FRAMESIZE_VGA,        // 640x480
    .jpeg_quality = 12,                 // 0-63, kleiner = schöneres Bild, aber mehr Daten
    .fb_count = 2,                      // ein Bild wird aufgenommen, während das andere gesendet wird
    .fb_location = CAMERA_FB_IN_PSRAM,
    .grab_mode = CAMERA_GRAB_LATEST,    // immer das neueste Bild nehmen
};

// index.html wird beim Bauen in die Firmware eingebettet (siehe main/CMakeLists.txt)
extern const char index_html_start[] asm("_binary_index_html_start");
extern const char index_html_end[] asm("_binary_index_html_end");

// Messwerte: der Stream zählt Bilder und Bytes, app_main rechnet jede Sekunde alles neu aus
static atomic_uint s_frames, s_bytes;
static unsigned s_fps, s_kbps;
static int s_rssi;  // Signalstärke vom verbundenen Gerät in dBm, 0 = keins verbunden

// Eigenes WLAN (Access Point) starten
static void wifi_start(void)
{
    // Der WLAN-Treiber speichert Einstellungen und Kalibrierdaten im NVS (Flash).
    // Ist das NVS voll oder hat es ein altes Format, wird es gelöscht und neu angelegt.
    if (nvs_flash_init() != ESP_OK) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        ESP_ERROR_CHECK(nvs_flash_init());
    }
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    esp_netif_create_default_wifi_ap();

    wifi_init_config_t init_cfg = WIFI_INIT_CONFIG_DEFAULT();
    wifi_config_t cfg = {.ap = {.ssid = WIFI_SSID, .password = WIFI_PASSWORD, .channel = WIFI_CHANNEL,
                                .authmode = WIFI_AUTH_WPA2_PSK, .max_connection = 2}};
    ESP_ERROR_CHECK(esp_wifi_init(&init_cfg));
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_AP));
    ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_AP, &cfg));
    ESP_ERROR_CHECK(esp_wifi_start());
}

// GET / -> die Webseite
static esp_err_t index_handler(httpd_req_t *req)
{
    httpd_resp_set_type(req, "text/html; charset=utf-8");
    return httpd_resp_send(req, index_html_start, index_html_end - index_html_start);
}

// GET /status -> Messwerte als JSON, die Webseite fragt das jede Sekunde ab
static esp_err_t status_handler(httpd_req_t *req)
{
    char json[64];
    int len = snprintf(json, sizeof(json), "{\"rssi\":%d,\"fps\":%u,\"kbps\":%u}", s_rssi, s_fps, s_kbps);
    httpd_resp_set_type(req, "application/json");
    httpd_resp_set_hdr(req, "Cache-Control", "no-store");  // sonst zeigt der Browser alte Werte aus dem Cache
    return httpd_resp_send(req, json, len);
}

// GET /speedtest -> schickt 4 MB Nullen, die Zeit stoppt der Browser
static esp_err_t speedtest_handler(httpd_req_t *req)
{
    static char zeros[16 * 1024];  // 16 KB, wird 256 mal gesendet
    httpd_resp_set_type(req, "application/octet-stream");
    httpd_resp_set_hdr(req, "Cache-Control", "no-store");
    for (int i = 0; i < 256; i++) {
        if (httpd_resp_send_chunk(req, zeros, sizeof(zeros)) != ESP_OK) {
            return ESP_FAIL;  // Browser hat abgebrochen
        }
    }
    return httpd_resp_send_chunk(req, NULL, 0);  // ein leerer Chunk beendet die Antwort
}

// GET :81/stream -> MJPEG-Stream. Das ist einfach ein JPEG nach dem anderen in einer einzigen Antwort,
// jeweils mit "--frame" davor. Der Browser zeigt das direkt in einem <img> an.
static esp_err_t stream_handler(httpd_req_t *req)
{
    httpd_resp_set_type(req, "multipart/x-mixed-replace;boundary=frame");
    while (true) {
        camera_fb_t *fb = esp_camera_fb_get();
        if (!fb) {
            ESP_LOGW(TAG, "Kein Bild von der Kamera");
            return ESP_FAIL;  // ESP_FAIL = Verbindung schließen
        }
        char header[80];
        int len = snprintf(header, sizeof(header),
                           "\r\n--frame\r\nContent-Type: image/jpeg\r\nContent-Length: %u\r\n\r\n", (unsigned)fb->len);
        esp_err_t err = httpd_resp_send_chunk(req, header, len);
        if (err == ESP_OK) {
            err = httpd_resp_send_chunk(req, (const char *)fb->buf, fb->len);
        }
        atomic_fetch_add(&s_frames, 1);
        atomic_fetch_add(&s_bytes, fb->len);
        esp_camera_fb_return(fb);
        if (err != ESP_OK) {
            return ESP_FAIL;  // Browser hat den Stream geschlossen
        }
    }
}

void app_main(void)
{
    wifi_start();

    // Wenn die Kamera nicht geht, laufen Webseite und Speedtest trotzdem, nur der Stream bleibt leer
    esp_err_t err = esp_camera_init(&CAMERA_CONFIG);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "Kamera geht nicht: %s", esp_err_to_name(err));
    }

    // Webserver 1 auf Port 80: Webseite, Messwerte und Speedtest
    httpd_handle_t server;
    httpd_config_t cfg = HTTPD_DEFAULT_CONFIG();
    cfg.max_open_sockets = 4;
    cfg.lru_purge_enable = true;  // wenn alle Sockets belegt sind, die älteste Verbindung schließen
    ESP_ERROR_CHECK(httpd_start(&server, &cfg));
    httpd_register_uri_handler(server, &(httpd_uri_t){.uri = "/", .method = HTTP_GET, .handler = index_handler});
    httpd_register_uri_handler(server, &(httpd_uri_t){.uri = "/status", .method = HTTP_GET, .handler = status_handler});
    httpd_register_uri_handler(server,
                               &(httpd_uri_t){.uri = "/speedtest", .method = HTTP_GET, .handler = speedtest_handler});

    // Webserver 2 auf Port 81 nur für den Stream. Ein Server arbeitet eine Anfrage nach der anderen ab
    // und der Stream hört nie auf. Auf Port 80 würden dann Webseite und Messwerte hängen.
    cfg.server_port = 81;
    cfg.ctrl_port++;  // jeder Server braucht seinen eigenen internen Steuer-Port
    cfg.max_open_sockets = 2;
    ESP_ERROR_CHECK(httpd_start(&server, &cfg));
    httpd_register_uri_handler(server, &(httpd_uri_t){.uri = "/stream", .method = HTTP_GET, .handler = stream_handler});

    ESP_LOGI(TAG, "WLAN \"%s\" ist offen (Passwort \"%s\"), Livebild: http://192.168.4.1/", WIFI_SSID, WIFI_PASSWORD);

    // TODO: Touchpads kommen später dazu

    // Ab jetzt jede Sekunde die Messwerte ausrechnen und alle 5 Sekunden ins Log schreiben
    for (int i = 1;; i++) {
        vTaskDelay(pdMS_TO_TICKS(1000));
        s_fps = atomic_exchange(&s_frames, 0);
        s_kbps = atomic_exchange(&s_bytes, 0) / 125;  // Bytes pro Sekunde -> kbit/s (mal 8, durch 1000)
        wifi_sta_list_t list;                         // Signal vom ersten verbundenen Gerät
        s_rssi = esp_wifi_ap_get_sta_list(&list) == ESP_OK && list.num > 0 ? list.sta[0].rssi : 0;
        if (i % 5 == 0) {
            ESP_LOGI(TAG, "Signal %d dBm | %u Bilder/s, %u kbit/s", s_rssi, s_fps, s_kbps);
        }
    }
}
