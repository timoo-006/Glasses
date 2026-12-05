#include <WiFi.h>
#include "driver/gpio.h"
#include "driver/rtc_io.h"

void setup() {
  rtc_gpio_deinit(GPIO_NUM_15);
  gpio_reset_pin(GPIO_NUM_15);
  gpio_set_direction(GPIO_NUM_15, GPIO_MODE_OUTPUT);

  Serial.begin(115200);
  delay(3000);
  Serial.println("1: Start");
  WiFi.mode(WIFI_STA);
  Serial.println("2: WiFi an");
  WiFi.setTxPower(WIFI_POWER_8_5dBm);   // weniger Stromspitzen
  Serial.println("3: TX-Leistung reduziert");
}

void loop() {
  gpio_set_level(GPIO_NUM_15, 1);
  int n = WiFi.scanNetworks();
  gpio_set_level(GPIO_NUM_15, 0);
  Serial.printf("%d Netze gefunden\n", n);
  for (int i = 0; i < n; i++)
    Serial.printf("  %-25s %4d dBm\n", WiFi.SSID(i).c_str(), WiFi.RSSI(i));
  WiFi.scanDelete();
  delay(3000);
}