idf_component_register(
    SRCS "main.c" "wifi_manager.c" "camera_stream.c"
    INCLUDE_DIRS "."
    REQUIRES esp32-camera esp_driver_gpio esp_driver_usb_serial_jtag mbedtls
             esp_event esp_http_server esp_netif esp_wifi mdns nvs_flash
)
