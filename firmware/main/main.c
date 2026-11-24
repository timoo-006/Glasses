/* IIP Brille Rev A2: board-library pins, guarded battery, temporary provisioning. */
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/semphr.h"
#include "driver/gpio.h"
#include "driver/ledc.h"
#include "esp_attr.h"
#include "esp_camera.h"
#include "esp_http_server.h"
#include "esp_log.h"
#include "esp_sleep.h"
#include "esp_timer.h"
#include "esp_wifi.h"
#include "lwip/sockets.h"
#include "brille_board.h"
#include "network.h"
#include "power_policy.h"
#include "http_helpers.h"
#include "touch_controls.h"

#if !CONFIG_SPIRAM_MODE_QUAD
#error "IIP Rev A2 requires QUAD PSRAM; Octal conflicts with GPIO33-37"
#endif

static const char *TAG = "glasses";
extern const char index_html_start[] asm("_binary_index_html_start");
extern const char index_html_end[] asm("_binary_index_html_end");
static atomic_uint s_frames, s_bytes, s_fps, s_kbps, s_last_camera_use;
static atomic_int s_battery_mv = -1;
static atomic_bool s_sleeping, s_camera_active;
static SemaphoreHandle_t s_camera_mutex;
static RTC_DATA_ATTR bool s_battery_recovery;

static uint32_t millis(void) { return (uint32_t)(esp_timer_get_time() / 1000); }

/* Modem-Sleep verzoegert eingehende TCP-ACKs bis zum naechsten DTIM-Beacon und
 * bremst so das Senden. Solange die Kamera laeuft, bleibt der Funk deshalb
 * wach; danach wird wieder Strom gespart. */
static void radio_power_save(bool enable)
{
    esp_err_t err = esp_wifi_set_ps(enable ? WIFI_PS_MIN_MODEM : WIFI_PS_NONE);
    if (err != ESP_OK) ESP_LOGW(TAG, "WLAN-Stromsparen nicht umgestellt: %s", esp_err_to_name(err));
}

static void sleep_now(bool low_battery)
{
    if (atomic_exchange(&s_sleeping, true)) { vTaskSuspend(NULL); return; }
    if (low_battery) s_battery_recovery = true;
    /* Never wait for a stream client to protect the battery. Deep sleep resets
     * peripherals; release open-drain PWDN/RESET and stop XCLK immediately. */
    brille_cam_power_off();
    if (atomic_load(&s_camera_active)) ledc_stop(LEDC_LOW_SPEED_MODE, LEDC_CHANNEL_0, 0);
    brille_led_gruen(false);
    brille_led_rot(false);
    gpio_hold_en(BRILLE_CAM_PIN_PWDN);
    gpio_hold_en(BRILLE_CAM_PIN_RESET);
    gpio_deep_sleep_hold_en();
    esp_sleep_disable_wakeup_source(ESP_SLEEP_WAKEUP_ALL);
    if (low_battery) esp_sleep_enable_timer_wakeup(60ULL * 1000000);
    ESP_LOGW(TAG, "%s", low_battery ? "Akku/Messfehler: Deep Sleep; Wiederanlauf erst ab 3600 mV" : "WLAN-Zeitlimit: Deep Sleep bis Reset");
    /* Deep sleep powers down WiFi. No blocking network teardown in this path. */
    esp_deep_sleep_start();
}

static void battery_task(void *arg)
{
    for (;;) {
        int mv = brille_akku_mv();
        atomic_store(&s_battery_mv, mv);
        if (battery_must_sleep(mv, false)) sleep_now(true);
        brille_led_rot(mv < BRILLE_AKKU_WARN_MV);
        vTaskDelay(pdMS_TO_TICKS(1000));
    }
}

