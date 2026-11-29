# Ampelerkennung mit XIAO ESP32-S3 Sense

Uni-Prototyp: Eine Laptopkamera oder ein ESP32-MJPEG-Stream liefert Bilder.
Die Erkennung laeuft auf dem Laptop. Das trainierte Fussgaengermodell erkennt
Rot und Gruen direkt. Alternativ sucht das COCO-Modell Ampelgehaeuse und
HSV-Farbfilter bestimmen darin die Signalfarbe. Ergebnisse werden zeitlich
stabilisiert. Es werden keine Kamerabilder gespeichert oder in eine Cloud gesendet.

## Projektstand

- Laptopkamera und ESP-WLAN-Stream wurden erfolgreich mit der Erkennung getestet.
- Standard: YOLO-Konfidenz 0,20; Farbe ca. 1 s bestaetigen; Verlust ca. 0,3 s.
- Das erste [Fussgaengermodell](traffic_light_training/README.md) wurde am
  17.11.2026 trainiert. Erste Tests mit Laptopkamera und ESP-Stream mit
  Moritz' bisheriger Kamerafirmware verliefen gut. Feldtests stehen noch aus.
- Modellauswahl: `--model <Pfad> --model-mode state --state-confidence 0.60`.
  Das Modell liegt unter `traffic_light_demo/models/pedestrian_best.pt`.
  Fahrzeugampeln/Gelb sind nicht
  Bestandteil dieses Zweiklassenmodells.
- Kameraempfang und Auswertung laufen im Hintergrund ohne Bildwarteschlange.
  Bei veralteten Bildern (> 0,5 s ab Empfang) erscheint `UNBEKANNT`;
  Verbindungsfehler loesen automatische Wiederverbindungsversuche aus.
- Die Erkennung ist ein Forschungsprototyp, keine verlaessliche Querungshilfe.

## Ordner

| Ordner | Inhalt |
| --- | --- |
| `traffic_light_demo/` | Laufende Erkennung: Webcam oder ESP-MJPEG ueber WLAN |
| `traffic_light_training/` | Datensatzaufbereitung, GPU-Pruefung, Training |
| `sample_project/` | ESP-IDF USB-Kameratest und alternative Diagnose-/Empfaengerquellen |

Die Firmware fuer die eigene Platine liegt unter
[`firmware/`](../firmware/README.md). Sie verwendet die Board-Library aus `IIP_Brille/`.
Der Stream muss auf dem ESP bereits eingerichtet sein. `sample_project` stellt
keinen WLAN-Stream bereit; dessen Flashen ersetzt die vorhandene ESP-Firmware.

## Schnellstart

PowerShell im Repository-Ordner oeffnen und in `vision` wechseln:

```powershell
cd .\vision
```

Alle folgenden Befehle werden aus `vision` ausgefuehrt:

```powershell
py -m venv .\traffic_light_demo\.venv
& .\traffic_light_demo\.venv\Scripts\python.exe -m pip install -r .\traffic_light_demo\requirements.txt
```

