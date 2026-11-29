#pragma once
#include <stdbool.h>
#include "esp_http_server.h"

/* Firmware-Update per WLAN (OTA): POST /ota mit der App-Datei
 * (build/smart_glasses.bin) als Body und dem Passwort aus
 * firmware/ota_password.txt im Header X-OTA-Password. Ohne Passwortdatei beim
 * Bauen ist OTA aus. */

/* Prueft das Passwort und sendet bei Fehler selbst die Antwort (403/429/503).
 * Nach einem Fehlversuch werden 5 s lang alle Versuche abgelehnt. */
bool ota_update_authorized(httpd_req_t *req);

/* Schreibt den Body in die freie App-Partition, prueft das Image und waehlt es
 * fuer den naechsten Start. Sendet die Antwort selbst. true = jetzt neu starten. */
bool ota_update_receive(httpd_req_t *req);

/* Nach einem erfolgreichen Start aufrufen: Die laufende Firmware gilt dann als
 * gut, der Bootloader nimmt beim naechsten Start nicht mehr die alte. */
void ota_update_confirm(void);
