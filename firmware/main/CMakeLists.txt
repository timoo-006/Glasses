# index.html wird beim Bauen in die Firmware eingebettet.
# Die Komponenten (WLAN, Webserver usw.) muss man bei "main" nicht aufzählen, die bekommt main automatisch.
# Die Kamera-Komponente esp32-camera kommt über idf_component.yml dazu.
idf_component_register(SRCS "main.c" "network.c" "portal_protocol.c"
                       INCLUDE_DIRS "." EMBED_FILES "index.html" "setup.html"
                       REQUIRES IIP_Brille esp_wifi esp_event esp_netif esp_http_server
                                nvs_flash esp_timer esp_driver_gpio esp_hw_support)
