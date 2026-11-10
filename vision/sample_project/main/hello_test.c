#include <stdio.h>

#include "driver/usb_serial_jtag.h"
#include "esp_err.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

void app_main(void)
{
    usb_serial_jtag_driver_config_t usb_config = {
        .tx_buffer_size = 256,
        .rx_buffer_size = 256,
    };
    ESP_ERROR_CHECK(usb_serial_jtag_driver_install(&usb_config));

    unsigned counter = 0;
    while (true) {
        char message[48];
        int length = snprintf(message, sizeof(message), "HELLO_XIAO %u\n", counter++);
        if (length > 0) {
            usb_serial_jtag_write_bytes(message, length, pdMS_TO_TICKS(250));
        }
        vTaskDelay(pdMS_TO_TICKS(1000));
    }
}
