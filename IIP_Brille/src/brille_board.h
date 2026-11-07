/*
 * IIP Brille – Board-Helfer (C, für Arduino-ESP32 >= 3.0 und ESP-IDF >= 5.2)
 *
 *   brille_board_init()      LEDs, IMU-Interrupt-Pin, Kamera in Power-down
 *   brille_led_gruen/rot()   LEDs schalten
 *   brille_akku_mv()         Akkuspannung in mV (Mittel aus 16 Messungen)
 *   brille_akku_prozent()    grobe Schätzung aus der Spannung
 *   brille_touch_update()    Touch-Erkennung mit Ruhewert-Nachführung
 *   brille_cam_*()           Kamera korrekt ein-/ausschalten und starten
 *   brille_sd_mount()        SD-NAND mounten (nur ESP-IDF; Arduino: brilleSdBegin())
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>
#include "esp_err.h"
#include "brille_pins.h"

#if defined(__has_include)
#  if __has_include("esp_camera.h")
#    include "esp_camera.h"
#    define BRILLE_HAT_KAMERA 1
#  endif
#endif
#ifndef BRILLE_HAT_KAMERA
#define BRILLE_HAT_KAMERA 0
#endif

#ifndef ARDUINO
#include "sdmmc_cmd.h"
#endif

#ifdef __cplusplus
extern "C" {
#endif

/* ---------- Allgemein ---------- */
esp_err_t brille_board_init(void);

/* ---------- LEDs ---------- */
void brille_led_gruen(bool an);
void brille_led_rot(bool an);

/* ---------- Akku ---------- */
typedef enum {
    BRILLE_AKKU_KEINER = 0,  /* kein Akku, nur USB */
    BRILLE_AKKU_OK,
    BRILLE_AKKU_SCHWACH,     /* < BRILLE_AKKU_WARN_MV */
    BRILLE_AKKU_LEER,        /* < BRILLE_AKKU_AUS_MV -> schlafen gehen */
} brille_akku_zustand_t;

int brille_akku_mv(void);                       /* -1 bei Fehler */
int brille_akku_prozent(int mv);                /* 0..100, Schätzung */
brille_akku_zustand_t brille_akku_zustand(int mv);

/* ---------- Touch (framework-unabhängig, Rohwerte selbst lesen) ----------
 * Arduino: touchRead(pin), ESP-IDF: Touch-Treiber. Pro Pad ein Filter. */
typedef struct {
    float ruhe;      /* nachgeführter Ruhewert */
    bool  an;        /* aktuell berührt */
    bool  bereit;
} brille_touch_t;

bool brille_touch_update(brille_touch_t *t, uint32_t rohwert); /* true = berührt */

/* ---------- Kamera ---------- */
void      brille_cam_power_on(void);   /* PWDN low, RESET-Puls (Open-Drain) */
void      brille_cam_power_off(void);  /* PWDN loslassen = Power-down */
/* Diagnose VOR power_on: Bit0 = PWDN high, Bit1 = RESET high.
 * 0b11 = 2,8-V-Rail der Kamera ist da und nichts zieht runter. */
int       brille_cam_check_2v8(void);

#if BRILLE_HAT_KAMERA
/* Getestete Standard-Konfiguration (720p JPEG, 2 Puffer im PSRAM).
 * i2c_port_geteilt < 0: Kamera belegt SDA/SCL selbst (auf der Platine getestet).
 * i2c_port_geteilt >= 0: bereits gestarteten I2C-Bus mitbenutzen, z. B. 0 nach
 *   Wire.begin() -> nötig, wenn gleichzeitig die IMU läuft (noch nicht getestet). */
void      brille_cam_standard_config(camera_config_t *c, int i2c_port_geteilt);
/* cfg = NULL -> Standard-Konfiguration ohne geteilten Bus. Schaltet die Kamera
 * ein, startet den Treiber, prüft die Sensor-ID und setzt Bildeinstellungen. */
esp_err_t brille_cam_init(const camera_config_t *cfg);
esp_err_t brille_cam_deinit(void);
#endif

/* ---------- SD-NAND (nur ESP-IDF) ---------- */
#ifndef ARDUINO
/* Versucht 4-Bit, sonst 1-Bit (dann Lötstellen D1–D3 prüfen).
 * formatieren = true löscht alles, wenn kein Dateisystem gefunden wird. */
esp_err_t brille_sd_mount(const char *mountpunkt, bool formatieren, sdmmc_card_t **karte);
#endif

#ifdef __cplusplus
}
#endif
