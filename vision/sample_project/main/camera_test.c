#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "driver/usb_serial_jtag.h"
#include "esp_camera.h"
#include "esp_err.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "mbedtls/base64.h"

/* Official XIAO ESP32S3 Sense camera pin mapping. */
#define CAM_PIN_PWDN  -1
#define CAM_PIN_RESET -1
#define CAM_PIN_XCLK  10
#define CAM_PIN_SIOD  40
#define CAM_PIN_SIOC  39
#define CAM_PIN_D7    48
#define CAM_PIN_D6    11
#define CAM_PIN_D5    12
#define CAM_PIN_D4    14
#define CAM_PIN_D3    16
#define CAM_PIN_D2    18
#define CAM_PIN_D1    17
#define CAM_PIN_D0    15
#define CAM_PIN_VSYNC 38
#define CAM_PIN_HREF  47
#define CAM_PIN_PCLK  13

static void serial_write_all(const char *data, size_t length)
{
    size_t written = 0;
    while (written < length) {
        int result = usb_serial_jtag_write_bytes(
            data + written, length - written, pdMS_TO_TICKS(1000));
        if (result > 0) {
            written += (size_t)result;
        }
    }
}

static void serial_write_line(const char *line)
{
    serial_write_all(line, strlen(line));
    serial_write_all("\n", 1);
}

static esp_err_t send_frame_as_base64(const camera_fb_t *frame)
{
    char header[96];
    int header_length = snprintf(
        header,
        sizeof(header),
        "FRAME_BEGIN %u %u %u\n",
        (unsigned)frame->width,
        (unsigned)frame->height,
        (unsigned)frame->len);
    if (header_length <= 0) {
        return ESP_FAIL;
    }
    serial_write_all(header, (size_t)header_length);

    /* 384 input bytes become exactly 512 Base64 characters. */
    uint8_t encoded[513];
    for (size_t offset = 0; offset < frame->len; offset += 384) {
        size_t input_length = frame->len - offset;
        if (input_length > 384) {
            input_length = 384;
        }

        size_t encoded_length = 0;
        int result = mbedtls_base64_encode(
            encoded,
            sizeof(encoded),
            &encoded_length,
            frame->buf + offset,
            input_length);
        if (result != 0) {
            return ESP_FAIL;
        }
        encoded[encoded_length] = '\0';
        serial_write_all((const char *)encoded, encoded_length);
        serial_write_all("\n", 1);
        vTaskDelay(pdMS_TO_TICKS(10));
    }

    serial_write_line("FRAME_END");
    return ESP_OK;
}

static void capture_one_frame(void)
{
    serial_write_line("CAMERA_TEST_START");

    const camera_config_t camera_config = {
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
        .pixel_format = PIXFORMAT_RGB565,
        .frame_size = FRAMESIZE_QVGA,
        .jpeg_quality = 10,
        .fb_count = 1,
        .fb_location = CAMERA_FB_IN_PSRAM,
        .grab_mode = CAMERA_GRAB_WHEN_EMPTY,
    };

    esp_err_t result = esp_camera_init(&camera_config);
    if (result != ESP_OK) {
        char error_line[64];
        snprintf(error_line, sizeof(error_line), "CAMERA_INIT_ERROR 0x%x", result);
        serial_write_line(error_line);
        return;
    }
    serial_write_line("CAMERA_INIT_OK");

    /* Give auto exposure and auto white balance time to settle. */
    vTaskDelay(pdMS_TO_TICKS(1000));
    for (int index = 0; index < 2; ++index) {
        camera_fb_t *warmup_frame = esp_camera_fb_get();
        if (warmup_frame != NULL) {
            esp_camera_fb_return(warmup_frame);
        }
    }

    camera_fb_t *frame = esp_camera_fb_get();
    if (frame == NULL) {
        serial_write_line("CAMERA_CAPTURE_ERROR");
        esp_camera_deinit();
        return;
    }

    result = send_frame_as_base64(frame);
    esp_camera_fb_return(frame);
    esp_camera_deinit();

    if (result == ESP_OK) {
        serial_write_line("CAMERA_OFF_TEST_DONE");
    } else {
        serial_write_line("CAMERA_TRANSFER_ERROR");
    }

}

void app_main(void)
{
    usb_serial_jtag_driver_config_t usb_config = {
        .tx_buffer_size = 2048,
        .rx_buffer_size = 256,
    };
    ESP_ERROR_CHECK(usb_serial_jtag_driver_install(&usb_config));
    serial_write_line("CAMERA_TEST_READY");

    char command[32] = {0};
    size_t command_length = 0;
    uint8_t received[32];

    while (true) {
        int count = usb_serial_jtag_read_bytes(
            received, sizeof(received), pdMS_TO_TICKS(100));
        for (int index = 0; index < count; ++index) {
            char character = (char)received[index];
            if (character == '\n') {
                command[command_length] = '\0';
                if (command_length > 0 && command[command_length - 1] == '\r') {
                    command[--command_length] = '\0';
                }
                if (strcmp(command, "CAPTURE") == 0) {
                    capture_one_frame();
                    serial_write_line("CAMERA_TEST_READY");
                }
                command_length = 0;
            } else if (command_length < sizeof(command) - 1) {
                command[command_length++] = character;
            } else {
                command_length = 0;
            }
        }
    }
}

