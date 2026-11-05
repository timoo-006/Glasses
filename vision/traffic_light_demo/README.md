# Lokale Ampelerkennung

Dieses Programm verarbeitet das Livebild der Laptop-Kamera ausschliesslich
lokal im Arbeitsspeicher. Es speichert keine Bilder und verwendet kein Netzwerk.
Das lokal gespeicherte YOLO26n-Modell prueft zuerst, ob sich wirklich eine Ampel
im Bild befindet. Nur innerhalb der erkannten Ampel wird anschliessend nach
Rot, Gelb oder Gruen gesucht. Ohne YOLO-Ampel lautet das Ergebnis `UNBEKANNT`.
Der Farbfilter bewertet runde Fahrzeuglampen und rote oder gruene
Fussgaengersymbole parallel innerhalb der bestaetigten YOLO-Ampel. Eine
plausible ganze Fussgaengerfigur kann dadurch ihren runden Kopf als Kandidaten
ueberstimmen. Die YOLO-Mindestbewertung liegt standardmaessig bei 0,20.

## Einrichtung

Am einfachsten richtet `setup.sh` (macOS) bzw. `setup.bat` (Windows) im
Ordner `vision` alles ein. Es laedt auch das YOLO-Modell `models/yolo26n.pt`,
das nicht in Git liegt. Die folgenden Schritte erklaeren, was das Skript sonst
noch tut.

Die Texterkennung nutzt standardmaessig PaddleOCR. EasyOCR bleibt als
Alternative erhalten. Beide brauchen getrennte Umgebungen, weil PaddleOCR ein
eigenes OpenCV und ein aelteres numpy mitbringt, die YOLO, EasyOCR und das
Kamerafenster stoeren wuerden.

