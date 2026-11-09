#pragma once
#include <stdbool.h>
#include "brille_pins.h"

/* No VBUS/presence signal exists on this board: <2500 mV cannot safely be
 * distinguished from a disconnected/deeply discharged battery. Fail closed,
 * including ADC errors (-1), rather than treating them as unlimited USB power. */
static inline bool battery_must_sleep(int mv, bool recovery)
{
    return mv < BRILLE_AKKU_AUS_MV || (recovery && mv < BRILLE_AKKU_WIEDER_MV);
}
