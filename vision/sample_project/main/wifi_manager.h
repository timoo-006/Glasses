#pragma once

#include <stdbool.h>
#include <stddef.h>

#include "esp_err.h"
#include "freertos/FreeRTOS.h"

typedef enum {
    WIFI_MANAGER_MODE_NONE,
    WIFI_MANAGER_MODE_STATION,
    WIFI_MANAGER_MODE_ACCESS_POINT,
} wifi_manager_mode_t;

// Startet das WLAN und kehrt sofort zurueck. Ein Hintergrundtask verbindet sich
// mit dem Standardnetz und spannt bei Misserfolg ein eigenes Netz auf.
esp_err_t wifi_manager_start(void);

// Wartet, bis der ESP im Standardnetz angemeldet ist oder sein eigenes Netz laeuft.
bool wifi_manager_wait_ready(TickType_t timeout);

wifi_manager_mode_t wifi_manager_get_mode(void);

// Schreibt die eigene IP-Adresse als Text, der Puffer braucht mindestens 16 Byte.
// Liefert false, solange kein Netz aktiv ist.
bool wifi_manager_get_ip(char *buffer, size_t size);
