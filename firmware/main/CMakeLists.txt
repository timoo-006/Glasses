# index.html wird beim Bauen in die Firmware eingebettet.
# Die Komponenten (WLAN, Webserver usw.) muss man bei "main" nicht aufzählen, die bekommt main automatisch.
# Die Kamera-Komponente esp32-camera kommt über idf_component.yml dazu.
idf_component_register(SRCS "main.c" "network.c" "portal_protocol.c" "touch_controls.c" "ota_update.c" "imu_idle.c"
                       INCLUDE_DIRS "." EMBED_FILES "index.html" "setup.html"
                       REQUIRES IIP_Brille esp_wifi esp_event esp_netif esp_http_server
                                nvs_flash esp_timer esp_driver_gpio esp_driver_touch_sens esp_hw_support
                                app_update esp_app_format bootloader_support esp_driver_i2c)

# Passwort fuer Updates per WLAN aus firmware/ota_password.txt (steht in .gitignore,
# nie ins Repo). Fehlt die Datei, ist OTA in dieser Firmware aus.
# Nach dem ersten Anlegen oder Aendern der Datei: idf.py reconfigure
set(ota_password_file "${CMAKE_CURRENT_LIST_DIR}/../ota_password.txt")
set(ota_password "")
if(EXISTS "${ota_password_file}")
    file(STRINGS "${ota_password_file}" ota_password LIMIT_COUNT 1)
    string(STRIP "${ota_password}" ota_password)
    string(LENGTH "${ota_password}" ota_password_length)
    if(ota_password_length LESS 12 OR ota_password_length GREATER 64
       OR NOT ota_password MATCHES "^[A-Za-z0-9_.-]+$")
        message(FATAL_ERROR "ota_password.txt: 12 bis 64 Zeichen, nur A-Z a-z 0-9 _ . -")
    endif()
    set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${ota_password_file}")
    message(STATUS "OTA: an (Passwort aus ota_password.txt)")
else()
    message(STATUS "OTA: aus (keine ota_password.txt)")
endif()
set_source_files_properties(ota_update.c PROPERTIES
    COMPILE_DEFINITIONS "BRILLE_OTA_PASSWORD=\"${ota_password}\"")
