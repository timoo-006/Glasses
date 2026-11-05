#include "camera_stream.h"

#include <stdio.h>
#include <string.h>

#include "esp_camera.h"
#include "esp_check.h"
#include "esp_http_server.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"

#define BOARD_ESP32S3_XIAO
#include "camera_pinout.h"

#define PART_BOUNDARY "ampelframe"

// Der Stream bleibt klein, damit die Ampelerkennung fluessig laeuft. Fuer die
// Texterkennung holt der Laptop bei Bedarf ein Einzelfoto in voller Aufloesung.
#define STREAM_FRAME_SIZE FRAMESIZE_VGA

// Nach einem Aufloesungswechsel liegen noch Bilder in der alten Groesse im
// Puffer, und der Sensor braucht ein paar Bilder, bis die Belichtung passt.
#define PHOTO_SETTLE_FRAMES 3

static const char *TAG = "camera_stream";

static const char *STREAM_CONTENT_TYPE = "multipart/x-mixed-replace;boundary=" PART_BOUNDARY;
static const char *STREAM_BOUNDARY = "\r\n--" PART_BOUNDARY "\r\n";
static const char *STREAM_PART_HEADER = "Content-Type: image/jpeg\r\nContent-Length: %u\r\n\r\n";

// Stream und Foto teilen sich die Kamera. Waehrend ein Foto entsteht, pausiert
// der Stream, damit er keine Bilder in der grossen Aufloesung abgreift.
static SemaphoreHandle_t s_camera_lock;
static framesize_t s_photo_frame_size = FRAMESIZE_UXGA;

static esp_err_t init_camera(void)
{
    const camera_config_t config = {
        .pin_pwdn = CAM_PIN_PWDN,
        .pin_reset = CAM_PIN_RESET,
        .pin_xclk = CAM_PIN_XCLK,
        .pin_sccb_sda = CAM_PIN_SIOD,
        .pin_sccb_scl = CAM_PIN_SIOC,
        .pin_d7 = CAM_PIN_D7,
        .pin_d6 = CAM_PIN_D6,
        .pin_d5 = CAM_PIN_D5,
        .pin_d4 = CAM_PIN_D4,
        .pin_d3 = CAM_PIN_D3,
        .pin_d2 = CAM_PIN_D2,
        .pin_d1 = CAM_PIN_D1,
        .pin_d0 = CAM_PIN_D0,
        .pin_vsync = CAM_PIN_VSYNC,
        .pin_href = CAM_PIN_HREF,
        .pin_pclk = CAM_PIN_PCLK,
        .xclk_freq_hz = 20000000,
        .ledc_timer = LEDC_TIMER_0,
        .ledc_channel = LEDC_CHANNEL_0,
        .pixel_format = PIXFORMAT_JPEG,
        // Die Puffer werden fuer die Startgroesse angelegt. Damit spaeter auch
        // das grosse Foto hineinpasst, startet die Kamera in der hoechsten
        // Aufloesung (der Treiber begrenzt auf das Maximum des Sensors, beim
        // OV3660 2048x1536) und schaltet danach auf die Streamgroesse.
        .frame_size = FRAMESIZE_QXGA,
        .jpeg_quality = 12,
        .fb_count = 2,
        .fb_location = CAMERA_FB_IN_PSRAM,
        .grab_mode = CAMERA_GRAB_LATEST,
    };
    ESP_RETURN_ON_ERROR(esp_camera_init(&config), TAG, "esp_camera_init");

    // Im PSRAM-DMA-Modus sucht der Treiber das JPEG-Ende nur im letzten 1-KB-Block.
    // Der OV3660 fuellt die letzte Zeile bei VGA mit mehr Bytes auf, dann fehlt bei
    // jedem Bild das Ende (NO-EOI) und der Stream bricht ab.
    if (esp_camera_get_psram_mode()) {
        ESP_RETURN_ON_ERROR(esp_camera_set_psram_mode(false), TAG, "esp_camera_set_psram_mode");
    }

    sensor_t *sensor = esp_camera_sensor_get();
    ESP_RETURN_ON_FALSE(sensor != NULL, ESP_FAIL, TAG, "esp_camera_sensor_get");
    const camera_sensor_info_t *info = esp_camera_sensor_get_info(&sensor->id);
    if (info != NULL) {
        s_photo_frame_size = info->max_size;
        ESP_LOGI(TAG, "Sensor %s, Foto %ux%u", info->name, resolution[info->max_size].width,
                 resolution[info->max_size].height);
    }
    // Der OV3660 liefert sein Bild kopfueber (wie im Espressif-Beispiel
    // CameraWebServer). Gedreht wird direkt im Sensor, damit Stream und Foto
    // ohne Nachbearbeitung richtig herum ankommen. Die Einstellung bleibt beim
    // Wechsel der Aufloesung erhalten.
    if (sensor->id.PID == OV3660_PID) {
        ESP_RETURN_ON_FALSE(sensor->set_vflip(sensor, 1) == 0, ESP_FAIL, TAG, "set_vflip");
    }
    ESP_RETURN_ON_FALSE(sensor->set_framesize(sensor, STREAM_FRAME_SIZE) == 0, ESP_FAIL, TAG,
                        "set_framesize");
    return ESP_OK;
}

static void discard_frames(int count)
{
    for (int index = 0; index < count; ++index) {
        camera_fb_t *frame = esp_camera_fb_get();
        if (frame != NULL) {
            esp_camera_fb_return(frame);
        }
    }
}

