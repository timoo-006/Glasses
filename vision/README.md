# Ampelerkennung mit XIAO ESP32-S3 Sense

Uni-Prototyp: Eine Laptopkamera oder ein ESP32-MJPEG-Stream liefert Bilder.
Die Erkennung laeuft auf dem Laptop. YOLO sucht Ampelgehaeuse; HSV-Farbfilter
und Formpruefungen bestimmen darin die Signalfarbe. Ergebnisse werden zeitlich
stabilisiert. Es werden keine Kamerabilder gespeichert oder in eine Cloud gesendet.

## Projektstand

- Laptopkamera und ESP-WLAN-Stream wurden erfolgreich mit der Erkennung getestet.
- Standard: YOLO-Konfidenz 0,20; Farbe ca. 1 s bestaetigen; Verlust ca. 0,3 s.
- Fussgaengersymbole und Handydisplay-Tests sind noch nicht robust.
- Training fuer vier Ampelzustaende ist vorbereitet, ein trainiertes eigenes
  Modell ist in diesem Verzeichnis nicht enthalten.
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

Das Ausgangsmodell `yolo26n.pt` liegt bewusst nicht in Git.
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
& .\traffic_light_demo\.venv\Scripts\python.exe .\traffic_light_demo\traffic_light_detector.py
```

ESP-Stream (IP-Adresse an das aktuelle WLAN anpassen):

```powershell
& .\traffic_light_demo\.venv\Scripts\python.exe .\traffic_light_demo\traffic_light_detector.py --stream http://172.20.10.2:81/stream --yolo-confidence 0.20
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

## Git und lokale Dateien

Dieser Projektteil liegt unter `vision/`. Die `.gitignore` im Repository-Stamm
schliesst lokale Umgebungen, Modelle und generierte Dateien aus.

Vor dem Commit mit `git status --short` und nach dem gezielten Staging mit
`git diff --cached --stat` und `git diff --cached` pruefen, was hochgeladen wird.
Eine `.gitignore` entfernt keine Dateien, die im Ziel-Repo bereits getrackt sind.
Danach auf dem eigenen Branch committen und pushen.

Nicht enthalten: Python-Umgebungen, Modelle, Datensaetze, Build-Ergebnisse,
private Testbilder, PC-spezifische IDE-Konfiguration und ZIP-Sicherungen.
Abhaengigkeiten, Modelle und Datensaetze behalten ihre jeweiligen Lizenzen;
dieses Verzeichnis vergibt keine neue Lizenz fuer Fremdmaterial.
