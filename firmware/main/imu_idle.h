#pragma once
#include <stdbool.h>
#include <stddef.h>
#include "esp_err.h"

/* Ruheerkennung mit der IMU (LSM6DSM): Die IMU merkt selbst, wenn die Brille
 * etwa 2 min stillliegt, und gibt dann einen kurzen Puls auf INT1 (GPIO34).
 * Gemessen an der Brille: INT1 ist ein Puls von wenigen ms, kein Pegel; der
 * Zustand selbst steht nur im Register WAKE_UP_SRC (SLEEP_STATE_IA). Die
 * Pulse werden per Interrupt gezaehlt.
 *
 * imu_idle_init() muss vor dem ersten Kamerastart laufen: IMU und Kamera teilen
 * sich den I2C-Bus. Der Bus wird nur fuer die Einrichtung geoeffnet und danach
 * wieder freigegeben; im Betrieb wird nur noch der Pin gelesen. */
esp_err_t imu_idle_init(void);

/* Zahl der Pulse "liegt jetzt still" seit dem Start. Steigt sie, ist die
 * Brille gerade in die Ruhe gewechselt. */
unsigned imu_idle_still_events(void);

/* Rohpegel von INT1 und ob die IMU gefunden wurde, fuer /status. */
bool imu_idle_ready(void);
int imu_idle_pin_level(void);

/* Ruhe-Bit direkt aus der IMU: 1 still, 0 bewegt, -1 Lesefehler.
 * Oeffnet kurz den I2C-Bus: nur aufrufen, wenn die Kamera aus ist. */
int imu_idle_sleep_state(void);

/* Diagnose als JSON: INT1-Pegel, gezaehlte Flanken und die IMU-Register.
 * Oeffnet kurz den I2C-Bus: nur aufrufen, wenn die Kamera aus ist. */
int imu_idle_debug(char *out, size_t size);