Die [Modelle fuer Walk und Drive](traffic_light_demo/models/README.md) sind
bereits enthalten. Den vollstaendigen Startbefehl fuer beide Modi findest du
in der [Demo-Anleitung](traffic_light_demo/README.md#walk-drive-und-pause-testen).

Nur fuer die bisherige COCO-/HSV-Erkennung oder ein neues Training wird das
Ausgangsmodell `yolo26n.pt` benoetigt. Es liegt nicht in Git.
Ein vorhandenes Modell nach `traffic_light_demo/models/yolo26n.pt` kopieren
oder einmal mit Internetverbindung laden:

```powershell
New-Item -ItemType Directory -Force .\traffic_light_demo\models | Out-Null
$Python = (Resolve-Path .\traffic_light_demo\.venv\Scripts\python.exe).Path
Push-Location .\traffic_light_demo\models
try { & $Python -c "from ultralytics import YOLO; YOLO('yolo26n.pt')" }
finally { Pop-Location }
```

Laptopkamera:

```powershell
& .\traffic_light_demo\.venv\Scripts\python.exe .\traffic_light_demo\traffic_light_detector.py --model .\traffic_light_demo\models\pedestrian_best.pt --model-mode state --state-confidence 0.60
```

ESP-Stream (IP-Adresse an das aktuelle WLAN anpassen):

```powershell
& .\traffic_light_demo\.venv\Scripts\python.exe .\traffic_light_demo\traffic_light_detector.py --model .\traffic_light_demo\models\pedestrian_best.pt --model-mode state --state-confidence 0.60 --stream http://172.20.10.2:81/stream
```

Laptop und ESP muessen einander im WLAN erreichen. Das Streambild wird nicht
gespiegelt. Die neue Firmware wird ueber ein zeitlich begrenztes Setup-WLAN
mit einem Router oder Handy-Hotspot verbunden. Anschliessend ist der Stream
unter `http://<zugewiesene-IP>:81/stream` erreichbar; `172.20.10.2` war die
Adresse beim bisherigen Hotspot-Test. Mit `Q` oder `Esc` im Bildfenster beenden.
Fuer den Stream ist kein
COM-Port erforderlich. Die optionale serielle Ergebnisausgabe benoetigt eine
passende Empfangsfirmware; sie steuert den WLAN-Webserver nicht automatisch.

Weitere Hinweise: [Erkennung](traffic_light_demo/README.md),
[Training](traffic_light_training/README.md), [Firmware](sample_project/README.md).

## Ampel- und Texterkennung per Skript

Die Skripte richten zusaetzlich die optionale Texterkennung ein und starten
alles mit dem Fussgaengermodell. Aus `vision` ausfuehren, unter Windows
`.bat` statt `.sh`:

```bash
./setup.sh   # einmalig mit Internet: .venv, .venv-paddle, OCR-Modelle
./start.sh   # Fussgaengermodell, ESP automatisch suchen, Texterkennung an
```

`start.sh` sucht den ESP unter `iip-brille.local`, `iip-brille`,
`ampel-esp.local` und `192.168.4.1`. Wird er nicht gefunden, die IP aus dem
USB-Monitor angeben: `./start.sh --esp 192.168.1.156`.
Im Bildfenster: `T` Text erkennen und vorlesen, `R` wiederholen,
`S` Vorlesen stoppen, `Q` beenden. Details:
[Texterkennung](traffic_light_demo/README.md#texterkennung-optional).

## Webapp fuer das Handy

```bash
./start_web.sh   # Windows: start_web.bat
```

Startet dieselbe Erkennung als Webapp. Laptop und ESP haengen am
Handy-Hotspot (oder im selben WLAN). Das Handy oeffnet die Adresse bzw. den
QR-Code aus dem Terminal, zeigt Ampelstatus und Text an und spricht beides.
Am Laptop zeigt `http://localhost:8000/entwickler` das Livebild. Ohne Brille
nimmt `./start_web.sh --webcam` die Laptopkamera (ohne Touchpads). `setup.sh`
installiert die noetigen Pakete (`requirements-web.txt`) auch in eine schon
eingerichtete Umgebung nach. Details:
[Webapp](traffic_light_demo/README.md#webapp-handy).

## Git und lokale Dateien

Dieser Projektteil liegt unter `vision/`. Die `.gitignore` im Repository-Stamm
schliesst lokale Umgebungen, weitere Modelle und generierte Dateien aus.
Die gezielten Ausnahmen sind die vier veroeffentlichten Demo-Gewichte in
`traffic_light_demo/models/`.

Vor dem Commit mit `git status --short` und nach dem gezielten Staging mit
`git diff --cached --stat` und `git diff --cached` pruefen, was hochgeladen wird.
Eine `.gitignore` entfernt keine Dateien, die im Ziel-Repo bereits getrackt sind.
Danach auf dem eigenen Branch committen und pushen.

Nicht enthalten: Python-Umgebungen, weitere Modelle, Datensaetze, Build-Ergebnisse,
private Testbilder, PC-spezifische IDE-Konfiguration und ZIP-Sicherungen.
Abhaengigkeiten, Modelle und Datensaetze behalten ihre jeweiligen Lizenzen;
dieses Verzeichnis vergibt keine neue Lizenz fuer Fremdmaterial.