static void camera_idle_check(void)
{
    if (!atomic_load(&s_camera_active)) return;
    if (network_connected() && (uint32_t)(millis() - atomic_load(&s_last_camera_use)) < 15000) return;
    if (xSemaphoreTake(s_camera_mutex, pdMS_TO_TICKS(20)) != pdTRUE) return;
    if (atomic_load(&s_camera_active) && (!network_connected() ||
        (uint32_t)(millis() - atomic_load(&s_last_camera_use)) >= 15000)) {
        brille_cam_deinit();
        atomic_store(&s_camera_active, false);
        radio_power_save(true);
        ESP_LOGI(TAG, "Kamera ohne Verbraucher: Power-down, WLAN-Stromsparen an");
    }
    xSemaphoreGive(s_camera_mutex);
}

/* Caller holds mutex until the JPEG has been returned, including HTTP send. */
static camera_fb_t *camera_frame(void)
{
    if (!network_connected() || atomic_load(&s_sleeping)) return NULL;
    if (!atomic_load(&s_camera_active)) {
        camera_config_t config;
        brille_cam_standard_config(&config, -1); /* tested dedicated SCCB bus */
        /* Dritter Puffer: die Kamera fuellt weiter, waehrend ein Bild gesendet wird. */
        config.fb_count = 3;
        /* 4:3 statt 16:9: nutzt die volle Sensorhoehe. Die Kamera sitzt um 90 Grad
         * gedreht, so wird das aufrecht gedrehte Bild etwa ein Drittel breiter. */
        config.frame_size = FRAMESIZE_XGA; /* 1024 x 768 */
        if (brille_cam_init(&config) != ESP_OK) return NULL;
        atomic_store(&s_camera_active, true);
        radio_power_save(false);
    }
    atomic_store(&s_last_camera_use, millis());
    return esp_camera_fb_get();
}

static esp_err_t index_handler(httpd_req_t *req)
{
    if (network_request_from_setup(req)) return network_setup_page(req);
    httpd_resp_set_type(req, "text/html; charset=utf-8");
    httpd_resp_set_hdr(req, "Cache-Control", "no-store");
    return httpd_resp_send(req, index_html_start, index_html_end-index_html_start);
}

static esp_err_t status_handler(httpd_req_t *req)
{
    int mv = atomic_load(&s_battery_mv);
    wifi_ap_record_t ap;
    int rssi = esp_wifi_sta_get_ap_info(&ap) == ESP_OK ? ap.rssi : 0;
    touch_controls_state_t touch = touch_controls_state();
    char json[480];
    int n = snprintf(json, sizeof(json),
        "{\"rssi\":%d,\"fps\":%u,\"kbps\":%u,\"battery_mv\":%d,\"battery_percent\":%d,"
        "\"battery_low\":%s,\"battery_valid\":%s,\"camera_active\":%s,\"connected\":%s,\"setup_seconds\":%d,"
        "\"touch_ready\":%s,\"recognition_enabled\":%s,\"recognition_mode\":\"%s\",\"touch_revision\":%lu}",
        rssi, atomic_load(&s_fps), atomic_load(&s_kbps), mv,
        mv >= BRILLE_AKKU_KEINER_MV ? brille_akku_prozent(mv) : -1,
        mv < BRILLE_AKKU_WARN_MV ? "true" : "false", mv >= BRILLE_AKKU_KEINER_MV ? "true" : "false",
        atomic_load(&s_camera_active) ? "true" : "false", network_connected() ? "true" : "false", network_setup_seconds(),
        touch.ready ? "true" : "false", touch.enabled ? "true" : "false",
        touch.drive ? "drive" : "walk", (unsigned long)touch.revision);
    if (n < 0 || (size_t)n >= sizeof(json)) return ESP_FAIL;
    httpd_resp_set_type(req, "application/json");
    httpd_resp_set_hdr(req, "Cache-Control", "no-store");
    return httpd_resp_send(req, json, n);
}

