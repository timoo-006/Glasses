# index.html wird beim Bauen in die Firmware eingebettet.
# Die Komponenten (WLAN, Webserver usw.) muss man bei "main" nicht aufzählen, die bekommt main automatisch.
# Die Kamera-Komponente esp32-camera kommt über idf_component.yml dazu.
idf_component_register(SRCS "main.c" EMBED_FILES "index.html")