Hauptumgebung `.venv` (YOLO, Kamerafenster, EasyOCR):

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install --no-deps easyocr==1.7.2
.\.venv\Scripts\python.exe text_reader.py --engine easyocr --download-models
```

EasyOCR wird absichtlich mit `--no-deps` installiert: Sonst wuerde es
`opencv-python-headless` nachinstallieren, und das Kamerafenster ginge nicht
mehr. Der letzte Befehl laedt die EasyOCR-Modelle (ca. 95 MB) einmalig nach
`models\easyocr`.

PaddleOCR-Umgebung `.venv-paddle`:

```powershell
python -m venv .venv-paddle
.\.venv-paddle\Scripts\python.exe -m pip install setuptools
.\.venv-paddle\Scripts\python.exe -m pip install paddlepaddle==3.2.1 -i https://www.paddlepaddle.org.cn/packages/stable/cpu/
.\.venv-paddle\Scripts\python.exe -m pip install "paddleocr>=3.4.0"
.\.venv\Scripts\python.exe text_reader.py --download-models
```

Gestartet wird immer mit `.venv`. Das Programm startet PaddleOCR selbst im
Hintergrund aus `.venv-paddle` (siehe `paddle_ocr_worker.py`). Die Modelle
(ca. 130 MB) landen in `models\paddleocr`. Danach laeuft die Texterkennung ohne
Netzwerk. Fehlt `.venv-paddle`, weicht das Kamerafenster automatisch auf
EasyOCR aus und meldet das in der Konsole.

Unter macOS heisst das Python der Umgebungen `.venv/bin/python` und
`.venv-paddle/bin/python`. Auf Macs mit Apple-Chip gibt es nur die CPU-Version
von PaddlePaddle. Die GPU-Version (`paddlepaddle-gpu`, Index `cu126` statt
`cpu`) laeuft nur unter Windows oder Linux mit NVIDIA-Grafikkarte.

EasyOCR statt PaddleOCR waehlt man beim Start:

```powershell
.\.venv\Scripts\python.exe traffic_light_detector.py --ocr-engine easyocr
.\.venv\Scripts\python.exe text_reader.py --engine easyocr --image ..\sample_project\camera_capture.bmp
```

PaddleOCR nutzt nur ein Sprachmodell: das erste aus `--ocr-languages`
(Standard `de`). Das deutsche Modell liest auch englischen Text.

## Start ohne ESP

```powershell
.\.venv\Scripts\python.exe traffic_light_detector.py
```

Halte ein gut beleuchtetes Ampelbild innerhalb des eingezeichneten Rahmens vor
die Kamera. Eine erkannte Ampel wird mit einem blauen YOLO-Rahmen markiert. Die
farbige Lampe braucht einen sichtbaren Kontrast zu ihrer Umgebung. Eine Farbe
muss eine volle Sekunde lang stabil erkannt werden, bevor sie oben als
Ampelzustand angezeigt und gegebenenfalls an den ESP gesendet wird.
Wenn die bestaetigte Farbe verschwindet, wechselt der Zustand bereits nach etwa
0,3 Sekunden auf `UNBEKANNT`; kurze andere Fehlfarben verhindern das nicht.
Druecke `Q` oder `Esc`, um das Programm zu beenden und die Kamera freizugeben.

## Text erkennen und vorlesen

Im laufenden Kamerafenster gibt es zusaetzlich diese Tasten:

| Taste | Funktion |
|-------|----------|
| `T`   | Text im aktuellen Bild erkennen und anschliessend vorlesen |
| `R`   | Zuletzt erkannten Text noch einmal vorlesen |
| `S`   | Vorlesen stoppen |

Halte den Text innerhalb des grauen Rahmens in der Bildmitte und die Kamera
nach dem Druck auf `T` kurz ruhig. Das Programm sammelt dann knapp eine Sekunde
lang Bilder und liest das schaerfste davon. Gelesen wird nur Text, dessen Mitte
im Rahmen liegt; Schilder oder Werbung am Bildrand werden ignoriert. Wird
nichts gefunden, sagt das Programm das an und bittet, naeher heranzugehen.

Die Texterkennung (PaddleOCR, Deutsch und Englisch) nutzt das ungespiegelte
Kamerabild und braucht auf der CPU einige Sekunden. Sie laeuft im Hintergrund,
die Ampelerkennung laeuft also weiter. Der erkannte Text erscheint unten im
Bild und in der Konsole. Die Anzeige im Bild schreibt Umlaute als `ae`, `oe`,
`ue`, vorgelesen wird der Originaltext.

Vorgelesen wird mit der Sprachausgabe des Betriebssystems, ebenfalls lokal:
Windows nutzt die erste installierte deutsche Stimme (zum Beispiel Hedda),
macOS die Stimme Anna, Linux `espeak-ng`. Eine andere Stimme waehlt man so:

```powershell
.\.venv\Scripts\python.exe traffic_light_detector.py --voice Katja
```

Ohne Kamera, zum Beispiel mit einem Foto vom ESP:

```powershell
.\.venv\Scripts\python.exe text_reader.py --image ..\sample_project\camera_capture.bmp
```

Mit `--no-speak` wird der Text nur ausgegeben und nicht vorgelesen.

Falls die falsche Kamera geoeffnet wird:

```powershell
.\.venv\Scripts\python.exe traffic_light_detector.py --camera 1
```

## Kamerabild vom ESP-Stream

Statt der Laptop-Kamera kann das Programm den MJPEG-Stream des ESP auswerten.
Mit der Firmware aus `sample_project` genuegt `--esp` (das macht auch
`start.sh` bzw. `start.bat` im Ordner `vision`):

```powershell
.\.venv\Scripts\python.exe traffic_light_detector.py --esp
```

Das Programm sucht den ESP dann zuerst per mDNS als `ampel-esp.local` (ESP und
Laptop im selben WLAN) und danach unter `192.168.4.1` (Laptop im eigenen Netz
"Ampel-ESP" des ESP). Das ESP-Netz hat kein Internet; das ist in Ordnung,
Ampel- und Texterkennung laufen komplett lokal. Klappt die Suche nicht, etwa
weil Windows keine `.local`-Namen aufloest, die IP aus dem seriellen Monitor
angeben:

```powershell
.\.venv\Scripts\python.exe traffic_light_detector.py --esp 192.168.1.156
```

Andere Firmware, zum Beispiel das Espressif-Beispiel `CameraWebServer`, startet
man mit der vollstaendigen Stream-Adresse. Die Startseite des ESP ist meist
eine Webseite, in die das Bild nur eingebettet ist; die Stream-Adresse bekommt
man im Browser per Rechtsklick auf das Kamerabild -> "Bildadresse kopieren".
Danach den Browser-Tab schliessen, der ESP bedient meist nur einen Zuschauer.

```powershell
.\.venv\Scripts\python.exe traffic_light_detector.py --stream http://192.168.4.1:81/stream
```

Wird versehentlich die Adresse der Webseite angegeben, meldet das Programm das
und nennt die typische Stream-Adresse.

Der OV3660 liefert sein Bild kopfueber; die Firmware aus `sample_project` dreht
es deshalb direkt im Sensor. Kommt das Bild trotzdem falsch an, etwa weil die
Kamera anders eingebaut ist, korrigiert das Programm es. Spiegelschrift stoert
die Ampelerkennung nicht, die Texterkennung aber schon. Seitenverkehrt:

```powershell
.\.venv\Scripts\python.exe traffic_light_detector.py --esp --flip-stream
```

Steht das Bild auf dem Kopf (Schrift kopfueber und spiegelverkehrt), hilft
`--flip-vertical`. Steht es auf dem Kopf, ist aber nicht spiegelverkehrt,
beide Optionen zusammen angeben; das dreht das Bild um 180 Grad:

```powershell
.\.venv\Scripts\python.exe traffic_light_detector.py --esp --flip-vertical
.\.venv\Scripts\python.exe traffic_light_detector.py --esp --flip-stream --flip-vertical
```

### Hochaufgeloestes Foto fuer die Texterkennung

Der Stream laeuft mit 640x480, damit die Ampelerkennung fluessig bleibt. Darin
sind Buchstaben oft nur wenige Pixel hoch. Mit der Firmware aus
`sample_project` holt das Programm deshalb nach `T` ein Einzelfoto in voller
Sensoraufloesung (OV3660: 2048x1536) von `http://<ESP-IP>/capture` (Port 80)
und liest den Text daraus. Waehrenddessen steht der Stream etwa eine Sekunde.
`--flip-stream` und `--flip-vertical` gelten auch fuer das Foto.

