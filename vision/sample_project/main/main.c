#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "camera_stream.h"
#include "driver/gpio.h"
#include "driver/usb_serial_jtag.h"
#include "esp_err.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "wifi_manager.h"

#define XIAO_USER_LED GPIO_NUM_21
#define LED_ON  0
#define LED_OFF 1

typedef enum {
    TRAFFIC_UNKNOWN,
    TRAFFIC_RED,
    TRAFFIC_YELLOW,
    TRAFFIC_GREEN,
} traffic_light_t;

static const char *TAG = "traffic_receiver";

static const char *traffic_light_name(traffic_light_t state)
{
    switch (state) {
        case TRAFFIC_RED: return "ROT";
        case TRAFFIC_YELLOW: return "GELB";
        case TRAFFIC_GREEN: return "GRUEN";
        default: return "UNBEKANNT";
    }
}

static traffic_light_t parse_command(const char *line)
{
    const char *prefix = "TRAFFIC_LIGHT:";
    if (strncmp(line, prefix, strlen(prefix)) != 0) {
        return TRAFFIC_UNKNOWN;
    }

    const char *value = line + strlen(prefix);
    if (strcmp(value, "ROT") == 0) return TRAFFIC_RED;
    if (strcmp(value, "GELB") == 0) return TRAFFIC_YELLOW;
    if (strcmp(value, "GRUEN") == 0) return TRAFFIC_GREEN;
    return TRAFFIC_UNKNOWN;
}

static void send_acknowledgement(traffic_light_t state)
{
    char response[48];
    int length = snprintf(response, sizeof(response), "ESP_ACK:%s\n", traffic_light_name(state));
    if (length > 0) {
        usb_serial_jtag_write_bytes(response, length, pdMS_TO_TICKS(100));
    }
}

static void update_led(traffic_light_t state, TickType_t now)
{
    bool led_on = false;

    switch (state) {
        case TRAFFIC_RED:
            led_on = true;
            break;
        case TRAFFIC_YELLOW:
            led_on = (now % pdMS_TO_TICKS(1000)) < pdMS_TO_TICKS(500);
            break;
        case TRAFFIC_GREEN:
            led_on = (now % pdMS_TO_TICKS(250)) < pdMS_TO_TICKS(125);
            break;
        default:
            led_on = false;
            break;
    }

    gpio_set_level(XIAO_USER_LED, led_on ? LED_ON : LED_OFF);
}

void app_main(void)
{
    usb_serial_jtag_driver_config_t usb_config = {
        .tx_buffer_size = 256,
        .rx_buffer_size = 256,
    };
    ESP_ERROR_CHECK(usb_serial_jtag_driver_install(&usb_config));

    gpio_config_t led_config = {
        .pin_bit_mask = 1ULL << XIAO_USER_LED,
        .mode = GPIO_MODE_OUTPUT,
        .pull_up_en = GPIO_PULLUP_DISABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    ESP_ERROR_CHECK(gpio_config(&led_config));
    gpio_set_level(XIAO_USER_LED, LED_OFF);

    esp_err_t wifi_result = wifi_manager_start();
    if (wifi_result != ESP_OK) {
        ESP_LOGE(TAG, "WLAN-Start fehlgeschlagen: %s", esp_err_to_name(wifi_result));
    } else {
        esp_err_t stream_result = camera_stream_start();
        if (stream_result != ESP_OK) {
            ESP_LOGE(TAG, "Kamerastream fehlgeschlagen: %s", esp_err_to_name(stream_result));
        }
    }

    ESP_LOGI(TAG, "Bereit fuer Ampelergebnisse ueber USB/COM5");

    traffic_light_t state = TRAFFIC_UNKNOWN;
    char line[96] = {0};
    size_t line_length = 0;
    uint8_t received[32];

    while (true) {
        int count = usb_serial_jtag_read_bytes(received, sizeof(received), pdMS_TO_TICKS(20));
        for (int index = 0; index < count; ++index) {
            char character = (char)received[index];
            if (character == '\n') {
                line[line_length] = '\0';
                if (line_length > 0 && line[line_length - 1] == '\r') {
                    line[--line_length] = '\0';
                }

                state = parse_command(line);
                ESP_LOGI(TAG, "Empfangen: %s", traffic_light_name(state));
                send_acknowledgement(state);
                line_length = 0;
            } else if (line_length < sizeof(line) - 1) {
                line[line_length++] = character;
            } else {
                line_length = 0;
            }
        }

        update_led(state, xTaskGetTickCount());
    }
}
