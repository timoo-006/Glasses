# Früherer Versuchsaufbau mit dem XIAO ESP32-S3 Sense

Mit diesem Aufbau haben wir vor der Fertigung der eigenen Platine einzelne
Kamerabilder über USB ausgelesen. Für die Brille verwenden wir die
[Firmware der Rev A2](../../firmware/README.md) mit anderer Pinbelegung.

**Nur auf das XIAO-Modul flashen.** Der USB-Test ersetzt die installierte
Firmware und stellt keinen WLAN-Stream bereit.

Getestet mit ESP-IDF 6.1, 8 MB Flash und 8 MB Octal-PSRAM. Die Versionen
der Komponenten stehen in `dependencies.lock`.

## Aktiver Build

`main/CMakeLists.txt` kompiliert ausschliesslich `camera_test.c`.
Der Test wartet auf `CAPTURE` über USB Serial/JTAG, nimmt ein RGB565-Bild
mit 320 x 240 Pixeln auf und überträgt es Base64-kodiert. Danach wird der
Kameratreiber deinitialisiert. Dieser Modus hat lokal ein vollständiges Bild geliefert.

In einer eingerichteten ESP-IDF-Shell, in diesem Ordner:

```powershell
idf.py set-target esp32s3
idf.py build
# Nur bei gewünschtem Ersatz der installierten Firmware; COM-Port anpassen:
idf.py -p COM6 flash
```

Zum Empfangen wird Python mit `pyserial` gebraucht. Aus dem Ordner `vision` kann
die Umgebung der Erkennung verwendet werden:

```powershell
& .\traffic_light_demo\.venv\Scripts\python.exe .\sample_project\capture_image.py --port COM6 --output .\sample_project\camera_capture.bmp
```

Der Empfänger wartet ohne Gesamttimeout. Bei falscher Firmware oder fehlender
Antwort mit `Ctrl+C` abbrechen. Aktuell füllt er fehlende Rohbildbytes mit
Schwarz auf und meldet eine Warnung: Solche Bilder gelten nicht als fehlerfrei.

## Weitere Quellen

- `main.c`: alternativer serieller Empfänger für `TRAFFIC_LIGHT:...` mit LED-Ausgabe.
- `hello_test.c`: USB-Kommunikationsdiagnose.
- `official_take_picture.c` und `camera_pinout.h`: Kameradiagnose auf Basis des Beispiels.
- `read_hello.py`, `read_official_camera.py`: zugehörige Leser, derzeit fest auf COM6.

Diese Alternativen werden nicht automatisch mitgebaut. Sie enthalten eigene
`app_main`-Funktionen und dürfen nicht gleichzeitig eingebunden werden.
JPEG-Aufnahmen schlugen in den damaligen USB-Tests fehl. Eine allgemeine
Hardwaregrenze ist daraus nicht ableitbar.
