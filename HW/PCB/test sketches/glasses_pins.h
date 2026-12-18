/*
 * IIP Brille (Team FourSight, HSLU HS26) – Pinbelegung
 * Platine: Rev A2, gefertigt ab Layout vom 10.10.2026
 * MCU:     ESP32-S3FN8 (8 MB Flash intern) + APS6404L (8 MB Quad-PSRAM)
 *
 * Reine #defines ohne Abhängigkeiten: funktioniert in Arduino, PlatformIO,
 * ESP-IDF und jedem C/C++-Code. Alle Nummern sind GPIO-Nummern
 * (nicht Chip-Pins); der Chip-Pin steht jeweils im Kommentar.
 *
 * Werte mit #ifndef können vor dem #include überschrieben werden.
 */
#pragma once

#define BRILLE_BOARD_NAME        "IIP Brille Rev A2"

/* ===================== Kamera OV5640 (J3, 24-Pin FPC 0,5 mm) ===================== */
/* Datenleitungen: esp32-camera d0..d7 = Sensor D2..D9 (auf ESP32-CAM-Modulen Y2..Y9) */
#define BRILLE_CAM_PIN_D0        6    /* Chip-Pin 11, Sensor D2 */
#define BRILLE_CAM_PIN_D1        7    /* Chip-Pin 12, Sensor D3 */
#define BRILLE_CAM_PIN_D2        8    /* Chip-Pin 13, Sensor D4 */
#define BRILLE_CAM_PIN_D3        9    /* Chip-Pin 14, Sensor D5 */
#define BRILLE_CAM_PIN_D4        10   /* Chip-Pin 15, Sensor D6 */
#define BRILLE_CAM_PIN_D5        11   /* Chip-Pin 16, Sensor D7 */
#define BRILLE_CAM_PIN_D6        12   /* Chip-Pin 17, Sensor D8 */
#define BRILLE_CAM_PIN_D7        13   /* Chip-Pin 18, Sensor D9 */
#define BRILLE_CAM_PIN_PCLK      14   /* Chip-Pin 19 */
#define BRILLE_CAM_PIN_XCLK      17   /* Chip-Pin 23, 33 Ohm in Serie */
#define BRILLE_CAM_PIN_HREF      18   /* Chip-Pin 24 */
#define BRILLE_CAM_PIN_VSYNC     35   /* Chip-Pin 40 */
/* PWDN und RESET haben 10k Pull-ups auf 2,8 V (Kamera-Rail).
 * NUR als Open-Drain betreiben, nie push-pull high (sonst 3,3 V auf die 2,8-V-Rail)!
 * Deshalb in camera_config_t pin_pwdn/pin_reset = -1 setzen (macht brille_cam_*). */
#define BRILLE_CAM_PIN_PWDN      36   /* Chip-Pin 41, high (losgelassen) = Power-down */
#define BRILLE_CAM_PIN_RESET     37   /* Chip-Pin 42, low = Reset */
#define BRILLE_CAM_I2C_ADDR      0x3C
#define BRILLE_CAM_PID           0x5640
#ifndef BRILLE_CAM_XCLK_HZ
#define BRILLE_CAM_XCLK_HZ       20000000
#endif
/* Bildausrichtung: J3 wurde durch eine Top-Contact-Buchse ersetzt, dadurch liegt
 * der Sensor evtl. andersrum. Am fertigen Gestell prüfen und hier anpassen. */
#ifndef BRILLE_CAM_VFLIP
#define BRILLE_CAM_VFLIP         0
#endif
#ifndef BRILLE_CAM_HMIRROR
#define BRILLE_CAM_HMIRROR       0
#endif

/* ===================== I2C (geteilt: Kamera-SCCB + IMU) ===================== */
/* Pull-ups 4,7k auf 2,8 V sind auf der Platine, interne Pull-ups unnötig. */
#define BRILLE_I2C_PIN_SDA       21   /* Chip-Pin 27 */
#define BRILLE_I2C_PIN_SCL       33   /* Chip-Pin 38 */
#ifndef BRILLE_I2C_FREQ_HZ
#define BRILLE_I2C_FREQ_HZ       400000
#endif

/* ===================== IMU LSM6DSM ===================== */
#define BRILLE_IMU_I2C_ADDR      0x6A
#define BRILLE_IMU_REG_WHO_AM_I  0x0F
#define BRILLE_IMU_WHO_AM_I      0x6A
#define BRILLE_IMU_PIN_INT1      34   /* Chip-Pin 39, IMU treibt push-pull, kein Pull-up */