static esp_err_t stream_handler(httpd_req_t *request)
{
    ESP_RETURN_ON_ERROR(httpd_resp_set_type(request, STREAM_CONTENT_TYPE), TAG,
                        "httpd_resp_set_type");
    ESP_LOGI(TAG, "Stream-Client verbunden");

    char part_header[64];
    esp_err_t result = ESP_OK;
    while (result == ESP_OK) {
        xSemaphoreTake(s_camera_lock, portMAX_DELAY);
        camera_fb_t *frame = esp_camera_fb_get();
        if (frame == NULL) {
            xSemaphoreGive(s_camera_lock);
            ESP_LOGE(TAG, "Kein Kamerabild erhalten");
            result = ESP_FAIL;
            break;
        }

        int header_length =
            snprintf(part_header, sizeof(part_header), STREAM_PART_HEADER, (unsigned)frame->len);
        result = httpd_resp_send_chunk(request, STREAM_BOUNDARY, strlen(STREAM_BOUNDARY));
        if (result == ESP_OK) {
            result = httpd_resp_send_chunk(request, part_header, header_length);
        }
        if (result == ESP_OK) {
            result = httpd_resp_send_chunk(request, (const char *)frame->buf, frame->len);
        }
        esp_camera_fb_return(frame);
        xSemaphoreGive(s_camera_lock);
    }

    ESP_LOGI(TAG, "Stream-Client getrennt");
    return result;
}

static esp_err_t photo_handler(httpd_req_t *request)
{
    sensor_t *sensor = esp_camera_sensor_get();
    xSemaphoreTake(s_camera_lock, portMAX_DELAY);

    esp_err_t result;
    camera_fb_t *frame = NULL;
    if (sensor->set_framesize(sensor, s_photo_frame_size) == 0) {
        discard_frames(PHOTO_SETTLE_FRAMES);
        frame = esp_camera_fb_get();
    }
    if (frame == NULL) {
        ESP_LOGE(TAG, "Foto fehlgeschlagen");
        result = httpd_resp_send_err(request, HTTPD_500_INTERNAL_SERVER_ERROR,
                                     "Kein Kamerabild erhalten");
    } else {
        httpd_resp_set_type(request, "image/jpeg");
        httpd_resp_set_hdr(request, "Cache-Control", "no-store");
        result = httpd_resp_send(request, (const char *)frame->buf, frame->len);
        ESP_LOGI(TAG, "Foto gesendet (%u Byte)", (unsigned)frame->len);
        esp_camera_fb_return(frame);
    }

    if (sensor->set_framesize(sensor, STREAM_FRAME_SIZE) != 0) {
        ESP_LOGE(TAG, "Zurueckschalten auf Streamgroesse fehlgeschlagen");
    }
    discard_frames(PHOTO_SETTLE_FRAMES);
    xSemaphoreGive(s_camera_lock);
    return result;
}

static esp_err_t start_server(uint16_t port, uint16_t ctrl_port, uint16_t max_clients,
                              const httpd_uri_t *uri)
{
    httpd_config_t config = HTTPD_DEFAULT_CONFIG();
    config.server_port = port;
    // Jeder Server braucht einen eigenen internen Steuerport.
    config.ctrl_port = ctrl_port;
    // Beide Server teilen sich die 10 Sockets von lwIP.
    config.max_open_sockets = max_clients;
    // Verschwindet ein Zuschauer ohne sauberes Trennen, wird sein Platz frei.
    config.lru_purge_enable = true;

    httpd_handle_t server = NULL;
    ESP_RETURN_ON_ERROR(httpd_start(&server, &config), TAG, "httpd_start (Port %u)", port);
    ESP_RETURN_ON_ERROR(httpd_register_uri_handler(server, uri), TAG,
                        "httpd_register_uri_handler (%s)", uri->uri);
    return ESP_OK;
}

esp_err_t camera_stream_start(void)
{
    s_camera_lock = xSemaphoreCreateMutex();
    ESP_RETURN_ON_FALSE(s_camera_lock != NULL, ESP_ERR_NO_MEM, TAG, "xSemaphoreCreateMutex");
    ESP_RETURN_ON_ERROR(init_camera(), TAG, "init_camera");

    // Der Stream blockiert seinen Server, solange ein Zuschauer verbunden ist.
    // Das Foto laeuft deshalb ueber einen zweiten Server auf einem eigenen Port.
    const httpd_uri_t stream_uri = {
        .uri = "/stream",
        .method = HTTP_GET,
        .handler = stream_handler,
    };
    const httpd_uri_t photo_uri = {
        .uri = "/capture",
        .method = HTTP_GET,
        .handler = photo_handler,
    };
    ESP_RETURN_ON_ERROR(start_server(CAMERA_STREAM_PORT, ESP_HTTPD_DEF_CTRL_PORT, 3, &stream_uri),
                        TAG, "Stream-Server");
    ESP_RETURN_ON_ERROR(
        start_server(CAMERA_PHOTO_PORT, ESP_HTTPD_DEF_CTRL_PORT + 1, 2, &photo_uri), TAG,
        "Foto-Server");

    ESP_LOGI(TAG, "Kamerastream laeuft auf Port %d unter /stream", CAMERA_STREAM_PORT);
    ESP_LOGI(TAG, "Einzelfoto in voller Aufloesung auf Port %d unter /capture", CAMERA_PHOTO_PORT);
    return ESP_OK;
}
