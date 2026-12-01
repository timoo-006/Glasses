# Smart Glasses

**Kamerabrille als Assistenzsystem für blinde und sehbehinderte Menschen.**
IIP-Projekt an der Hochschule Luzern (HSLU).

![Rendering der Brille](poster/glasses-render.png)

Die Brille erkennt den Zustand von Fussgängerampeln (Rot/Grün) und liest
gedruckten Text vor. Eine eigene Platine mit ESP32-S3 und OV5640-Kamera sitzt
in einem 3D-gedruckten Gestell und überträgt das Livebild per WLAN an ein
Notebook oder Fremdgerät. Dort laufen Erkennung, Texterkennung (OCR) und Sprachausgabe. Die
Brille selbst bleibt dadurch leicht, günstig und sparsam.

> **Hinweis:** Forschungsprototyp. Die Erkennung ist keine verlässliche.

## Systemüberblick

```mermaid
flowchart LR
    A["Brille<br/>ESP32-S3 + OV5640"] -- "MJPEG-Stream<br/>WLAN" --> B["Notebook<br/>Ampelerkennung · OCR · TTS"]
    A -- "Touchpads<br/>Walk / Drive / Pause" --> B
    B -- "Webapp<br/>Status und Sprache" --> C["Smartphone<br/>Kopfhörer"]
```

| Baustein | Umsetzung |
| --- | --- |
| PCB | Eigenes 4-Lagen-PCB (145 × 10 mm), ESP32-S3FN8, 8 MB Quad-PSRAM, 4 GB SD-NAND, IMU LSM6DSM, 3 Touchpads, Akkuinfrastruktur |
| Kamera | OV5640 über FPC, Stream bis 25 Bilder/s, Einzelbild 1024 × 768 |
| Energie | 2 × 130 mAh Li-Po parallel, Lader BQ24075, Akkuschutz und Deep Sleep in der Firmware |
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

## Schnellstart

### 1. Firmware flashen

Voraussetzung: [ESP-IDF 6.1](https://docs.espressif.com/projects/esp-idf/) und
ein Tag-Connect-Kabel TC2030 an J1. In einer ESP-IDF-Shell:

```powershell
cd firmware
idf.py build
idf.py -p COM3 flash monitor
```

Beim ersten Start öffnet die Brille das Setup-WLAN `IIP-Brille-…`. Das
einmalige Passwort steht im USB-Monitor. Danach im Portal das Ziel-WLAN
(2,4 GHz) eintragen. Weitere Updates sind per WLAN möglich (OTA). Details:
[Firmware](firmware/README.md).

### 2. Erkennung starten

Voraussetzung: Python 3 (getestet mit 3.13). Notebook und Brille im selben WLAN bzw.
Handy-Hotspot. Unter Windows aus dem Ordner `vision`:

```powershell
setup.bat       # einmalig, mit Internet: Python-Umgebungen und OCR-Modelle
start_web.bat   # Webapp, sucht die Brille automatisch
```

Wird die Brille nicht gefunden, die IP angeben: `start_web.bat --esp <IP>`.
Das Handy öffnet die angezeigte Adresse bzw. den QR-Code. Am Notebook zeigt
`http://localhost:8000/entwickler` das Livebild. Ohne Brille geht es mit der
Notebookkamera: `start_web.bat --webcam`. Unter Linux und macOS die
`.sh`-Skripte verwenden. Details: [Vision](vision/README.md).

## Projektstand

| Bereich | Stand |
| --- | --- |
| Platine Rev A2 | Gefertigt und in Betrieb. Kamera, WLAN-Stream, Akku- und Touch-Funktionen laufen. |
| Gehäuse | Druckteile vollständig, inklusive Tag-Connect-Zugang und Kabelkanal |
| Firmware | Setup-Portal mit gespeichertem WLAN, Stream, OTA mit Rollback, Deep Sleep mit Touch-Wecken |
| Ampelerkennung | Eigenes Modell für Fussgängerampeln trainiert, Tests mit Notebook- und Brillenkamera erfolgreich. Feldtests stehen aus. |
| Texterkennung | EasyOCR und PaddleOCR integriert, Sprachausgabe über die Webapp |

## Team

| Name | Schwerpunkt |
| --- | --- |
| Mauro Blatter | Hardware, PCB-entwicklung, Hardwareintegration |
| Timo Oswald | 3D-Design und Unterstützung Firmware |
| Valentin Müller | Kameralogik und Ampelerkennung |
| Moritz Rast | Firmware |

## Hinweise

- Im Repository liegen nur die vier veröffentlichten Demo-Modelle
  ([Übersicht](vision/traffic_light_demo/models/README.md)). Weitere Gewichte,
  Trainingsdaten, Python-Umgebungen und Build-Ergebnisse bleiben lokal.
- Verwendete Datensätze, Modelle und Bibliotheken unterliegen ihren eigenen
  Lizenzen.
- Es werden keine Kamerabilder gespeichert oder in eine Cloud übertragen. Die
  gesamte Auswertung läuft lokal auf dem Notebook.