static esp_err_t capture_handler(httpd_req_t *req)
{
    if (!network_connected() || xSemaphoreTake(s_camera_mutex, pdMS_TO_TICKS(1000)) != pdTRUE)
        return respond_unavailable(req, "Kamera nicht bereit oder Stream aktiv");
    camera_fb_t *fb = camera_frame();
    esp_err_t err;
    if (fb) {
        httpd_resp_set_type(req, "image/jpeg");
        httpd_resp_set_hdr(req, "Cache-Control", "no-store");
        httpd_resp_set_hdr(req, "Content-Disposition", "attachment; filename=brille.jpg");
        err = httpd_resp_send(req, (const char *)fb->buf, fb->len);
        esp_camera_fb_return(fb);
    } else err = respond_unavailable(req, "Kamerabild fehlt");
    xSemaphoreGive(s_camera_mutex);
    return err;
}

static esp_err_t speedtest_handler(httpd_req_t *req)
{
    if (!network_connected()) return respond_unavailable(req, "Station not connected");
    static const char zeros[4096];
    httpd_resp_set_type(req, "application/octet-stream");
    httpd_resp_set_hdr(req, "Cache-Control", "no-store");
    for (int i = 0; i < 1024 && !atomic_load(&s_sleeping); i++) {
        if (httpd_resp_send_chunk(req, zeros, sizeof(zeros)) != ESP_OK) return ESP_FAIL;
    }
    return httpd_resp_send_chunk(req, NULL, 0);
}

#define STREAM_FPS_DEFAULT 15
#define STREAM_FPS_MAX     25

/* Ziel-Bildrate aus ?fps=N (1..STREAM_FPS_MAX), sonst STREAM_FPS_DEFAULT. */
static int stream_fps(httpd_req_t *req)
{
    char query[32], value[8];
    if (httpd_req_get_url_query_str(req, query, sizeof(query)) != ESP_OK
        || httpd_query_key_value(query, "fps", value, sizeof(value)) != ESP_OK)
        return STREAM_FPS_DEFAULT;
    char *end;
    long fps = strtol(value, &end, 10);
    return (*end == 0 && fps >= 1 && fps <= STREAM_FPS_MAX) ? (int)fps : STREAM_FPS_DEFAULT;
}

static esp_err_t stream_handler(httpd_req_t *req)
{
    if (!network_connected()) return respond_unavailable(req, "Setup not complete");
    /* Kleine Teilstuecke (Multipart-Header, Chunk-Laengen) sofort senden statt
     * per Nagle auf das ACK des Laptops zu warten. */
    int one = 1;
    setsockopt(httpd_req_to_sockfd(req), IPPROTO_TCP, TCP_NODELAY, &one, sizeof(one));
    const int64_t period_us = 1000000 / stream_fps(req);
    int64_t next_frame_us = esp_timer_get_time();
    httpd_resp_set_type(req, "multipart/x-mixed-replace;boundary=frame");
    httpd_resp_set_hdr(req, "Cache-Control", "no-store");
    while (network_connected() && !atomic_load(&s_sleeping)) {
        if (xSemaphoreTake(s_camera_mutex, pdMS_TO_TICKS(1000)) != pdTRUE) return ESP_FAIL;
        camera_fb_t *fb = camera_frame();
        if (!fb) { xSemaphoreGive(s_camera_mutex); return ESP_FAIL; }
        char header[100];
        int n = snprintf(header, sizeof(header), "\r\n--frame\r\nContent-Type: image/jpeg\r\nContent-Length: %u\r\n\r\n", (unsigned)fb->len);
        esp_err_t err = httpd_resp_send_chunk(req, header, n);
        if (err == ESP_OK) err = httpd_resp_send_chunk(req, (const char *)fb->buf, fb->len);
        if (err == ESP_OK) { atomic_fetch_add(&s_frames, 1); atomic_fetch_add(&s_bytes, fb->len); }
        esp_camera_fb_return(fb);
        xSemaphoreGive(s_camera_mutex);
        if (err != ESP_OK) return ESP_FAIL;
        /* Bildrate begrenzen: nur die Restzeit bis zum naechsten Bild warten.
         * Mindestens ein Tick, damit /capture die Kamera zwischendurch bekommt. */
        next_frame_us += period_us;
        int64_t wait_us = next_frame_us - esp_timer_get_time();
        if (wait_us <= 0) next_frame_us = esp_timer_get_time(); /* im Rueckstand: nicht aufholen */
        TickType_t ticks = wait_us > 0 ? pdMS_TO_TICKS(wait_us / 1000) : 0;
        vTaskDelay(ticks > 0 ? ticks : 1);
    }
    return ESP_FAIL;
}

