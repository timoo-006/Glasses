// IIP Brille – Selbsttest
// Prüft alles auf der Platine und gibt jede Sekunde den Status aus.
// TOUCH1 antippen = Foto auf den SD-NAND speichern (/bild_N.jpg).
// LEDs: grün = TOUCH1, rot = TOUCH2, beide = TOUCH3.
//
// Arduino: Board "ESP32S3 Dev Module", USB CDC On Boot: Enabled,
// USB Mode: Hardware CDC and JTAG, Flash Size: 8MB, PSRAM: QSPI PSRAM (nie OPI!).

#include <IIP_Brille.h>

// 1 = Kamera und IMU teilen sich den Wire-Bus (nötig für Kamera + IMU gleichzeitig,
//     auf der Platine noch nicht getestet). 0 = getestete Variante, dann keine IMU.
#define GETEILTER_I2C 1

const int touchPins[BRILLE_TOUCH_COUNT] = BRILLE_TOUCH_PINS;
brille_touch_t touch[BRILLE_TOUCH_COUNT];
bool kameraOk = false, sdOk = false, sdEinBit = false, warTouch1 = false;
int bildNr = 0;

void setup() {
  Serial.begin(115200);
  delay(2000);                                   // Zeit für den Serial Monitor (USB)
  brille_board_init();

  int v = brille_cam_check_2v8();
  Serial.printf("\n%s\nKamera 2,8 V an PWDN / RESET: %s / %s\n", BRILLE_BOARD_NAME,
                (v & 1) ? "ja" : "NEIN", (v & 2) ? "ja" : "NEIN");

  camera_config_t c;
#if GETEILTER_I2C
  brilleI2cBegin();
  brille_cam_standard_config(&c, 0);             // Wire = I2C-Port 0
#else
  brille_cam_standard_config(&c, -1);
#endif
  kameraOk = brille_cam_init(&c) == ESP_OK;
  if (kameraOk) Serial.printf("Kamera OK, ID 0x%04X\n", esp_camera_sensor_get()->id.PID);
  else          Serial.println("Kamera FEHLER (Flexkabel, Versorgung, GETEILTER_I2C=0 probieren)");

  sdOk = brilleSdBegin("/sdcard", false, BRILLE_SD_FREQ_KHZ, &sdEinBit);
  if (sdOk) Serial.printf("SD-NAND OK (%s), %.2f GB\n", sdEinBit ? "nur 1-Bit!" : "4-Bit",
                          SD_MMC.totalBytes() / 1e9);
  else      Serial.println("SD-NAND FEHLER (ohne Dateisystem: formatieren=true)");

  Serial.printf("PSRAM: %u KB\n", (unsigned)(ESP.getPsramSize() / 1024));
}

void fotoSpeichern() {
  if (!kameraOk || !sdOk) return;
  camera_fb_t* fb = esp_camera_fb_get();
  if (!fb) { Serial.println("Kein Bild"); return; }
  char name[32];
  snprintf(name, sizeof(name), "/bild_%d.jpg", bildNr++);
  File f = SD_MMC.open(name, FILE_WRITE);
  if (f) { f.write(fb->buf, fb->len); f.close(); }
  Serial.printf("Foto %s gespeichert (%u KB)\n", name, (unsigned)(fb->len / 1024));
  esp_camera_fb_return(fb);
}

void loop() {
  bool an[BRILLE_TOUCH_COUNT];
  uint32_t roh[BRILLE_TOUCH_COUNT];
  for (int i = 0; i < BRILLE_TOUCH_COUNT; i++) {
    roh[i] = touchRead(touchPins[i]);
    an[i] = brille_touch_update(&touch[i], roh[i]);
  }
  brille_led_gruen(an[0] || an[2]);
  brille_led_rot(an[1] || an[2]);
  if (an[0] && !warTouch1) fotoSpeichern();
  warTouch1 = an[0];

  static unsigned long tAusgabe = 0;
  if (millis() - tAusgabe > 1000) {
    tAusgabe = millis();
    int mv = brille_akku_mv();
    Serial.printf("Akku %d mV (~%d %%) | Touch %lu/%lu/%lu %s%s%s",
                  mv, brille_akku_prozent(mv),
                  (unsigned long)roh[0], (unsigned long)roh[1], (unsigned long)roh[2],
                  an[0] ? "[1]" : "", an[1] ? "[2]" : "", an[2] ? "[3]" : "");
#if GETEILTER_I2C
    Serial.printf(" | IMU WHO_AM_I 0x%02X (erwartet 0x6A)", brilleImuWhoAmI());
#endif
    Serial.println();
  }
  delay(20);
}