Die Foto-Adresse wird aus der Stream-Adresse abgeleitet. Ist sie anders, oder
soll wie frueher aus dem Stream gelesen werden:

```powershell
.\.venv\Scripts\python.exe traffic_light_detector.py --stream http://192.168.4.1:81/stream --photo-url http://192.168.4.1/capture
.\.venv\Scripts\python.exe traffic_light_detector.py --esp --no-photo
```

Klappt das Foto nicht, etwa mit aelterer Firmware ohne `/capture`, meldet das
Programm das in der Konsole und liest wie bisher das schaerfste Streambild.

## Optionale Ausgabe an den ESP

```powershell
.\.venv\Scripts\python.exe traffic_light_detector.py --port COM5
```

Gesendet werden nur Zustandswechsel als Text, zum Beispiel:

```text
TRAFFIC_LIGHT:ROT
TRAFFIC_LIGHT:GELB
TRAFFIC_LIGHT:GRUEN
TRAFFIC_LIGHT:UNBEKANNT
```

Die Firmware aus `sample_project` zeigt den Zustand an der LED des XIAO:
Rot leuchtet dauerhaft, Gelb blinkt langsam, Gruen blinkt schnell. Unter macOS
heisst der Port zum Beispiel `/dev/cu.usbmodem101`. Waehrenddessen darf kein
`idf.py monitor` laufen, sonst ist der Port belegt.