void app_main(void)
{
    ESP_ERROR_CHECK(brille_board_init());
    /* Configure released open-drain levels before releasing deep-sleep holds. */
    gpio_deep_sleep_hold_dis();
    gpio_hold_dis(BRILLE_CAM_PIN_PWDN);
    gpio_hold_dis(BRILLE_CAM_PIN_RESET);
    int mv = brille_akku_mv();
    atomic_store(&s_battery_mv, mv);
    if (battery_must_sleep(mv, s_battery_recovery)) sleep_now(true);
    s_battery_recovery = false;
    s_camera_mutex = xSemaphoreCreateMutex();
    ESP_ERROR_CHECK(s_camera_mutex ? ESP_OK : ESP_ERR_NO_MEM);
    ESP_ERROR_CHECK(xTaskCreate(battery_task, "battery_guard", 3072, NULL, 7, NULL) == pdPASS ? ESP_OK : ESP_ERR_NO_MEM);
    if (touch_controls_start() != ESP_OK) ESP_LOGW(TAG, "Touch-Task konnte nicht gestartet werden");

    esp_err_t err = network_start();
    if (err != ESP_OK) { ESP_LOGE(TAG, "WLAN-Start fehlgeschlagen: %s", esp_err_to_name(err)); sleep_now(false); }
    httpd_handle_t server;
    httpd_config_t cfg = HTTPD_DEFAULT_CONFIG();
    cfg.max_uri_handlers = 10;
    cfg.max_open_sockets = 4;
    cfg.lru_purge_enable = true;
    cfg.recv_wait_timeout = 3;
    cfg.send_wait_timeout = 3;
    ESP_ERROR_CHECK(httpd_start(&server, &cfg));
    ESP_ERROR_CHECK(httpd_register_uri_handler(server, &(httpd_uri_t){.uri="/", .method=HTTP_GET, .handler=index_handler}));
    ESP_ERROR_CHECK(httpd_register_uri_handler(server, &(httpd_uri_t){.uri="/status", .method=HTTP_GET, .handler=status_handler}));
    ESP_ERROR_CHECK(httpd_register_uri_handler(server, &(httpd_uri_t){.uri="/capture", .method=HTTP_GET, .handler=capture_handler}));
    ESP_ERROR_CHECK(httpd_register_uri_handler(server, &(httpd_uri_t){.uri="/speedtest", .method=HTTP_GET, .handler=speedtest_handler}));
    ESP_ERROR_CHECK(network_register_handlers(server));
    cfg.server_port = 81;
    cfg.ctrl_port++;
    cfg.max_open_sockets = 2;
    ESP_ERROR_CHECK(httpd_start(&server, &cfg));
    ESP_ERROR_CHECK(httpd_register_uri_handler(server, &(httpd_uri_t){.uri="/stream", .method=HTTP_GET, .handler=stream_handler}));
    for (;;) {
        if (network_poll()) sleep_now(false);
        brille_led_gruen(network_connected());
        camera_idle_check();
        atomic_store(&s_fps, atomic_exchange(&s_frames, 0));
        atomic_store(&s_kbps, atomic_exchange(&s_bytes, 0) / 125);
        vTaskDelay(pdMS_TO_TICKS(1000));
    }
}
