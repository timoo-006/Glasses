idf_component_register(
    SRCS "camera_test.c"
    INCLUDE_DIRS "."
    REQUIRES esp32-camera esp_driver_usb_serial_jtag mbedtls
)
