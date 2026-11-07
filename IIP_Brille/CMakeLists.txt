# ESP-IDF-Komponente: Ordner nach <projekt>/components/IIP_Brille kopieren
idf_component_register(
    SRCS "src/brille_board.c"
    INCLUDE_DIRS "src"
    REQUIRES driver esp_adc fatfs sdmmc esp32-camera
)
