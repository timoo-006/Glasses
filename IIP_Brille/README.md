# IIP_Brille – Board-Library

Pinbelegung und beispiele für die **IIP Brille Rev A2** (ESP32-S3FN8, Layout 10.10.2026).
Alles, was mit der Hardware zu tun hat, steht hier. Wenn sich etwas an der Platine etwas ändert, wird nur diese Library angepasst.

| Datei | Inhalt |
|---|---|
| `src/brille_pins.h` | Nur `#define`s, ohne Abhängigkeiten. |
| `src/brille_board.h/.c` | C: LEDs, Akku, Touch, Kamera ein/aus/start, SD-NAND (IDF) |
| `src/IIP_Brille.h` | Haupt-Header für Arduino, mit `brilleI2cBegin()`, `brilleSdBegin()`, `brilleImuWhoAmI()` |
| `examples/Selbsttest` | Testet Kamera, SD-NAND, Touch, LEDs, Akku, IMU, PSRAM |
| `extras/` | `platformio.ini` und `sdkconfig.defaults` als Vorlage |

Funktioniert mit **Arduino-ESP32 ≥ 3.0** (Arduino IDE oder PlatformIO/pioarduino) und **ESP-IDF ≥ 5.2**.

## Installation

**PlatformIO:** Ordner nach `lib/IIP_Brille` legen, `extras/platformio.ini` als Vorlage nehmen.

**ESP-IDF:** Ordner nach `components/IIP_Brille` legen (die Kamera-Komponente wird über `idf_component.yml` automatisch geholt), `extras/sdkconfig.defaults` ins Projekt kopieren, dann `#include "brille_board.h"`.

## Arduino-Einstellungen (Werkzeuge)

| Einstellung | Wert |
|---|---|
| Board | ESP32S3 Dev Module |
| USB CDC On Boot | Enabled |
| USB Mode | Hardware CDC and JTAG |
| Flash Size | 8MB |
| PSRAM | **QSPI PSRAM** (nie OPI!) |
| Partition Scheme | z. B. 8M with spiffs (3MB APP/1.5MB SPIFFS) |

## Pinbelegung

| Funktion | GPIO | Bemerkung |
|---|---|---|
| Kamera D0–D7 (Sensor D2–D9) | 6–13 | |
| Kamera PCLK / XCLK / HREF / VSYNC | 14 / 17 / 18 / 35 | XCLK 20 MHz über LEDC Timer 0 / Kanal 0 |
| Kamera PWDN / RESET | 36 / 37 | **Open-Drain**, Pull-ups auf 2,8 V |
| I2C SDA / SCL | 21 / 33 | Kamera 0x3C, IMU LSM6DSM 0x6A, 4,7k auf 2,8 V |
| IMU INT1 | 34 | push-pull von der IMU |
| SD-NAND CMD / CLK | 39 / 40 | SDMMC, 4-Bit |
| SD-NAND D0 / D1 / D2 / D3 | 41 / 42 / 47 / 48 | |
| Touch 1 / 2 / 3 | 1 / 2 / 4 | Touch-Kanal = GPIO, Werte steigen bei Berührung |
| LED grün (D3) / rot (D2) | 15 / 16 | aktiv high |
| Akkuspannung | 5 | ADC1 Kanal 4, Teiler 1:2 |
| USB D− / D+ | 19 / 20 | natives USB über J1 (TC2030) |
| Boot | 0 | R15 brücken = Downloadmodus |
| Mikrofon CLK / DATA | 45 / 46 | **nicht bestückt**, Strapping-Pins |
| frei | 3, 38 | |
| tabu | 26–32 | Flash/PSRAM |

## Kurzbeispiel (Arduino)

```cpp
#include <IIP_Brille.h>

void setup() {
  brille_board_init();                 // LEDs aus, Kamera im Power-down
  brille_cam_init(NULL);               // Kamera mit getesteter Standard-Config
  brilleSdBegin();                     // SD-NAND unter /sdcard
}

void loop() {
  int mv = brille_akku_mv();
  brille_led_rot(brille_akku_zustand(mv) == BRILLE_AKKU_SCHWACH);
  delay(1000);
}
```

## Kurzbeispiel (ESP-IDF)

```c
#include "brille_board.h"

void app_main(void) {
    brille_board_init();
    brille_cam_init(NULL);
    sdmmc_card_t *karte;
    brille_sd_mount("/sdcard", false, &karte);
    printf("Akku: %d mV\n", brille_akku_mv());
}
```

## Wichtig!!!

1. **PWDN/RESET nie push-pull high treiben.** Die Kamera läuft mit 2,8 V. Darum in jeder eigenen `camera_config_t` `pin_pwdn = -1` und `pin_reset = -1` setzen und die Kamera mit `brille_cam_power_on()` einschalten. `brille_cam_init()` macht das automatisch.
2. **PSRAM-Modus QSPI.** Mit OPI belegt der ESP32 GPIO33–37 (I2C-SCL, IMU, Kamera), und nichts läuft mehr.
3. **GPIO45 beim Booten nicht high ziehen.** Sonst bekommt das PSRAM 1,8 V statt 3,3 V.
4. **Kamera + IMU gleichzeitig:** Beide hängen am selben I2C-Bus. Erst `brilleI2cBegin()`, dann die Kamera mit `brille_cam_standard_config(&c, 0)` auf diesem Bus starten. Diese Variante ist auf der Platine **noch nicht getestet**. Getestet ist nur die Kamera allein (`brille_cam_init(NULL)`).
5. **LEDC Timer 0 / Kanal 0** gehört der Kamera (XCLK). Für eigene PWM andere nehmen.
6. **Kamera stromlos ausstecken.** J3 ist jetzt eine Top-Contact-Buchse: Kontakte des Flexkabels zeigen nach oben.
7. **SD-NAND formatieren** löscht alles: `formatieren = true` nur beim ersten Mal.

## Hinweise

- **Akku:** 2 × 150 mAh parallel (300 mAh), Ladestrom 200 mA. Schwellen in `brille_pins.h` (Warnung 3,5 V, Deep Sleep 3,3 V, wieder starten ab 3,6 V). Unter WLAN-Last sackt die Spannung ab, Prozentwerte sind nur Richtwerte. `BRILLE_AKKU_KORR` nach Vergleich mit einem Multimeter anpassen.
- **Kamera:** Seeed «OV5640 for XIAO ESP32S3 Sense» mit Autofokus. Für scharfe Bilder Library `ESP32_OV5640_AF` nach `brille_cam_init()` starten. Bildausrichtung über `BRILLE_CAM_VFLIP` / `BRILLE_CAM_HMIRROR` (vor dem `#include` definieren).
- **Fehlercodes Kamera:** 0x105 = keine Antwort auf I2C, 0x106 = antwortet, aber Sensor unbekannt. `brille_cam_check_2v8()` vor dem Start zeigt, ob die 2,8 V der Kamera ankommen.
- **Downloadmodus**, falls nichts mehr geht: R15 (GPIO0 → GND) brücken, Akku kurz ab und wieder dran.
