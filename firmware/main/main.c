/* IIP Brille Rev A2: board-library pins, guarded battery, temporary provisioning. */
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/semphr.h"
#include "driver/gpio.h"
#include "driver/ledc.h"
#include "esp_app_desc.h"
#include "esp_attr.h"
#include "esp_camera.h"
#include "esp_ota_ops.h"
#include "esp_system.h"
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
#include "imu_idle.h"
#include "ota_update.h"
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

/* Ohne Nutzung (kein Kamerabild, keine Beruehrung) so lange wach bleiben,
 * danach Deep Sleep bis zur naechsten Beruehrung. */
#define IDLE_SLEEP_MS (5 * 60 * 1000)
/* Meldet die IMU "liegt jetzt still", schlaeft die Brille auch mit laufendem
 * Stream ein (abgelegt, Laptop streamt weiter). Nicht kurz nach einem Update. */
#define IMU_SLEEP_GRACE_MS (60 * 1000)
static atomic_uint s_last_activity, s_last_ota;
static atomic_bool s_sleep_requested;

enum sleep_reason { SLEEP_UNTIL_RESET, SLEEP_LOW_BATTERY, SLEEP_UNTIL_TOUCH };

static void sleep_now(enum sleep_reason reason)
{
    const bool low_battery = reason == SLEEP_LOW_BATTERY;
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
    if (reason == SLEEP_UNTIL_TOUCH) esp_sleep_enable_touchpad_wakeup();
    ESP_LOGW(TAG, "%s", low_battery ? "Akku/Messfehler: Deep Sleep; Wiederanlauf erst ab 3600 mV"
             : reason == SLEEP_UNTIL_TOUCH ? "Deep Sleep bis zur naechsten Beruehrung eines Touchpads"
             : "WLAN-Zeitlimit: Deep Sleep bis Reset");
    /* Deep sleep powers down WiFi. No blocking network teardown in this path. */
    esp_deep_sleep_start();
}

