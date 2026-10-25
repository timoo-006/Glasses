# Firmware (ESP32-S3)

Firmware für den ESP32-S3 in der Brille. Der ESP macht sein eigenes WLAN auf und schickt das Kamerabild als MJPEG-Stream an ein Handy oder Notebook, wo später die Ampelerkennung läuft. Zum Testen gibt es eine Webseite mit Livebild, Signalstärke, Bildrate und Durchsatzmessung.

Der ganze Code steht in `main/main.c`, die Webseite in `main/index.html`.

## Hardware

- ESP32-S3 mit 8 MB Flash und 8 MB Octal-PSRAM (ESP32-S3R8)
- Kamera am DVP-Port, Pinbelegung in `main/main.c` (die gleiche wie beim Seeed XIAO ESP32S3 Sense)
- Log und Flashen über den USB-Port vom ESP32-S3

## Bauen und flashen

Wir benutzen ESP-IDF 6.1.

```sh
idf.py build flash monitor
```

Beim ersten Bauen lädt ESP-IDF die Kamera-Komponente `espressif/esp32-camera` herunter (Version steht in `dependencies.lock`).

Die `sdkconfig` wird beim Bauen aus `sdkconfig.defaults` erzeugt und kommt nicht ins Repo. Einstellungen, die alle brauchen, gehören deshalb in `sdkconfig.defaults`.

## Benutzen

1. Handy oder Notebook mit dem WLAN `ESP32S3-CAM` verbinden, Passwort `esp32cam`
2. http://192.168.4.1/ öffnen

| Adresse | Inhalt |
|---|---|
| `http://192.168.4.1/` | Webseite mit Livebild und Messwerten |
| `http://192.168.4.1:81/stream` | MJPEG-Stream |
| `http://192.168.4.1/status` | Messwerte als JSON |
| `http://192.168.4.1/speedtest` | 4 MB Download zum Messen vom Durchsatz |

Den Stream kann man z.B. in Python mit OpenCV lesen:

```python
import cv2

cap = cv2.VideoCapture("http://192.168.4.1:81/stream")
ok, frame = cap.read()
```
