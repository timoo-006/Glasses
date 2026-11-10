# ESP32-S3 USB-Kameratest

Zielhardware: Seeed XIAO ESP32-S3 Sense. Zuletzt lokal verwendet: ESP-IDF 6.1,
8 MB Flash, 8 MB octal PSRAM. Die Komponentenstaende stehen in `dependencies.lock`.

**USB-Testfirmware.** Ein Flash ersetzt den auf dem ESP
vorhandenen Webserver. Fuer die WLAN-Ampelerkennung ist kein Flash dieses
Projekts notwendig. Die Firmware fuer die eigene Platine liegt unter
[`firmware/`](../../firmware/README.md). Deren Pinbelegung unterscheidet sich
vom XIAO; die beiden Firmware-Projekte sind nicht austauschbar.

## Aktiver Build

`main/CMakeLists.txt` kompiliert ausschliesslich `camera_test.c`.
Der Test wartet auf `CAPTURE` ueber USB Serial/JTAG, nimmt ein RGB565-Bild
mit 320 x 240 Pixeln auf und uebertraegt es Base64-kodiert. Danach wird der
Kameratreiber deinitialisiert. Dieser Modus hat lokal ein vollstaendiges Bild geliefert.

In einer eingerichteten ESP-IDF-Shell, in diesem Ordner:

```powershell
idf.py set-target esp32s3
idf.py build
# Nur bei gewuenschtem Ersatz der installierten Firmware; COM-Port anpassen:
idf.py -p COM6 flash
```

Zum Empfangen wird Python mit `pyserial` gebraucht. Aus dem Ordner `vision` kann
die Umgebung der Erkennung verwendet werden:

```powershell
& .\traffic_light_demo\.venv\Scripts\python.exe .\sample_project\capture_image.py --port COM6 --output .\sample_project\camera_capture.bmp
```

Der Empfaenger wartet ohne Gesamttimeout. Bei falscher Firmware oder fehlender
Antwort mit `Ctrl+C` abbrechen. Aktuell fuellt er fehlende Rohbildbytes mit
Schwarz auf und meldet eine Warnung: Solche Bilder gelten nicht als fehlerfrei.

## Weitere Quellen

- `main.c`: alternativer serieller Empfaenger fuer `TRAFFIC_LIGHT:...` mit LED-Ausgabe.
- `hello_test.c`: USB-Kommunikationsdiagnose.
- `official_take_picture.c` und `camera_pinout.h`: Kameradiagnose auf Basis des Beispiels.
- `read_hello.py`, `read_official_camera.py`: zugehoerige Leser, derzeit fest auf COM6.

Diese Alternativen werden nicht automatisch mitgebaut. Sie enthalten eigene
`app_main`-Funktionen und duerfen nicht gleichzeitig eingebunden werden.
JPEG-Aufnahmen schlugen in den damaligen USB-Tests fehl; eine allgemeine
Hardwaregrenze ist daraus nicht ableitbar.
