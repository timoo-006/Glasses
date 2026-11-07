/*
 * IIP Brille – Haupt-Header. In Arduino einfach:  #include <IIP_Brille.h>
 * In ESP-IDF genügt:  #include "brille_board.h"  (oder nur "brille_pins.h")
 */
#pragma once

#include "brille_pins.h"
#include "brille_board.h"

#if defined(ARDUINO) && defined(__cplusplus)
#include <Wire.h>
#include <SD_MMC.h>

/* I2C-Bus der Brille starten (Kamera 0x3C + IMU 0x6A). */
inline bool brilleI2cBegin(uint32_t hz = BRILLE_I2C_FREQ_HZ) {
    return Wire.begin(BRILLE_I2C_PIN_SDA, BRILLE_I2C_PIN_SCL, hz);
}

/* SD-NAND mounten: erst 4-Bit, sonst 1-Bit (dann D1–D3 prüfen).
 * formatieren = true löscht alles, wenn kein Dateisystem gefunden wird. */
inline bool brilleSdBegin(const char *mountpunkt = "/sdcard", bool formatieren = false,
                          int khz = BRILLE_SD_FREQ_KHZ, bool *nurEinBit = nullptr) {
    SD_MMC.setPins(BRILLE_SD_PIN_CLK, BRILLE_SD_PIN_CMD,
                   BRILLE_SD_PIN_D0, BRILLE_SD_PIN_D1, BRILLE_SD_PIN_D2, BRILLE_SD_PIN_D3);
    if (nurEinBit) *nurEinBit = false;
    if (SD_MMC.begin(mountpunkt, false, formatieren, khz)) return true;
    SD_MMC.end();
    if (SD_MMC.begin(mountpunkt, true, formatieren, khz)) {
        if (nurEinBit) *nurEinBit = true;
        return true;
    }
    SD_MMC.end();
    return false;
}

/* WHO_AM_I der IMU lesen (0x6A erwartet), 0 bei Fehler. Vorher brilleI2cBegin(). */
inline uint8_t brilleImuWhoAmI() {
    Wire.beginTransmission((uint8_t)BRILLE_IMU_I2C_ADDR);
    Wire.write((uint8_t)BRILLE_IMU_REG_WHO_AM_I);
    if (Wire.endTransmission(false) != 0) return 0;
    if (Wire.requestFrom((uint8_t)BRILLE_IMU_I2C_ADDR, (uint8_t)1) != 1) return 0;
    return (uint8_t)Wire.read();
}
#endif
