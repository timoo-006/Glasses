#pragma once

#include <stdbool.h>
#include <stdint.h>
#include "esp_err.h"

typedef struct {
    bool ready;
    bool enabled;
    bool drive;
    uint32_t revision;
} touch_controls_state_t;

esp_err_t touch_controls_start(void);
touch_controls_state_t touch_controls_state(void);
/* Zeitpunkt (ms seit Start) der letzten Beruehrung irgendeines Pads, 0 = noch keine. */
uint32_t touch_controls_last_press_ms(void);
/* Richtet alle Touchpads als Wecker fuer den Deep Sleep ein. Wartet hoechstens
 * timeout_ms auf den Touch-Task. false = Touch nicht bereit, nicht schlafen gehen. */
bool touch_controls_arm_wakeup(int timeout_ms);
