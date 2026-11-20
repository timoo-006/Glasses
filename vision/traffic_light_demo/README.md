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

Ein eigenes trainiertes Modell kann mit `--model PFAD_ZU_BEST.PT`
und `--model-mode state` verwendet werden. In diesem Modus kommt die Farbe
direkt aus der YOLO-Klasse, ohne HSV- oder Formpruefung. Unterstuetzt sind
`pedestrian_red/pedestrian_green` und `red/yellow/green/off`.
Die Mindestkonfidenz wird separat mit `--state-confidence 0.60` eingestellt;
die zeitliche Bestaetigung bleibt aktiv. Das erste Fussgaengermodell wurde
am 17.11.2026 trainiert und mit Laptopkamera und ESP-Stream ausprobiert.
Es liegt unter `models/pedestrian_best.pt` im Repository.
Anleitung: [Training](../traffic_light_training/README.md).

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Start ohne ESP

Mit dem enthaltenen Fussgaengermodell, aus diesem Ordner:

```powershell
.\.venv\Scripts\python.exe traffic_light_detector.py --model .\models\pedestrian_best.pt --model-mode state --state-confidence 0.60
```

Fuer die bisherige COCO-/HSV-Erkennung ohne diese Parameter zuerst
`models/yolo26n.pt` separat bereitstellen; siehe
[Einrichtung im Repository](../README.md).

Halte ein gut beleuchtetes Ampelbild innerhalb des eingezeichneten Rahmens vor
die Kamera. Eine erkannte Ampel wird mit einem blauen YOLO-Rahmen markiert. Die
farbige Lampe braucht einen sichtbaren Kontrast zu ihrer Umgebung. Eine Farbe
muss ueber mindestens eine Sekunde und in mindestens fuenf verschiedenen
ausgewerteten Bildern erkannt werden, bevor sie oben als
Ampelzustand angezeigt und gegebenenfalls an den ESP gesendet wird.
Kurze Erkennungsluecken bis 0,2 s duerfen die Bestaetigung ueberbruecken;
eine andere Farbe beginnt die Bestaetigung neu. Laengere Verarbeitungspausen
setzen die Bestaetigung zurueck. Wiederholte Anzeige desselben Frames zaehlt nicht.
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

Kameraempfang, Modellauswertung und Anzeige laufen getrennt. Der Empfang
behaelt nur das neueste dekodierte Bild. Die Auswertung holt uebersprungene
Bilder nicht nach. Nach Lesefehlern wird die Verbindung automatisch erneut
aufgebaut. Auch beim Warten auf die Verbindung bleibt das Fenster bedienbar.

Ohne aktuelles Bild oder aktuelles Auswertungsergebnis wechselt die Anzeige
auf `UNBEKANNT` und zeigt einen Hinweis statt eines eingefrorenen Livebilds.
Die Altersgrenze betraegt standardmaessig 0,5 s ab Empfang am Laptop und kann
mit `--frame-timeout 0.3` strenger eingestellt werden. Ein erkannter
Verbindungsabbruch setzt den Zustand sofort zurueck. Alte Ergebnisse aus einer
vorherigen Verbindung werden verworfen.

Die Anzeige nennt das Bildalter **ab Empfang** und die Geschwindigkeit der
Auswertung. Das ist keine Messung der gesamten Verzoegerung ab Kamerasensor:
Puffer im ESP und Netzwerk bleiben moeglich. Fuer den Praxistest eine Uhr
oder eine Bewegung vor der Kamera mit der Anzeige vergleichen.

Trainiertes Fussgaengermodell mit ESP (Modellpfad und IP anpassen):

```powershell
.\.venv\Scripts\python.exe traffic_light_detector.py --model .\models\pedestrian_best.pt --model-mode state --state-confidence 0.60 --stream http://172.20.10.2:81/stream
```

Standard ist CPU-Auswertung bei 640 Pixeln YOLO-Eingangsgroesse.
`--imgsz 960` erlaubt einen Vergleich mit hoeherer Aufloesung; `--device 0`
nutzt eine kompatible NVIDIA-GPU mit CUDA-PyTorch. Eine groessere Aufloesung
kann auf dem Laptop zu langsam sein. Bei dauerhaftem Hinweis "Warte auf
aktuelle Auswertung" zuerst Geschwindigkeit und Bildalter pruefen, statt die
Altersgrenze ungeprueft zu erhoehen.

## Fahrzeugmodell testen und Konflikte pruefen

Das ATLAS-Modell liegt unter `models/vehicle_atlas_v1_best.pt`. Zum
Einzeltest aus diesem Ordner starten:

