# Smart Glasses

IIP-Projekt an der Hochschule Luzern (HSLU)

![Rendering der Brille](poster/glasses-render.png)

Die 52 g schwere Brille überträgt das Kamerabild per WLAN an einen Laptop.
Dort erkennt die Software Fussgängerampeln («Walk») oder Fahrzeugampeln
(«Drive»). Das Smartphone liest die bestätigte Farbe über Kopfhörer vor.
Mit «Text lesen» lässt sich auch ein einzelner Bildausschnitt vorlesen.

Im Offline-Test erkannte das Fussgängermodell die Farbe auf 508 von 531
eindeutig auswertbaren Bildern richtig (95,7 %). An Kreuzungen mit mehreren
Ampeln ist die Zuordnung zur eigenen Querung noch offen. Die Ansage beschreibt
das erkannte Signal und gibt keine Freigabe zum Überqueren der Strasse.

## Systemüberblick

```mermaid
flowchart LR
    A["Brille<br/>ESP32-S3 + OV5640"] -- "MJPEG-Stream<br/>WLAN" --> B["Notebook<br/>Ampelerkennung · Texterkennung"]
    A -- "Touchpads<br/>Walk / Drive / Pause" --> B
    B -- "Webapp<br/>Status und Sprache" --> C["Smartphone<br/>Kopfhörer"]
```

| Baustein | Umsetzung |
| --- | --- |
| PCB | Eigenes 4-Lagen-PCB (145 × 10,2 mm), ESP32-S3FN8, 8 MB Quad-PSRAM, 4 GB SD-NAND, IMU LSM6DSM, 3 Touchpads, Akkuinfrastruktur |
| Kamera | OV5640 über FPC, MJPEG mit 1024 × 768 Pixeln, Zielwert 15 Bilder/s |
| Energie | 2 × 150 mAh Li-Po parallel, Lader BQ24075, Akkuschutz und Deep Sleep in der Firmware |
| Gehäuse | 3D-gedruckter Rahmen mit Plexiglaslinsen, Bügel mit Platinen- und Akkutasche |
| Firmware | ESP-IDF 6.1: WLAN-Setup-Portal, MJPEG-Stream, OTA-Update, Touch- und IMU-Steuerung |
| Erkennung | Trainierte YOLO-Modelle für Fussgänger- und Fahrzeugampeln, EasyOCR/PaddleOCR, Webapp fürs Handy |

## Repository-Struktur

| Ordner | Inhalt |
| --- | --- |
| [`HW/PCB`](HW/PCB/README.md) | KiCad-Projekt der Platine Rev A2, Schaltplan-PDF, Gerber, BOM und Bestückungsliste |
| [`HW/3DFiles`](HW/3DFiles/README.md) | Fusion-Modell des Gehäuses, STL-Druckteile, Linsenschablone |
| [`IIP_Brille`](IIP_Brille/README.md) | Board-Library: Pinbelegung und Hilfsfunktionen für Arduino und ESP-IDF |
| [`firmware`](firmware/README.md) | Firmware der Brille (Stream, WLAN, OTA, Akku, Touch, IMU) |
| [`vision`](vision/README.md) | Ampel- und Texterkennung, Webapp, Trainingsskripte |
| [`poster`](poster/) | Projektposter (HTML/PDF) und Rendering |

## Webapp starten

Für einen ersten Test reicht die Laptopkamera. Unter Windows braucht es
Python 3 (getestet mit 3.13) und für die Einrichtung eine Internetverbindung.
In PowerShell im Projektordner starten:

```powershell
cd .\vision
.\setup.bat
.\start_web.bat --webcam
```

Das Setup installiert die Python-Pakete und lädt die Modelle für die
Texterkennung. Die vier [Ampelmodelle](vision/traffic_light_demo/models/README.md)
sind bereits im Repository. Unter Linux und macOS dienen `./setup.sh` und
`./start_web.sh --webcam` demselben Zweck.

Am Laptop zeigt [die Entwickleransicht](http://localhost:8000/entwickler)
das Kamerabild. Für die Sprachausgabe den QR-Code im Terminal mit dem
Smartphone scannen und in der Webapp «Start» antippen.

## Mit der Brille testen

1. Auf einer neuen Platine zuerst die [Firmware installieren](firmware/README.md#bauen-und-flashen).
   Dafür verwenden wir ESP-IDF 6.1 und ein Tag-Connect-Kabel an J1.
2. Das Passwort für `IIP-Brille-…` steht beim Start im USB-Monitor.
   Im [Setup-Portal](firmware/README.md#wlan-einrichten) den 2,4-GHz-Hotspot
   des Smartphones auswählen. Den Laptop mit demselben Hotspot verbinden.
3. Den Webcam-Test beenden und im Ordner `vision` die Webapp mit
   `.\start_web.bat` starten. Falls die automatische Suche scheitert,
   die IP aus dem USB-Monitor mit `.\start_web.bat --esp <IP>` angeben.

Die [Anleitung zur Bildauswertung](vision/README.md) beschreibt die
Touchpads, die beiden Modi und die bisherigen Tests.

## Team

| Name | Schwerpunkt |
| --- | --- |
| Mauro Blatter | Hardware, PCB-Entwicklung, Hardwareintegration |
| Timo Oswald | 3D-Design und Unterstützung Firmware |
| Valentin Müller | Kameralogik und Ampelerkennung |
| Moritz Rast | Firmware, Webapp, Texterkennung und Sprachausgabe |

## Bilddaten und Datenschutz

Die automatische Auswertung läuft im Arbeitsspeicher des Laptops. Die
Hauptansicht der Webapp erhält Zustandsdaten, die Entwickleransicht auch
das Livebild. Über die Testseite lassen sich einzelne JPEGs auf dem
abrufenden Gerät speichern.

Stream und Webapp sind im selben Netz ohne Anmeldung erreichbar. Die
Übertragung ist unverschlüsselt. Wir verwenden deshalb einen eigenen
Hotspot. Je nach verfügbarer Stimme kann der Browser vorgelesenen Text
an einen Onlinedienst übermitteln.

Die [Modellübersicht](vision/traffic_light_demo/models/README.md) enthält
die Quellen und Lizenzhinweise zu den verwendeten Datensätzen und Modellen.
