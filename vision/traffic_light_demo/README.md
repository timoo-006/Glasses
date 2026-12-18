# Ampelerkennung auf dem Laptop

Für die Webapp mit allen vier Modellen reicht der [Start aus dem Ordner vision](../README.md).
Die folgenden Befehle sind für Einzeltests in PowerShell aus `vision/traffic_light_demo` gedacht.

## Einrichtung

Mit `--model-mode state` liefern die trainierten YOLO-Modelle die Signalfarbe
direkt. Das Fussgängermodell kennt Rot und Grün, das Fahrzeugmodell zusätzlich
Gelb und Aus. Die Mindestkonfidenz für diese Modelle beträgt 0,60.

Beim früheren Vergleichsverfahren sucht ein auf COCO vortrainiertes Modell das
Gehäuse. Ein HSV-Filter bestimmt anschliessend die Farbe. Dafür wird zusätzlich
[`yolo26n.pt`](../README.md#ausgangsmodell-für-eigene-trainingsläufe) benötigt.

Wer bereits das Setup aus `vision` ausgeführt hat, kann diesen Schritt überspringen.
Für die reine Ampelerkennung genügen die folgenden Pakete:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Start ohne ESP

Mit dem enthaltenen Fussgängermodell, aus diesem Ordner:

```powershell
.\.venv\Scripts\python.exe traffic_light_detector.py --model .\models\pedestrian_best.pt --model-mode state --state-confidence 0.60
```

Die Ampel muss im Suchbereich liegen. Die Anzeige bestätigt eine Farbe nach
mindestens einer Sekunde und fünf verschiedenen ausgewerteten Bildern.
Lücken bis 0,2 s sind zulässig. Bei einer anderen Farbe beginnt die Bestätigung
neu. In Walk erlischt die Anzeige rund 0,3 s nach dem letzten Treffer.

Mit `--camera 1` lässt sich eine zweite Kamera wählen. `Q` oder `Esc` beendet
das Programm und gibt die Kamera frei.

## ESP-Kamera über WLAN

Für die eigene Platine startet `..\start_web.bat` die Webapp mit Bilddrehung
und Touchsteuerung. Für einen Einzeltest mit dem Fussgängermodell:

```powershell
.\.venv\Scripts\python.exe traffic_light_detector.py --model .\models\pedestrian_best.pt --model-mode state --esp --rotate 90 --flip-stream
```

Bei einem anderen MJPEG-Stream statt `--esp --rotate 90 --flip-stream` die
Option `--stream http://<IP>:81/stream` mit der passenden Adresse verwenden.

Der Laptop wertet jeweils das neueste Bild aus. Sind Bild oder Ergebnis
älter als 0,5 s, erscheint `UNBEKANNT`. Bei einem Verbindungsabbruch wird die
Anzeige sofort zurückgesetzt. Nach dem Wiederverbinden muss die Software die
Farbe erneut bestätigen. Das angezeigte Bildalter zählt ab Empfang am Laptop.
Die Übertragung vom Sensor bis zum Laptop ist darin nicht enthalten.

Die Auswertung läuft standardmässig auf der CPU. `--device 0` setzt eine
CUDA-fähige PyTorch-Installation voraus. Mit `--imgsz` und `--vehicle-imgsz`
lassen sich die Eingabegrössen der beiden Detektoren getrennt einstellen.
Wenn die Anzeige auf eine aktuelle Auswertung wartet, zuerst Bildalter
und Rechenzeit prüfen. Die Altersgrenze lässt sich mit `--frame-timeout` ändern.

## Fahrzeugmodell testen und Konflikte prüfen

Das ATLAS-Modell liegt unter `models/vehicle_atlas_v1_best.pt`. Zum
Einzeltest aus diesem Ordner starten:

```powershell
.\.venv\Scripts\python.exe traffic_light_detector.py --model .\models\vehicle_atlas_v1_best.pt --model-mode state --imgsz 640
```

Das Fahrzeugmodell dient in Walk als Gegenprüfung. Für einen Test ohne
die beiden Klassifikatoren:

```powershell
.\.venv\Scripts\python.exe traffic_light_detector.py --model .\models\pedestrian_best.pt --model-mode state --vehicle-model .\models\vehicle_atlas_v1_best.pt --vehicle-imgsz 640
```

Die Gegenprüfung vergleicht Treffer im selben Bild. Die Rahmen müssen sich
auf mindestens der Hälfte der kleineren Fläche überdecken. Bei einer grünen
Fussgängerampel widersprechen die Fahrzeugklassen Rot, Gelb und Aus. Bei
einer roten Fussgängerampel widerspricht Grün. In beiden Fällen erscheint
sofort `UNBEKANNT` und die Bestätigung beginnt von vorn.

## Walk, Drive und Pause testen

Alle vier Modelle liegen unter `models/`. Nach der Einrichtung der
Python-Umgebung aus diesem Ordner starten:

```powershell
.\.venv\Scripts\python.exe traffic_light_detector.py --model .\models\pedestrian_best.pt --model-mode state --vehicle-model .\models\vehicle_atlas_v1_best.pt --art-model .\models\art_pruefer_v1_best.pt --art-model-v2 .\models\art_pruefer_v2_best.pt --imgsz 640 --vehicle-imgsz 640
```

Mit **W** und **D** wechselt man zwischen Walk und Drive. **P** pausiert
die Auswertung oder setzt sie fort. Bei einem Wechsel oder einer Pause
verfällt die bisherige Bestätigung.

**Ampelart.** V2 prüft die Form der leuchtenden Fläche in Graustufen.
Nur wenn dieser Ausschnitt fehlt, prüft V1 das Gehäuse in Farbe.
Unter 15 Pixeln Rahmenbreite oder bei einer Konfidenz unter 0,70 bleibt
die Art unklar. Dann kommt nur Rot für die Bestätigung infrage.
`--debug-art` zeigt Modell, Klasse und Konfidenz. Die Grenzwerte lassen
sich mit `--min-art-px` und `--art-confidence` einstellen.

**Drive.** Nach der Rotbestätigung merkt sich die Software die rote Ampel
nahe der Bildmitte. Ein Farbwechsel zählt nur bei eindeutiger Überlappung
mit dem gemerkten Rahmen. Bei fehlender Zuordnung erscheint sofort
`UNBEKANNT`. Nach einer Sekunde ohne Treffer muss erneut Rot bestätigt werden.
Beim Start ist Grün möglich, wenn zwei Sekunden lang genau eine grüne Ampel
in den mittleren 30 % der Bildbreite liegt und im Suchbereich Rot ausbleibt.

**Touchpads.** Für den direkten Aufruf mit der Brille die Optionen
`--esp --rotate 90 --flip-stream --esp-touch` ergänzen. Fehlt der Touch-Status,
zeigt das Programm `UNBEKANNT`. Die [Pinbelegung](../../firmware/README.md#touchpads-für-die-ampelerkennung)
steht in der Firmware-Anleitung.

## Test mit der Brille

1. Ein rotes und ein grünes Signal nacheinander zeigen. Die Zeit bis zur Ansage messen.
2. Die Ampel aus dem Bild nehmen und die Rückkehr zu `UNBEKANNT` prüfen.
3. Das WLAN trennen und wieder verbinden. Eine alte Bestätigung darf nach dem Verbindungsabbruch nicht wieder erscheinen.
4. Bei benachbarten Ampeln mit verschiedenen Farben festhalten, welche Ampel die Software auswählt.

Die Zuordnung zur eigenen Spur oder Querung ist im Feld noch offen.
Bei acht Aufnahmen derselben gelben Schweizer Fussgängerampel meldete das
Fussgängermodell sechsmal Rot und zweimal keine Farbe.

## Texterkennung (optional)

Mit `--ocr` liest das Programm Text aus dem mittleren Bildbereich vor.
Die Ampelerkennung läuft währenddessen weiter. Die folgenden Tasten gelten
für das Kamerafenster:

| Taste | Funktion |
| ----- | -------- |
| `T`   | Text im aktuellen Bild erkennen und anschliessend vorlesen |
| `R`   | Zuletzt erkannten Text noch einmal vorlesen |
| `S`   | Vorlesen stoppen |

Einrichtung am einfachsten mit `../setup.sh` bzw. `..\setup.bat`. Von Hand:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-ocr.txt
.\.venv\Scripts\python.exe -m pip install --no-deps easyocr==1.7.2
.\.venv\Scripts\python.exe text_reader.py --engine easyocr --download-models
```

Das Setup installiert PaddleOCR in einer eigenen Umgebung, weil die
Versionen von OpenCV und NumPy von der Hauptumgebung abweichen.
Fehlt `.venv-paddle`, übernimmt EasyOCR. Die manuelle Installation oben
richtet nur EasyOCR ein. `--no-deps` verhindert dabei die zusätzliche
Installation von `opencv-python-headless`, das mit dem Kamerafenster kollidiert.

Für die Texterkennung beim ESP-Einzeltest den Aufruf um `--ocr` ergänzen.
Die Erkennung läuft lokal. Die Modelle liegen nach der Einrichtung in
`models/easyocr` und `models/paddleocr`.

| Option | Bedeutung |
| ------ | --------- |
| `--esp [ADRESSE]` | ESP suchen (`iip-brille.local`, `iip-brille`, `ampel-esp.local`, `192.168.4.1`) oder Adresse angeben |
| `--flip-stream`, `--flip-vertical` | ESP-Bild seitenverkehrt bzw. kopfüber korrigieren, beide zusammen = 180 Grad |
| `--photo-url`, `--no-photo` | OCR liest standardmässig ein Einzelfoto von `http://<ESP>/capture`; `--no-photo` nimmt stattdessen das schärfste Streambild |
| `--ocr-engine paddle\|easyocr` | Texterkennung wählen (Standard: paddle) |
| `--ocr-languages de,en` | Sprachen; PaddleOCR nutzt nur die erste |
| `--voice NAME` | Stimme für das Vorlesen (Windows SAPI, macOS `say`, Linux espeak) |

Die Texterkennung bekommt das ungespiegelte Kamerabild ohne eingezeichnete
Rahmen. Gelesen wird nur Text, der im grauen Rahmen in der Bildmitte liegt.

## Webapp (Handy)

Im Ordner `vision/traffic_light_demo` startet `..\start_web.bat` unter
Windows oder `../start_web.sh` unter Linux und macOS den Webserver.
Mit `--webcam` läuft die Webapp ohne Brille. `--web-port 8080` ändert
den Port, `--window` öffnet zusätzlich das Kamerafenster.

Die Adresse und der QR-Code stehen im Terminal. Die Hauptansicht erhält
Zustandsdaten über WebSocket. Die [Entwickleransicht](http://localhost:8000/entwickler)
zeigt zusätzlich das Livebild. `--video-fps` steuert dessen Bildrate
(Standard 15 Bilder/s). Sie sagt nichts darüber aus, wie viele Bilder
pro Sekunde das Modell auswertet.

- **Start** aktiviert den Ton auf dem jeweiligen Gerät. Die Entwickleransicht startet stumm.
- Eine neue Farbe wird einmal angesagt. Bei Grün ertönt alle 1,5 s ein kurzer Ton. Nach 3 s ohne Treffer folgt «Keine Ampel».
- **Text lesen**, **Wiederholen** und **Stopp** entsprechen den Tasten T, R und S. Eine neue Ampelansage unterbricht den Text.
- **Walk**, **Drive** und **Pause** lassen sich auch an der Brille wählen. Es gilt die letzte Eingabe.
- Bei Verbindungsverlust zum Laptop warnt die Webapp nach 2 s und danach alle 5 s.

Die Bildschirmsperre kann die Ansagen unterbrechen. Fehlt eine lokale
deutsche Stimme, kann der Browser Texte an einen Onlinedienst senden.
Für die Webapp und den unverschlüsselten Kamerastream verwenden wir
einen eigenen Hotspot.

## Optionale Ausgabe an den ESP

Die serielle Ausgabe ist für einen separaten Empfänger gedacht. Für die
WLAN-Brille ist kein COM-Port nötig. Zum Test den Kamerabefehl um
`--port COM5` ergänzen und den Port anpassen. Bei jeder Änderung und
alle 0,5 s sendet die Software den aktuellen Zustand:

```text
TRAFFIC_LIGHT:ROT
TRAFFIC_LIGHT:GELB
TRAFFIC_LIGHT:GRUEN
TRAFFIC_LIGHT:UNBEKANNT
```

Beim Beenden sendet das Programm nochmals `TRAFFIC_LIGHT:UNBEKANNT`.
Ein separater Empfänger muss bei ausbleibenden Nachrichten selbst auf
`UNBEKANNT` wechseln, etwa nach 1,5 s. Die Brillenfirmware wertet diese
seriellen Nachrichten nicht aus.
