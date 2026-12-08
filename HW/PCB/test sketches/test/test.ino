#include <WiFi.h>
#include <ArduinoOTA.h>
#include "esp_camera.h"
#include "esp_http_server.h"

// #define MIT_AUTOFOKUS   // einkommentieren, wenn die Bibliothek ESP32_OV5640_AF installiert ist
#ifdef MIT_AUTOFOKUS
#include "ESP32_OV5640_AF.h"
OV5640 ov5640;
#endif

const char* SSID = "iPhone MB";
const char* PASS = "zweibierbitte";
const char* OTA_PASS = "brille123";

httpd_handle_t server = NULL;

#define RAHMEN "rahmen123"
static const char* STREAM_TYP  = "multipart/x-mixed-replace;boundary=" RAHMEN;
static const char* STREAM_KOPF = "\r\n--" RAHMEN "\r\nContent-Type: image/jpeg\r\nContent-Length: %u\r\n\r\n";

bool kameraStarten() {
  pinMode(36, OUTPUT_OPEN_DRAIN); digitalWrite(36, LOW);    // PWDN low = Kamera an
  pinMode(37, OUTPUT_OPEN_DRAIN); digitalWrite(37, LOW); delay(10);
  digitalWrite(37, HIGH); delay(30);                       // Reset loslassen

  camera_config_t c = {};
  c.pin_pwdn = -1;  c.pin_reset = -1;  c.pin_xclk = 17;
  c.pin_sccb_sda = 21;  c.pin_sccb_scl = 33;
  c.pin_d0 = 6;  c.pin_d1 = 7;  c.pin_d2 = 8;  c.pin_d3 = 9;
  c.pin_d4 = 10; c.pin_d5 = 11; c.pin_d6 = 12; c.pin_d7 = 13;
  c.pin_vsync = 35; c.pin_href = 18; c.pin_pclk = 14;
  c.xclk_freq_hz = 20000000;
  c.ledc_timer = LEDC_TIMER_0;  c.ledc_channel = LEDC_CHANNEL_0;
  c.pixel_format = PIXFORMAT_JPEG;
  c.frame_size = FRAMESIZE_VGA;         // 640 x 480: flüssig. HD = 720p, aber weniger Bilder/s
  c.jpeg_quality = 12;                  // kleiner = schöner, aber grössere Bilder
  c.fb_count = 2;
  c.fb_location = CAMERA_FB_IN_PSRAM;
  c.grab_mode = CAMERA_GRAB_LATEST;
  if (esp_camera_init(&c) != ESP_OK) return false;

  sensor_t* s = esp_camera_sensor_get();
  s->set_whitebal(s, 1);  s->set_awb_gain(s, 1);
  s->set_exposure_ctrl(s, 1);  s->set_gain_ctrl(s, 1);
  s->set_lenc(s, 1);  s->set_bpc(s, 1);  s->set_wpc(s, 1);
  // s->set_vflip(s, 1);   // falls das Bild auf dem Kopf steht
  // s->set_hmirror(s, 1); // falls es gespiegelt ist
#ifdef MIT_AUTOFOKUS
  ov5640.start(s);
  if (ov5640.focusInit() == 0) ov5640.autoFocusMode();
#endif
  return true;
}

esp_err_t seite(httpd_req_t* req) {
  const char* html =
    "<meta name=viewport content='width=device-width'>"
    "<body style='margin:0;background:#000'><img src='/stream' style='width:100%'></body>";
  httpd_resp_set_type(req, "text/html");
  return httpd_resp_send(req, html, HTTPD_RESP_USE_STRLEN);
}

esp_err_t stream(httpd_req_t* req) {
  char kopf[100];
  esp_err_t res = httpd_resp_set_type(req, STREAM_TYP);
  unsigned long t0 = millis(); int bilder = 0; size_t bytes = 0;
  while (res == ESP_OK) {
    camera_fb_t* fb = esp_camera_fb_get();
    if (!fb) { res = ESP_FAIL; break; }
    int n = snprintf(kopf, sizeof(kopf), STREAM_KOPF, (unsigned)fb->len);
    res = httpd_resp_send_chunk(req, kopf, n);
    if (res == ESP_OK) res = httpd_resp_send_chunk(req, (const char*)fb->buf, fb->len);
    bilder++; bytes += fb->len;
    esp_camera_fb_return(fb);
    if (millis() - t0 > 5000) {          // alle 5 s Bildrate im Serial Monitor
      Serial.printf("%.1f Bilder/s, %u KB pro Bild\n", bilder * 1000.0 / (millis() - t0),
                    (unsigned)(bytes / bilder / 1024));
      t0 = millis(); bilder = 0; bytes = 0;
    }
  }
  return res;                            // Browser geschlossen -> Stream endet
}

void setup() {
  Serial.begin(115200);
  Serial.println(kameraStarten() ? "Kamera OK" : "Kamera FEHLER");

  WiFi.begin(SSID, PASS);
  WiFi.setSleep(false);                  // volle WLAN-Geschwindigkeit für den Stream
  while (WiFi.status() != WL_CONNECTED) delay(300);
  ArduinoOTA.setHostname("brille");
  ArduinoOTA.setPassword(OTA_PASS);
  ArduinoOTA.begin();
  Serial.println("http://brille.local oder http://" + WiFi.localIP().toString());

  httpd_config_t cfg = HTTPD_DEFAULT_CONFIG();
  if (httpd_start(&server, &cfg) == ESP_OK) {
    httpd_uri_t u1 = {}; u1.uri = "/";       u1.method = HTTP_GET; u1.handler = seite;
    httpd_uri_t u2 = {}; u2.uri = "/stream"; u2.method = HTTP_GET; u2.handler = stream;
    httpd_register_uri_handler(server, &u1);
    httpd_register_uri_handler(server, &u2);
  }
}

void loop() {
  ArduinoOTA.handle();
  delay(10);
}