```powershell
.\.venv\Scripts\python.exe traffic_light_detector.py --model .\models\vehicle_atlas_v1_best.pt --model-mode state --imgsz 640
```

Fuer die Fussgaengererkennung mit Gegenprobe kommt das ATLAS-Modell per
`--vehicle-model` dazu:

```powershell
.\.venv\Scripts\python.exe traffic_light_detector.py --model .\models\pedestrian_best.pt --model-mode state --vehicle-model .\models\vehicle_atlas_v1_best.pt --vehicle-imgsz 640
```

Mit `--stream` statt Laptopkamera klappt derselbe Aufruf ueber WLAN. Die
Gegenprobe wertet dasselbe Bild aus, wenn das Fussgaengermodell einen Treffer
hat. Bei mindestens 50 % Ueberlappung der kleineren Box zaehlt ein Fahrzeugtreffer
in Rot, Gelb oder Aus gegen Fussgaenger-Gruen und Fahrzeug-Gruen gegen
Fussgaenger-Rot als Konflikt. Ein Konflikt setzt die Ausgabe sofort auf
`UNBEKANNT` und startet die Farbbestaetigung neu. Die Anzeige markiert den
Widerspruch. Ohne passenden Fahrzeugtreffer gilt die normale Bestaetigung.

`--vehicle-imgsz` aendert die Eingabegroesse der Gegenprobe. Bei einem
640-x-480-Stream fuegt eine hoehere Eingabegroesse dem Kamerabild keine
Details hinzu. Ob die Erkennung davon profitiert, mit dem echten Stream
vergleichen. Die Gegenprobe prueft Farbwidersprueche. Die sichere Zuordnung
zur eigenen Querung bleibt offen.

## Walk, Drive und Pause testen

Alle vier Modelle liegen unter `models/`. Nach der Einrichtung der
Python-Umgebung aus diesem Ordner starten:

```powershell
.\.venv\Scripts\python.exe traffic_light_detector.py --model .\models\pedestrian_best.pt --model-mode state --vehicle-model .\models\vehicle_atlas_v1_best.pt --art-model .\models\art_pruefer_v1_best.pt --art-model-v2 .\models\art_pruefer_v2_best.pt --imgsz 640 --vehicle-imgsz 640
```

Im Fenster waehlt **W** Walk und **D** Drive. Mit **P** pausieren und
fortsetzen. V2 beurteilt die leuchtende Lampe in Graustufen. Ist kein
passender Ausschnitt vorhanden, beurteilt V1 das Gehaeuse. Mit
`--debug-art` erscheinen Version, Klasse und Konfidenz im Terminal.
Unter 15 px Boxbreite oder 0,70 Konfidenz gilt die Art als `unklar`
(`--min-art-px`, `--art-confidence`). Dann kommt nur ein roter Treffer
fuer die Bestaetigung infrage. Die Farbkonfliktpruefung bleibt in Walk aktiv.

Drive merkt sich nach der Farbbestaetigung die rote Fahrzeugampel, die der
Bildmitte am naechsten liegt. Danach wertet sie nur die zugeordnete Box aus.
Eine ueberlappende Box kann den Farbwechsel belegen. Ein Treffer
mit Abstandskriterium allein muss dieselbe Farbe haben. Bei einer Luecke
erscheint sofort `UNBEKANNT`; nach 1 s ohne passende Box gilt die Ampel als
verloren und die Demo wartet erneut auf Rot. Wer bei Gruen startet, braucht
einen einzelnen gruenen Fahrzeugtreffer nahe der Bildmitte ueber 2 s. Die
Schwellen sind mit `--drive-*` einstellbar und als Startwerte gedacht.
Moduswechsel und Pause setzen jede Bestaetigung zurueck.

Im Laptop-Test hat Drive die gezeigten Schweizer Fussgaengerampeln besser
ausgefiltert. Stehen eine rote und eine gruene Fahrzeugampel dicht
nebeneinander, bleibt die Zuordnung zur eigenen Spur unsicher. Die Leistung
mit der Brillenkamera steht noch aus.

