# Ampel- und Texterkennung fuer die Smart Glasses

Die Kamera am ESP (Seeed XIAO ESP32-S3 Sense) schickt ihr Bild per WLAN an den
Laptop. Der Laptop erkennt darauf Ampeln (YOLO und Farbfilter) und liest auf
Tastendruck Text vor (PaddleOCR). Alles laeuft lokal, ohne Internet.

Alle Befehle unten laufen im Ordner `vision` des Repos:

```bash
cd vision
```

| Ordner | Inhalt |
|--------|--------|
| `sample_project` | Firmware fuer den ESP: WLAN, Kamerastream, Foto in voller Aufloesung |
| `traffic_light_demo` | Programm fuer den Laptop: Ampel- und Texterkennung |
| `traffic_light_training` | Optional: eigenes YOLO-Modell trainieren |

Die Firmware fuer diesen Ablauf ist `sample_project`. Der Ordner `firmware/` im
Repo-Stamm ist die fruehere Testfirmware mit Webseite und eigenem Netz
`ESP32S3-CAM`; sie liefert kein Foto fuer die Texterkennung.

## 1. Laptop einrichten (einmalig, mit Internet)

macOS:

```bash
./setup.sh
```

Windows: `setup.bat` doppelklicken.

Das Skript braucht Python 3.10 bis 3.13 (getestet mit 3.12) und laedt etwa
2,5 GB (Python-Pakete, YOLO- und OCR-Modelle). Modelle und Umgebungen liegen
nicht in Git. Danach laeuft alles offline. Ein
zweiter Aufruf aendert an einer fertigen Einrichtung nichts. Ist `python3` eine
andere Version: `PYTHON=python3.12 ./setup.sh`.

## 2. ESP flashen

Voraussetzung ist ESP-IDF 6.1. Im ESP-IDF-Terminal (macOS vorher
`source ~/.espressif/tools/activate_idf_v6.1.sh`, Windows "ESP-IDF 6.1 CMD"):

```bash
cd sample_project
idf.py menuconfig
idf.py build flash monitor
```

### WLAN-Name und Passwort eintragen

Der ESP verbindet sich mit dem WLAN, in dem auch der Laptop ist (Heimnetz oder
Handy-Hotspot). Name und Passwort traegt jeder nur bei sich lokal ein, **nie**
in `sdkconfig.defaults` oder eine andere Datei, die ins Git kommt.

**Weg 1, menuconfig:** `idf.py menuconfig` oeffnen, mit den Pfeiltasten zu
**WLAN-Manager** und `Enter`. Dort `Standardnetz: Name (SSID)` und
`Standardnetz: Passwort` auswaehlen und eintippen. Mit `S` speichern, mit `Q`
beenden.

**Weg 2, direkt in der Datei:** In `sample_project/sdkconfig` diese zwei Zeilen
anpassen (die Datei entsteht beim ersten `idf.py build` oder `menuconfig`):

```text
CONFIG_WIFI_MANAGER_STA_SSID="Name des WLANs"
CONFIG_WIFI_MANAGER_STA_PASSWORD="dein-passwort"
```

Beide Wege schreiben in `sample_project/sdkconfig`. Die Datei ist von Git
ausgeschlossen, das Passwort wird also nie gepusht. Danach neu bauen und
flashen: `idf.py build flash monitor`.

Gross- und Kleinschreibung sowie Leerzeichen im Namen muessen genau stimmen.
Der ESP kann nur 2,4-GHz-WLAN. Beim iPhone-Hotspot deshalb unter
Einstellungen -> Persoenlicher Hotspot **"Kompatibilitaet maximieren"**
einschalten und die Hotspot-Seite offen lassen, bis der ESP verbunden ist.

Ohne WLAN-Eintrag oeffnet der ESP sofort sein eigenes Netz **Ampel-ESP**
(Passwort `ampel1234`), ist das eingetragene WLAN nicht erreichbar, nach etwa
20 Sekunden. Dann den Laptop mit diesem Netz verbinden.

Im Monitor steht danach `Erreichbar als ampel-esp.local` und die IP des ESP.
Den Monitor beendet man mit `Ctrl+]`. Klappt die Verbindung nicht, steht dort
ein Grund:

| Grund | Bedeutung |
|-------|-----------|
| 201 | Netz nicht gefunden: Name falsch, nur 5 GHz oder Antenne nicht eingesteckt |
| 15, 204 | Netz gefunden, Anmeldung scheitert: meist falsches Passwort |

## 3. AI starten

```bash
./start.sh
```

Windows: `start.bat`.

Das Programm sucht den ESP selbst, zuerst als `ampel-esp.local` im WLAN, danach
im ESP-Netz unter `192.168.4.1`. Findet es ihn nicht, die IP aus dem Monitor
angeben:

```bash
./start.sh --esp 192.168.1.156
```

| Taste | Funktion |
|-------|----------|
| `T` | Text im grauen Rahmen erkennen und vorlesen |
| `R` | Zuletzt erkannten Text noch einmal vorlesen |
| `S` | Vorlesen stoppen |
| `Q` / `Esc` | Beenden |

Fuer `T` holt das Programm ein Foto in voller Aufloesung (2048x1536) vom ESP.
Den Text dabei kurz ruhig halten.

Weitere Optionen werden einfach angehaengt:

| Option | Wirkung |
|--------|---------|
| `--ocr-engine easyocr` | EasyOCR statt PaddleOCR |
| `--flip-stream` | Bild seitenverkehrt zurueckspiegeln |
| `--flip-vertical` | Bild senkrecht spiegeln (beide zusammen: 180 Grad drehen) |
| `--port /dev/cu.usbmodem101` | Ampelzustand per USB an den ESP senden (Windows: `COM5`) |

Die Firmware dreht das Bild der OV3660-Kamera schon selbst richtig herum. Die
Flip-Optionen braucht es nur, wenn die Kamera anders eingebaut ist.

Ohne ESP, mit der Laptop-Kamera:

```bash
cd traffic_light_demo
.venv/bin/python traffic_light_detector.py
```

## Wenn es nicht klappt

- **"ESP-Kamera nicht gefunden"**: Laptop und ESP muessen im selben Netz sein.
  Uni- und Firmen-WLANs (z. B. eduroam) blockieren oft Verbindungen zwischen
  Geraeten, dann den Handy-Hotspot oder das Netz Ampel-ESP nehmen.
- **macOS fragt nach "Lokales Netzwerk"**: fuer das Terminal erlauben, sonst
  erreicht Python den ESP nicht.
- **Bild steht kopfueber**: ESP mit der aktuellen Firmware neu flashen.
- **Texterkennung startet nicht**: `./setup.sh` erneut ausfuehren. Fehlt
  PaddleOCR, weicht das Programm automatisch auf EasyOCR aus.

Mehr Details: [traffic_light_demo/README.md](traffic_light_demo/README.md).
