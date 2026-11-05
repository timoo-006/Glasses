#pragma once

#include "esp_err.h"

#define CAMERA_STREAM_PORT 81
#define CAMERA_PHOTO_PORT  80

// Startet die Kamera, einen MJPEG-Stream unter http://<IP>:81/stream und ein
// Einzelfoto in voller Sensoraufloesung unter http://<IP>/capture.
// Beides ist im Standardnetz und im eigenen Netz des ESP erreichbar.
esp_err_t camera_stream_start(void);