Fuer die Touchpads den Aufruf mit `--stream http://<ESP-IP>:81/stream` und
`--esp-touch` ergaenzen. Dann bestimmt die Rev-A2-Firmware den Modus und
ob die Erkennung laeuft. Bei ausbleibendem Touch-Status zeigt die Demo
`UNBEKANNT`. Die Pinbelegung steht im [Firmware-README](../../firmware/README.md#touchpads-für-die-ampelerkennung).
Mit Q oder Esc beenden.

## Test mit der Brille

1. Rot und Gruen bestaetigen lassen, danach Ampel aus dem Bild nehmen.
2. Abstand, Bewegung und Szenen ohne Ampel pruefen.
3. Bei bestaetigter Farbe ESP ausschalten oder WLAN trennen: `UNBEKANNT`
   muss nach spaetestens etwa 0,5 s ohne frisches Bild erscheinen. Die Anzeige
   muss weiterhin bedienbar sein.
4. Verbindung wiederherstellen: neues Bild und erneute Farbbestaetigung abwarten.
5. Sichtbare Verzoegerung mit einer Uhr/Bewegung vergleichen und notieren.

Gelbe Fussgaengersignale und Fahrzeugampeln sind keine Klassen des
Fussgaengermodells. Unbekannte Signale koennen trotzdem falsch klassifiziert
werden. Auch die Auswahl der fuer die eigene Querung relevanten Ampel ist
noch nicht geloest. Am 17.11.2026 verlief ein erster Erkennungstest ueber den
ESP-Stream mit Moritz' bisheriger Kamerafirmware erfolgreich. Die 26 Offline-Tests
decken unter anderem Bildausfall, Wiederverbindung und Zustandswechsel ab.
WLAN-Ausfall, Wiederverbindung und tatsaechliche Verzoegerung sind noch mit
der Hardware zu pruefen. Die neue Platinen-Firmware wurde dabei nicht getestet.

## Texterkennung (optional)

Mit `--ocr` erkennt das Programm auf Tastendruck Text im grauen Rahmen und
liest ihn vor. Die Ampelerkennung laeuft dabei weiter. Ohne `--ocr` aendert
sich nichts, und die OCR-Pakete werden nicht gebraucht.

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

EasyOCR kommt absichtlich mit `--no-deps`, sonst zieht es
`opencv-python-headless` nach und das Kamerafenster funktioniert nicht mehr.
Standard ist PaddleOCR in einer eigenen Umgebung `.venv-paddle`, weil es ein
eigenes OpenCV und numpy mitbringt. Das Programm startet es selbst im
Hintergrund (`paddle_ocr_worker.py`). Fehlt `.venv-paddle`, weicht es
automatisch auf EasyOCR aus. Die Modelle liegen danach in `models/easyocr`
und `models/paddleocr` (nicht in Git), die Texterkennung laeuft offline.

Start mit ESP und Fussgaengermodell:

```powershell
.\.venv\Scripts\python.exe traffic_light_detector.py --model .\models\pedestrian_best.pt --model-mode state --state-confidence 0.60 --esp --ocr
```

| Option | Bedeutung |
| ------ | --------- |
| `--esp [ADRESSE]` | ESP suchen (`iip-brille.local`, `iip-brille`, `ampel-esp.local`, `192.168.4.1`) oder Adresse angeben |
| `--flip-stream`, `--flip-vertical` | ESP-Bild seitenverkehrt bzw. kopfueber korrigieren, beide zusammen = 180 Grad |
| `--photo-url`, `--no-photo` | OCR liest standardmaessig ein Einzelfoto von `http://<ESP>/capture`; `--no-photo` nimmt stattdessen das schaerfste Streambild |
| `--ocr-engine paddle\|easyocr` | Texterkennung waehlen (Standard: paddle) |
| `--ocr-languages de,en` | Sprachen; PaddleOCR nutzt nur die erste |
| `--voice NAME` | Stimme fuer das Vorlesen (Windows SAPI, macOS `say`, Linux espeak) |

Die Texterkennung bekommt das ungespiegelte Kamerabild ohne eingezeichnete
Rahmen. Gelesen wird nur Text, der im grauen Rahmen in der Bildmitte liegt.

## Webapp (Handy)

`web_server.py` startet dieselbe Erkennung ohne Kamerafenster und stellt sie
als Webseite bereit. Der Laptop rechnet; ein Handy im selben WLAN oder
Hotspot zeigt das Ergebnis an und spricht es. Kamerabilder werden nur im
Arbeitsspeicher verarbeitet. Zum Livebild der Entwickleransicht gehen sie als
JPEG an den Browser, gespeichert wird nichts.

```bash
../start_web.sh        # Windows: ..\start_web.bat
```

Das Skript nimmt dieselben Einstellungen wie `start.sh` (Fussgaengermodell,
ESP-Suche, Texterkennung). Liegen `vehicle_atlas_v1_best.pt` und
`art_pruefer_v1_best.pt` (optional `art_pruefer_v2_best.pt`) unter `models/`,
laedt es sie mit und schaltet Drive und die Touchpads frei. Weitere Optionen
werden durchgereicht, z. B. `--web-port 8080` oder `--window` fuer das
zusaetzliche Kamerafenster. Alle Optionen von `traffic_light_detector.py`
gelten auch hier.

Ohne Brille nimmt `../start_web.sh --webcam` die Laptopkamera statt des ESP
(andere Kamera: zusaetzlich `--camera 1`). Walk, Drive und Pause gehen dann
ueber die Webapp, die Touchpads entfallen. Texterkennung nutzt das normale
Kamerabild, Schrift muss also nah und gross im Bild sein. macOS fragt beim
ersten Start nach der Kameraerlaubnis fuer das Terminal.

Das Livebild der Entwickleransicht laeuft mit 15 Bildern/s. `--video-fps 25`
macht es fluessiger, `--video-fps 5` schont ein schwaches WLAN. Die
Hauptansicht am Handy laedt kein Video.

Nach dem Start stehen Adresse und QR-Code im Terminal, z. B.
`http://172.20.10.4:8000`. Am Laptop zeigt `http://localhost:8000/entwickler`
Livebild, Messwerte und denselben QR-Code.

Bedienung am Handy:

- **Start** schaltet den Ton auf diesem Geraet ein. Browser spielen Ton
  erst nach einem Antippen ab.
- **Ampel:** Ansage bei jedem Wechsel (Rot, Gruen, Gelb). „Keine Ampel“ erst
  nach 3 s ohne Ampel. Solange Gruen gilt, kommt alle 1,5 s ein kurzer Ton.
  Die Ampelansage unterbricht das Vorlesen von Text.
- **Text lesen** entspricht `T`, **Wiederholen** `R`, **Stopp** `S`. Der
  Text wird auf allen verbundenen Geraeten mit eingeschaltetem Ton vorgelesen.
- **Walk/Drive/Pause** entsprechen `W`, `D` und `P`. Webapp und Touchpads
  duerfen beide umschalten; die letzte Aktion gilt. Ohne Walk/Drive-Modelle
  gibt es nur Walk und Pause.
- Weitere Ansagen: Kamera getrennt oder wieder verbunden, Pause, Moduswechsel
  und Verbindungsverlust zum Laptop (danach alle 5 s ein Warnton).
- Jedes Geraet hat einen eigenen Ton-Schalter. Die Entwickleransicht startet
  ohne Ton.

Hinweise fuer den Hotspot-Betrieb:

- Beim iPhone-Hotspot „Kompatibilitaet maximieren“ einschalten; der ESP32
  kann nur 2,4 GHz.
- Beim ersten Start die Firewall-Frage am Laptop mit „Zulassen“ beantworten.
  Unter Windows das Hotspot-Netz als privates Netzwerk einstufen.
- Ueber `http://` (ohne Zertifikat) darf die Seite den Bildschirm nicht wach
  halten. Fuer Demos die automatische Bildschirmsperre am Handy ausschalten,
  sonst pausiert der Browser die Ansagen.
- Die Ansagen kommen immer von der Seite selbst, auch wenn VoiceOver oder
  TalkBack laufen. Alle Knoepfe sind fuer Screenreader beschriftet.

Die Webapp ist wie die Erkennung ein Forschungsprototyp und keine
verlaessliche Querungshilfe.

## Optionale Ausgabe an den ESP

```powershell
.\.venv\Scripts\python.exe traffic_light_detector.py --port COM5
```

Gesendet werden Zustandswechsel und alle 0,5 s der aktuelle Zustand, zum Beispiel:

```text
TRAFFIC_LIGHT:ROT
TRAFFIC_LIGHT:GELB
TRAFFIC_LIGHT:GRUEN
TRAFFIC_LIGHT:UNBEKANNT
```

Beim normalen Beenden wird nochmals `TRAFFIC_LIGHT:UNBEKANNT` gesendet.
Ein abgezogenes Kabel oder ein Prozessabsturz kann diese letzte Nachricht
verhindern. Der Empfaenger muss deshalb selbst bei ausbleibenden Nachrichten
auf `UNBEKANNT` wechseln (z.B. nach 1,5 s). Diese Empfaengerfunktion ist hier
nicht implementiert; die WLAN-Kamerafirmware wird durch diese Aenderung nicht
veraendert. Fuer den reinen ESP-Kamerastream bleibt `--port` unnoetig.
