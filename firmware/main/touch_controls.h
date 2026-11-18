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