/* ===================== SD-NAND CSNP32GCR01 (4 GB, SDMMC 4-Bit) ===================== */
/* 10k Pull-ups auf CMD/DAT0-3 sind auf der Platine. CLK hat 33 Ohm in Serie. */
#define BRILLE_SD_PIN_CMD        39   /* Chip-Pin 44 */
#define BRILLE_SD_PIN_CLK        40   /* Chip-Pin 45 */
#define BRILLE_SD_PIN_D0         41   /* Chip-Pin 47 */
#define BRILLE_SD_PIN_D1         42   /* Chip-Pin 48 */
#define BRILLE_SD_PIN_D2         47   /* Chip-Pin 37 */
#define BRILLE_SD_PIN_D3         48   /* Chip-Pin 36 */
#ifndef BRILLE_SD_FREQ_KHZ
#define BRILLE_SD_FREQ_KHZ       20000 /* sicherer Startwert, 40000 = schneller */
#endif

/* ===================== Touchpads (TP1–TP3, Unterseite, 8 x 6 mm) ===================== */
/* Beim ESP32-S3 ist Touch-Kanal = GPIO-Nummer. Werte STEIGEN bei Berührung. */
#define BRILLE_TOUCH1_PIN        1    /* Chip-Pin 6, Netz TOUCH1 */
#define BRILLE_TOUCH2_PIN        2    /* Chip-Pin 7, Netz TOUCH2 */
#define BRILLE_TOUCH3_PIN        4    /* Chip-Pin 9, Netz TOUCH3 */
#define BRILLE_TOUCH_COUNT       3
#define BRILLE_TOUCH_PINS        { BRILLE_TOUCH1_PIN, BRILLE_TOUCH2_PIN, BRILLE_TOUCH3_PIN }
#ifndef BRILLE_TOUCH_FAKTOR
#define BRILLE_TOUCH_FAKTOR      1.30f /* berührt, wenn Wert > Ruhewert x Faktor */
#endif

/* ===================== LEDs (aktiv high) ===================== */
#define BRILLE_LED_GRUEN_PIN     15   /* Chip-Pin 21, Netz LED1, D3 gelbgrün, 560 Ohm */
#define BRILLE_LED_ROT_PIN       16   /* Chip-Pin 22, Netz LED2, D2 rot, 680 Ohm */
#define BRILLE_LED_AN            1
/* D1 = Ladeanzeige, hängt am BQ24075 (~CHG), nicht per Software steuerbar. */

/* ===================== Akku (2 x LiPo 150 mAh parallel = 300 mAh) ===================== */
/* BAT -> 1M -> BAT_SENSE -> 1M -> GND, 100 nF. V_akku = V_adc x 2 */
#define BRILLE_AKKU_PIN          5    /* Chip-Pin 10, ADC1 Kanal 4 */
#define BRILLE_AKKU_ADC_KANAL    4
#define BRILLE_AKKU_TEILER       2.0f
#ifndef BRILLE_AKKU_KORR
#define BRILLE_AKKU_KORR         1.00f /* nach Vergleich mit Multimeter anpassen */
#endif
#define BRILLE_AKKU_KAPAZITAET_MAH 300
#define BRILLE_AKKU_LADESTROM_MA   200 /* ISET 4,42k am BQ24075 */
#define BRILLE_AKKU_VOLL_MV      4200
#define BRILLE_AKKU_WARN_MV      3500 /* darunter warnen */
#define BRILLE_AKKU_AUS_MV       3300 /* darunter Deep Sleep (Tiefentladeschutz) */
#define BRILLE_AKKU_WIEDER_MV    3600 /* nach Deep Sleep erst ab hier wieder starten */
#define BRILLE_AKKU_KEINER_MV    2500 /* darunter: kein Akku angeschlossen (nur USB) */

/* ===================== USB, Boot, UART ===================== */
#define BRILLE_USB_DM_PIN        19   /* Chip-Pin 25, natives USB (J1, TC2030) */
#define BRILLE_USB_DP_PIN        20   /* Chip-Pin 26 */
#define BRILLE_BOOT_PIN          0    /* Chip-Pin 5, 10k Pull-up; R15 brücken = Downloadmodus */
#define BRILLE_UART_TX_PIN       43   /* Chip-Pin 49, nicht herausgeführt */
#define BRILLE_UART_RX_PIN       44   /* Chip-Pin 50, nicht herausgeführt */

/* ===================== Mikrofon (Footprint fehlt, NICHT bestückt) ===================== */
/* Achtung: GPIO45/46 sind Strapping-Pins. GPIO45 muss beim Boot low sein,
 * sonst läuft VDD_SPI (PSRAM) mit 1,8 V statt 3,3 V. */
#define BRILLE_MIC_PIN_CLK       45   /* Chip-Pin 51 */
#define BRILLE_MIC_PIN_DATA      46   /* Chip-Pin 52 */

/* ===================== Frei / reserviert ===================== */
/* Frei: GPIO3 (Strapping JTAG, Chip-Pin 8), GPIO38 (Chip-Pin 43).
 * TABU: GPIO26–32 (Flash/PSRAM-Bus). GPIO33–37 sind nur nutzbar, weil das PSRAM
 * Quad (QSPI) ist -> in Arduino immer "QSPI PSRAM" wählen, NIE "OPI PSRAM". */
#define BRILLE_FREI_PINS         { 3, 38 }
