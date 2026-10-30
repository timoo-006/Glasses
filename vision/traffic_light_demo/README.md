# Lokale Ampelerkennung

Dieses Programm verarbeitet das Livebild der Laptop-Kamera oder eines
ESP32-MJPEG-Streams lokal im Arbeitsspeicher. Es speichert keine Bilder.
Bei `--stream` werden die Kamerabilder ueber das Netzwerk empfangen.
Das lokal gespeicherte YOLO26n-Modell prueft zuerst, ob sich wirklich eine Ampel
im Bild befindet. Nur innerhalb der erkannten Ampel wird anschliessend nach
Rot, Gelb oder Gruen gesucht. Ohne YOLO-Ampel lautet das Ergebnis `UNBEKANNT`.
Der Farbfilter bewertet runde Fahrzeuglampen und rote oder gruene
Fussgaengersymbole parallel innerhalb der bestaetigten YOLO-Ampel. Eine
plausible ganze Fussgaengerfigur kann dadurch ihren runden Kopf als Kandidaten
ueberstimmen. Die YOLO-Mindestbewertung liegt standardmaessig bei 0,20.

## Einrichtung

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Start ohne ESP

Vor dem ersten Start das Modell `models/yolo26n.pt` bereitstellen; siehe
[Einrichtung im Repository](../README.md). Modellgewichte werden nicht mit Git verteilt.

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

Falls die falsche Kamera geoeffnet wird:

```powershell
.\.venv\Scripts\python.exe traffic_light_detector.py --camera 1
```

## ESP-Kamera ueber WLAN

```powershell
.\.venv\Scripts\python.exe traffic_light_detector.py --stream http://172.20.10.2:81/stream --yolo-confidence 0.20
```

IP-Adresse anpassen. Laptop und ESP muessen im selben erreichbaren Netzwerk
sein. Der ESP benoetigt bereits eine laufende MJPEG-Webserver-Firmware.
Das Streambild wird nicht gespiegelt. Die Auswertung erfolgt weiterhin auf
dem Laptop. Fuer diesen Eingang wird kein `--port` benoetigt.

Bekannte Grenzen: Der aktuelle Streamleser verarbeitet Bilder der Reihe nach;
bei langsamer Erkennung kann Verzoegerung entstehen. WLAN-Abbrueche werden
noch nicht automatisch durch Wiederverbinden behandelt. Nach einem Abbruch
Verbindung pruefen und das Programm neu starten.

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

Der ESP benoetigt dafuer spaeter eine passende serielle Empfangsfirmware.