static void battery_task(void *arg)
{
    for (;;) {
        int mv = brille_akku_mv();
        atomic_store(&s_battery_mv, mv);
        if (battery_must_sleep(mv, false)) sleep_now(SLEEP_LOW_BATTERY);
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
    atomic_store(&s_last_activity, millis());
    return esp_camera_fb_get();
}

/* Deep Sleep bis zur naechsten Beruehrung. Die WLAN-Daten bleiben dafuer im
 * RTC-Speicher, nach dem Aufwachen verbindet sich die Brille ohne Portal.
 * Kehrt nur zurueck, wenn die Touchpads nicht als Wecker taugen. */
static void sleep_until_touch(void)
{
    if (!touch_controls_arm_wakeup(1000)) {
        ESP_LOGW(TAG, "Touchpads nicht bereit: kein Deep Sleep, sonst waere die Brille nicht mehr zu wecken");
        atomic_store(&s_last_activity, millis());
        return;
    }
    network_keep_for_restart();
    sleep_now(SLEEP_UNTIL_TOUCH);
}

/* Nach einem IMU-Puls: Liegt die Brille wirklich still? Bei ausgeschalteter
 * Kamera wird das Ruhe-Bit gelesen (falls der Puls doch das Aufheben meldet).
 * Bei laufender Kamera ist der Bus belegt; dann gilt der Puls. */
static bool imu_confirms_still(void)
{
    if (xSemaphoreTake(s_camera_mutex, pdMS_TO_TICKS(200)) != pdTRUE) return true;
    int state = atomic_load(&s_camera_active) ? 1 : imu_idle_sleep_state();
    xSemaphoreGive(s_camera_mutex);
    if (state == 0) ESP_LOGI(TAG, "IMU-Puls, aber Ruhe-Bit nicht gesetzt: bleibe wach");
    return state != 0;
}

static int idle_seconds_left(void)
{
    if (!network_connected() || atomic_load(&s_camera_active)) return IDLE_SLEEP_MS / 1000;
    uint32_t idle = millis() - atomic_load(&s_last_activity);
    return idle >= IDLE_SLEEP_MS ? 0 : (int)((IDLE_SLEEP_MS - idle) / 1000);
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
    char json[560];
    int n = snprintf(json, sizeof(json),
        "{\"firmware\":\"%.32s\",\"rssi\":%d,\"fps\":%u,\"kbps\":%u,\"battery_mv\":%d,\"battery_percent\":%d,"
        "\"battery_low\":%s,\"battery_valid\":%s,\"camera_active\":%s,\"connected\":%s,\"setup_seconds\":%d,"
        "\"touch_ready\":%s,\"recognition_enabled\":%s,\"recognition_mode\":\"%s\",\"touch_revision\":%lu,"
        "\"sleep_in_s\":%d,\"imu_ready\":%s,\"imu_still_events\":%u}",
        esp_app_get_description()->version, rssi, atomic_load(&s_fps), atomic_load(&s_kbps), mv,
        mv >= BRILLE_AKKU_KEINER_MV ? brille_akku_prozent(mv) : -1,
        mv < BRILLE_AKKU_WARN_MV ? "true" : "false", mv >= BRILLE_AKKU_KEINER_MV ? "true" : "false",
        atomic_load(&s_camera_active) ? "true" : "false", network_connected() ? "true" : "false", network_setup_seconds(),
        touch.ready ? "true" : "false", touch.enabled ? "true" : "false",
        touch.drive ? "drive" : "walk", (unsigned long)touch.revision, idle_seconds_left(),
        imu_idle_ready() ? "true" : "false", imu_idle_still_events());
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

static void restart_task(void *arg)
{
    vTaskDelay(pdMS_TO_TICKS(1000)); /* Antwort an den Laptop noch rausschicken */
    network_keep_for_restart();
    ESP_LOGW(TAG, "Neustart mit neuer Firmware");
    esp_restart();
}

/* POST /ota: neue Firmware per WLAN (siehe ota_update.h). Ein leerer Body
 * prueft nur das Passwort. */
static esp_err_t ota_handler(httpd_req_t *req)
{
    if (!network_connected() || network_request_from_setup(req))
        return respond_unavailable(req, "Update nur ueber das Heim-WLAN, nicht im Setup");
    /* ESP_FAIL schliesst die Verbindung, statt einen ungewollten Upload zu Ende zu lesen. */
    if (!ota_update_authorized(req)) return ESP_FAIL;
    atomic_store(&s_last_activity, millis()); /* nicht mitten im Update einschlafen */
    atomic_store(&s_last_ota, millis());
    if (req->content_len == 0) {
        httpd_resp_set_type(req, "text/plain; charset=utf-8");
        return httpd_resp_sendstr(req, "Passwort ok");
    }
    if (atomic_load(&s_battery_mv) < BRILLE_AKKU_WARN_MV) {
        respond_unavailable(req, "Akku zu schwach fuer ein Update");
        return ESP_FAIL;
    }
    if (xSemaphoreTake(s_camera_mutex, pdMS_TO_TICKS(3000)) != pdTRUE) {
        respond_unavailable(req, "Kamera belegt, bitte nochmal versuchen");
        return ESP_FAIL;
    }
    /* Kamera aus, damit beim Schreiben in den Flash kein Bild in den PSRAM laeuft.
     * Ein laufender Stream endet, weil er den Mutex nicht mehr bekommt. */
    if (atomic_load(&s_camera_active)) {
        brille_cam_deinit();
        atomic_store(&s_camera_active, false);
    }
    radio_power_save(false); /* schneller Upload */
    if (!ota_update_receive(req)) {
        radio_power_save(true);
        xSemaphoreGive(s_camera_mutex);
        return ESP_FAIL;
    }
    /* Mutex bleibt belegt: Bis zum Neustart startet niemand mehr die Kamera. */
    if (xTaskCreate(restart_task, "ota_restart", 3072, NULL, 5, NULL) != pdPASS) restart_task(NULL);
    return ESP_OK;
}

/* GET /imu: Diagnose der Ruheerkennung. Die Register gehen nur bei
 * ausgeschalteter Kamera, weil beide denselben I2C-Bus nutzen. */
static esp_err_t imu_handler(httpd_req_t *req)
{
    if (xSemaphoreTake(s_camera_mutex, pdMS_TO_TICKS(1000)) != pdTRUE)
        return respond_unavailable(req, "Kamera belegt");
    if (atomic_load(&s_camera_active)) {
        xSemaphoreGive(s_camera_mutex);
        return respond_unavailable(req, "Kamera an: IMU-Register erst nach dem Kamera-Power-down (15 s ohne Bild)");
    }
    char json[400];
    int n = imu_idle_debug(json, sizeof(json));
    xSemaphoreGive(s_camera_mutex);
    if (n <= 0 || (size_t)n >= sizeof(json)) return ESP_FAIL;
    httpd_resp_set_type(req, "application/json");
    httpd_resp_set_hdr(req, "Cache-Control", "no-store");
    return httpd_resp_send(req, json, n);
}

/* POST /sleep: sofort in den Deep Sleep, z. B. zum Laden. Wecken per Touchpad.
 * Geschlafen wird in der Hauptschleife, damit die Antwort noch rausgeht. */
static esp_err_t sleep_handler(httpd_req_t *req)
{
    if (!network_connected() || network_request_from_setup(req))
        return respond_unavailable(req, "Nur ueber das Heim-WLAN");
    if (!touch_controls_state().ready)
        return respond_unavailable(req, "Touchpads nicht bereit, die Brille liesse sich nicht mehr wecken");
    atomic_store(&s_sleep_requested, true);
    httpd_resp_set_type(req, "text/plain; charset=utf-8");
    httpd_resp_set_hdr(req, "Cache-Control", "no-store");
    return httpd_resp_sendstr(req, "Brille schlaeft gleich, wecken per Touchpad");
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
    ESP_LOGI(TAG, "Firmware %s aus Partition %s", esp_app_get_description()->version,
             esp_ota_get_running_partition()->label);
    /* Configure released open-drain levels before releasing deep-sleep holds. */
    gpio_deep_sleep_hold_dis();
    gpio_hold_dis(BRILLE_CAM_PIN_PWDN);
    gpio_hold_dis(BRILLE_CAM_PIN_RESET);
    int mv = brille_akku_mv();
    atomic_store(&s_battery_mv, mv);
    if (battery_must_sleep(mv, s_battery_recovery)) sleep_now(SLEEP_LOW_BATTERY);
    s_battery_recovery = false;
    /* Vor dem ersten Kamerastart: IMU und Kamera teilen sich den I2C-Bus. */
    imu_idle_init();
    s_camera_mutex = xSemaphoreCreateMutex();
    ESP_ERROR_CHECK(s_camera_mutex ? ESP_OK : ESP_ERR_NO_MEM);
    ESP_ERROR_CHECK(xTaskCreate(battery_task, "battery_guard", 3072, NULL, 7, NULL) == pdPASS ? ESP_OK : ESP_ERR_NO_MEM);
    if (touch_controls_start() != ESP_OK) ESP_LOGW(TAG, "Touch-Task konnte nicht gestartet werden");

    esp_err_t err = network_start();
    if (err != ESP_OK) { ESP_LOGE(TAG, "WLAN-Start fehlgeschlagen: %s", esp_err_to_name(err)); sleep_now(SLEEP_UNTIL_RESET); }
    httpd_handle_t server;
    httpd_config_t cfg = HTTPD_DEFAULT_CONFIG();
    cfg.max_uri_handlers = 12;
    cfg.max_open_sockets = 4;
    cfg.lru_purge_enable = true;
    cfg.recv_wait_timeout = 3;
    cfg.send_wait_timeout = 3;
    cfg.stack_size = 6144; /* OTA: Image-Pruefung in esp_ota_end braucht mehr Stack */
    ESP_ERROR_CHECK(httpd_start(&server, &cfg));
    ESP_ERROR_CHECK(httpd_register_uri_handler(server, &(httpd_uri_t){.uri="/", .method=HTTP_GET, .handler=index_handler}));
    ESP_ERROR_CHECK(httpd_register_uri_handler(server, &(httpd_uri_t){.uri="/status", .method=HTTP_GET, .handler=status_handler}));
    ESP_ERROR_CHECK(httpd_register_uri_handler(server, &(httpd_uri_t){.uri="/capture", .method=HTTP_GET, .handler=capture_handler}));
    ESP_ERROR_CHECK(httpd_register_uri_handler(server, &(httpd_uri_t){.uri="/speedtest", .method=HTTP_GET, .handler=speedtest_handler}));
    ESP_ERROR_CHECK(httpd_register_uri_handler(server, &(httpd_uri_t){.uri="/ota", .method=HTTP_POST, .handler=ota_handler}));
    ESP_ERROR_CHECK(httpd_register_uri_handler(server, &(httpd_uri_t){.uri="/sleep", .method=HTTP_POST, .handler=sleep_handler}));
    ESP_ERROR_CHECK(httpd_register_uri_handler(server, &(httpd_uri_t){.uri="/imu", .method=HTTP_GET, .handler=imu_handler}));
    ESP_ERROR_CHECK(network_register_handlers(server));
    cfg.server_port = 81;
    cfg.ctrl_port++;
    cfg.max_open_sockets = 2;
    ESP_ERROR_CHECK(httpd_start(&server, &cfg));
    ESP_ERROR_CHECK(httpd_register_uri_handler(server, &(httpd_uri_t){.uri="/stream", .method=HTTP_GET, .handler=stream_handler}));
    bool firmware_confirmed = false, was_connected = false;
    uint32_t last_touch = touch_controls_last_press_ms();
    unsigned still_events = imu_idle_still_events();
    for (;;) {
        if (network_poll()) sleep_now(SLEEP_UNTIL_RESET);
        /* Neue Firmware erst bestaetigen, wenn WLAN und Webserver laufen. Kommt sie
         * nie so weit (Absturz, kein WLAN, Deep Sleep), startet beim naechsten Mal
         * wieder die alte. */
        if (!firmware_confirmed && network_connected()) { ota_update_confirm(); firmware_confirmed = true; }
        /* Leerlauf zaehlt ab dem Verbinden und ab jeder Beruehrung neu. */
        bool connected = network_connected();
        uint32_t touch_now = touch_controls_last_press_ms();
        if ((connected && !was_connected) || touch_now != last_touch) atomic_store(&s_last_activity, millis());
        was_connected = connected;
        last_touch = touch_now;
        if (atomic_exchange(&s_sleep_requested, false)) {
            vTaskDelay(pdMS_TO_TICKS(500)); /* Antwort an die Webapp noch rausschicken */
            sleep_until_touch();
        } else if (connected && idle_seconds_left() == 0) {
            ESP_LOGI(TAG, "%d min ohne Nutzung", IDLE_SLEEP_MS / 60000);
            sleep_until_touch();
        }
        const unsigned events = imu_idle_still_events();
        const bool recent_ota = atomic_load(&s_last_ota) && millis() - atomic_load(&s_last_ota) < IMU_SLEEP_GRACE_MS;
        if (events != still_events && connected && !recent_ota && imu_confirms_still()) {
            ESP_LOGI(TAG, "IMU: Brille liegt still");
            sleep_until_touch();
        }
        still_events = events;
        brille_led_gruen(network_connected());
        camera_idle_check();
        atomic_store(&s_fps, atomic_exchange(&s_frames, 0));
        atomic_store(&s_kbps, atomic_exchange(&s_bytes, 0) / 125);
        vTaskDelay(pdMS_TO_TICKS(1000));
    }
}
