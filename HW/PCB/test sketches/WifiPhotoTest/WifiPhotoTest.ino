#include <WiFi.h>
#include <WebServer.h>
#include <ArduinoOTA.h>
#include "esp_camera.h"

const char* SSID = "FibreBox_X6-319AD7";
const char* PASS = "3WJRW74NXMP9RRGNYW";
const char* OTA_PASS = "brille123";

WebServer server(80);
String camStatus = "nicht gestartet";

bool kameraStarten() {
  // PWDN/RESET als Open-Drain (Pull-ups auf 2,8 V)
  pinMode(36, OUTPUT_OPEN_DRAIN); digitalWrite(36, LOW);            // PWDN low = Kamera an
  pinMode(37, OUTPUT_OPEN_DRAIN); digitalWrite(37, LOW); delay(10);
  digitalWrite(37, HIGH); delay(20);                               // Reset loslassen

  camera_config_t c = {};
  c.pin_pwdn = -1;  c.pin_reset = -1;  c.pin_xclk = 17;
  c.pin_sccb_sda = 21;  c.pin_sccb_scl = 33;
  c.pin_d0 = 6;  c.pin_d1 = 7;  c.pin_d2 = 8;  c.pin_d3 = 9;       // CAM D2..D9
  c.pin_d4 = 10; c.pin_d5 = 11; c.pin_d6 = 12; c.pin_d7 = 13;
  c.pin_vsync = 35; c.pin_href = 18; c.pin_pclk = 14;
  c.xclk_freq_hz = 20000000;
  c.ledc_timer = LEDC_TIMER_0;  c.ledc_channel = LEDC_CHANNEL_0;
  c.pixel_format = PIXFORMAT_JPEG;
  c.frame_size = FRAMESIZE_HD;          // 1280 x 720
  c.jpeg_quality = 12;
  c.fb_count = 2;
  c.fb_location = CAMERA_FB_IN_PSRAM;
  c.grab_mode = CAMERA_GRAB_LATEST;

  esp_err_t e = esp_camera_init(&c);
  if (e != ESP_OK) { camStatus = "Fehler 0x" + String(e, HEX); return false; }
  camStatus = "OK, Sensor-ID 0x" + String(esp_camera_sensor_get()->id.PID, HEX);
  return true;
}

void setup() {
  Serial.begin(115200);
  kameraStarten();
  Serial.println("Kamera: " + camStatus);

  WiFi.begin(SSID, PASS);
  while (WiFi.status() != WL_CONNECTED) delay(300);
  ArduinoOTA.setHostname("brille");
  ArduinoOTA.setPassword(OTA_PASS);
  ArduinoOTA.begin();
  Serial.println("http://brille.local oder http://" + WiFi.localIP().toString());

  server.on("/", [] {
    server.send(200, "text/html; charset=utf-8",
      "<meta name=viewport content='width=device-width'>"
      "<h3>Touch</h3><pre id=t></pre>"
      "<h3>Kamera</h3><p id=k></p><button onclick=\"f.src='/foto?'+Date.now()\">Foto</button><br>"
      "<img id=f style='max-width:100%;margin-top:8px'>"
      "<script>setInterval(async()=>{let r=await (await fetch('/touch')).text();"
      "let x=r.split('|');t.textContent=x[0];k.textContent='Kamera: '+x[1]},300)</script>");
  });
  server.on("/touch", [] {
    String s = "TOUCH1 (GPIO1): " + String(touchRead(1)) +
               "\nTOUCH2 (GPIO2): " + String(touchRead(2)) +
               "\nTOUCH3 (GPIO4): " + String(touchRead(4)) + "|" + camStatus;
    server.send(200, "text/plain; charset=utf-8", s);
  });
  server.on("/foto", [] {
    camera_fb_t* fb = esp_camera_fb_get();
    if (!fb) { server.send(500, "text/plain", "Kein Bild"); return; }
    server.sendHeader("Cache-Control", "no-store");
    server.setContentLength(fb->len);
    server.send(200, "image/jpeg", "");
    server.client().write(fb->buf, fb->len);
    esp_camera_fb_return(fb);
  });
  server.begin();
}

void loop() {
  server.handleClient();
  ArduinoOTA.handle();
}
