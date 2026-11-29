# Firmware für die IIP-Brille

Die Firmware überträgt Kamerabilder per WLAN und überwacht den Akku. Sie ist
für die **eigene Platine Rev A2** vorgesehen, nicht für den XIAO. Pins und
Kamerakonfiguration kommen aus [IIP_Brille](../IIP_Brille/README.md).

Grundlage ist die Firmware aus Commit `740628d` des Branches `moritz`.
Die Board-Library stammt aus `c381c67` auf `main` und ist unverändert eingebunden.

## Bauen und flashen

ESP-IDF 6.1, Ziel `esp32s3`, 8 MB Flash und **Quad-PSRAM**. Octal-PSRAM würde
GPIO33–37 belegen und ist für diese Platine falsch. Ein Build mit falschem
PSRAM-Modus wird im Code abgelehnt.

In einer eingerichteten ESP-IDF-Shell, aus dem Ordner `firmware`:

```powershell
idf.py build
# Erst an der eigenen Platine; COM-Port anpassen:
idf.py -p COM6 flash monitor
```

Bei einem alten Build die lokale `sdkconfig` sichern und neu aus
`sdkconfig.defaults` erzeugen. Alte Octal-Einstellungen werden nicht allein
durch eine Änderung der Defaults überschrieben. Generierte Dateien liegen
unter `build/` und werden nicht eingecheckt. Der Build brennt keine eFuses.

## WLAN einrichten

1. USB-Monitor öffnen und die Brille starten. Dort erscheinen der WLAN-Name
   `IIP-Brille-…` und ein zufälliges, nur für diesen Start gültiges Setup-Passwort.
2. Mit diesem WPA2-WLAN verbinden. Das Captive Portal öffnet sich automatisch,
   soweit das Endgerät es unterstützt. Sonst `http://192.168.4.1/` öffnen.
3. Name und Passwort eines 2,4-GHz-WLANs oder Handy-Hotspots eingeben.
4. Nach erfolgreicher Verbindung zeigt das Portal kurz die neue IP. Das
   Setup-WLAN wird danach abgeschaltet. Die IP steht auch im USB-Monitor.
5. Das Notebook wieder mit dem Zielnetz verbinden und `http://<IP>/` öffnen.
   Beim iPhone-Hotspot gegebenenfalls „Kompatibilität maximieren“ aktivieren.

Das Setup endet spätestens nach rund **180 Sekunden**, auch bei falschen
Zugangsdaten. Ohne Verbindung geht die Brille danach in Deep Sleep bis zum
Reset. Bei einem späteren WLAN-Ausfall versucht sie bis zu 60 Sekunden eine
erneute Verbindung. Sie öffnet dabei kein weiteres Setup-WLAN.

WLAN-Zugangsdaten bleiben nur im RAM. Nach Reset, Stromausfall oder Deep Sleep
ist die Einrichtung erneut nötig. Eine dauerhafte Speicherung ist noch nicht
implementiert. Das ist insbesondere beim mobilen Einsatz zu berücksichtigen.
Ausnahme: der Neustart nach einem Update per WLAN (siehe unten).

## Schlafen und Wecken

- Nach **5 Minuten ohne Nutzung** (kein Kamerabild, keine Berührung) geht die
  Brille in Deep Sleep. `/status` zeigt die Restzeit in `sleep_in_s`.
- **IMU:** Liegt die Brille etwa 2 Minuten still, geht sie auch mit laufendem
  Stream schlafen (abgelegt, Laptop streamt weiter). Der LSM6DSM erkennt das
  selbst und gibt dann einen kurzen Puls auf INT1 (GPIO34, gemessen: Puls,
  kein Pegel). Eingerichtet wird er einmal beim Start über I2C, vor der
  Kamera; danach zählt die Firmware nur die Pulse per Interrupt. Bei
  ausgeschalteter Kamera prüft sie zusätzlich das Ruhe-Bit im Register.
  Nicht innerhalb 1 min nach einem Update. `/status` zeigt `imu_ready` und
  `imu_still_events`, `/imu` (nur bei ausgeschalteter Kamera) die Register.
- Sofort schlafen: Knopf „Brille schlafen“ in der Webapp (zweimal tippen) oder
  `POST /sleep`. Im Deep Sleep lädt der Akku am besten.
- **Wecken:** irgendein Touchpad berühren. Erschütterungen wecken nicht, die
  Pads reagieren nur auf einen Finger. Ruhewert und Schwelle stehen beim
  Einschlafen im Log.
- Die WLAN-Daten bleiben dafür im RTC-Speicher: Nach dem Wecken verbindet sich
  die Brille ohne Portal. Akku ab löscht sie wie bisher.
- Sind die Touchpads nicht bereit, schläft die Brille nicht ein, sonst wäre sie
  nur noch per Akku ab/an zu wecken.

## Update per WLAN (OTA)

Die Flash-Aufteilung hat zwei App-Partitionen (`partitions.csv`). Eine neue
Firmware landet in der freien Partition, die alte bleibt als Reserve.

**Einmalig:** Wer von einer Firmware ohne OTA kommt, muss einmal per USB
flashen (`idf.py -p COM6 flash`), weil sich Partitionstabelle und Bootloader
ändern. Vorher die lokale `sdkconfig` löschen, damit sie neu aus
`sdkconfig.defaults` entsteht.

**Passwort:** Im Ordner `firmware` die Datei `ota_password.txt` anlegen, eine
Zeile mit 12 bis 64 Zeichen (`A-Z a-z 0-9 _ . -`). Sie steht in `.gitignore`;
das Passwort im Team direkt weitergeben. Ohne die Datei ist OTA in der Firmware
aus. Nach dem Anlegen oder Ändern einmal `idf.py reconfigure`.

**Update:** Brille im WLAN, dann

```powershell
idf.py build
python tools/ota_upload.py 192.168.1.146
```

Das Skript prüft zuerst das Passwort, lädt `build/smart_glasses.bin` hoch und
wartet, bis die Brille wieder da ist. Die Firmware-Version steht in `/status`.

- Nur über das Heim-WLAN, nicht im Setup-WLAN, und nicht bei schwachem Akku.
- Während des Uploads ist die Kamera aus, ein laufender Stream bricht ab.
- Nach einem falschen Passwort werden 5 s lang alle Versuche abgelehnt.
- Die WLAN-Daten werden für diesen einen Neustart im RTC-Speicher gehalten
  (nicht im Flash). Klappt die Verbindung nicht, läuft wie gewohnt das
  Setup-Portal.
- **Rollback:** Die neue Firmware gilt erst als gut, wenn sie sich mit dem WLAN
  verbunden hat. Stürzt sie vorher ab oder geht in Deep Sleep, startet beim
  nächsten Mal wieder die alte.
- Übertragung per HTTP: Das Passwort geht im Klartext durchs WLAN. Für den
  Prototyp im eigenen WLAN in Ordnung, nicht in offenen Netzen verwenden.

## Kamera und Webseite

| Adresse | Funktion |
| --- | --- |
| `/` | Livebild starten/stoppen, Akku, Signalstärke und Datenrate |
| `/status` | Messwerte und Touchpad-Zustand als JSON, ohne WLAN-Zugangsdaten |
| `/capture` | Ein JPEG herunterladen, 1024 × 768 (4:3, volle Sensorhöhe) |
| `:81/stream` | MJPEG-Stream für Browser oder Erkennung, Bildrate mit `?fps=1` bis `25` (Standard 15) |
| `/speedtest` | 4 MB zum Messen des Durchsatzes |

Die Kamera bleibt beim Setup aus und startet erst beim Abruf eines Bildes.
Nach 15 Sekunden ohne Bildabruf wird sie deinitialisiert und in Power-down
versetzt. PWDN und RESET werden ausschliesslich über die Open-Drain-Funktionen
der Library geschaltet. XCLK verwendet LEDC Timer 0/Kanal 0.

Der Stream begrenzt die Last über eine Ziel-Bildrate (Standard 15 fps): Nach
jedem Bild wird nur die Restzeit bis zum nächsten Bild gewartet. Solange die
Kamera läuft, ist das WLAN-Stromsparen aus, weil der Modem-Sleep die
Bestätigungen vom Laptop verzögert und so den Durchsatz bremst. Geht die Kamera
in Power-down, ist das Stromsparen wieder an. Die Kamera nutzt drei Bildpuffer
im PSRAM, der Stream-Socket sendet ohne Nagle-Verzögerung (`TCP_NODELAY`).
Das ersetzt keine Temperaturmessung am fertigen Aufbau. Schärfe, Ausrichtung,
Bildrate und Erwärmung müssen noch an der Platine geprüft werden. IMU und SD-NAND sind hier noch nicht angebunden.
Einzelbilder werden auf dem verbundenen Gerät gespeichert.

## Touchpads für die Ampelerkennung

| Pad | ESP32-S3-GPIO (Touch-Kanal) | Aktuelle Belegung |
| --- | --- | --- |
| TP1 | GPIO1 | Ampelerkennung auf dem Laptop pausieren oder fortsetzen |
| TP2 | GPIO2 | Walk wählen |
| TP3 | GPIO4 | Drive wählen |

Die GPIOs entsprechen der [Pinbelegung der Rev A2](../IIP_Brille/src/brille_pins.h).
Die Aktionen stehen in `actions[]` in [touch_controls.c](main/touch_controls.c)
in der Reihenfolge TP1, TP2, TP3. Falls ein GPIO in einem anderen Firmware-Teil
bereits verwendet wird, den entsprechenden Eintrag vor dem Build auf
`NO_ACTION` setzen. Die Ampelsteuerung registriert diesen Touch-Kanal dann
nicht. Beispiel: `{ TOGGLE_RECOGNITION, SELECT_WALK, NO_ACTION }` gibt TP3 frei.

Die Firmware startet im Modus Walk mit eingeschalteter Erkennung und stellt
den aktuellen Bedienzustand in `/status` bereit. Die Laptop-Demo liest ihn
mit `--esp-touch`. Beim Einschalten die Pads kurz unberührt lassen, damit
der Ruhewert erfasst wird. Längeres Halten löst die Aktion nur einmal aus.
Pause betrifft die Erkennung. Die Kamera liefert den Stream weiter.

Für die Bedienung per Laptop-Tastatur `--esp-touch` weglassen. Die Firmware
wurde mit ESP-IDF 6.1 gebaut. Die Auslösung und Empfindlichkeit der Pads sind
noch an der Rev-A2-Platine zu prüfen.

## Akkuüberwachung

Die Spannung wird vor dem WLAN-Start und danach jede Sekunde über die Library
gemessen. Die Grenzwerte stammen aus `brille_pins.h`:

| Messung | Reaktion |
| --- | --- |
| Unter 3,5 V | Rote LED und Ladehinweis auf der Webseite |
| Unter 3,3 V | Kamera aus, Funk aus durch Deep Sleep |
| Nach Abschaltung noch unter 3,6 V | Weiter schlafen; Prüfung alle 60 Sekunden |
| Messfehler oder unter 2,5 V | Ebenfalls schlafen |

Die Platine hat kein separates Signal, mit dem sich „nur USB, kein Akku“
sicher erkennen lässt. Daher wird eine sehr niedrige Messung nicht als
Freigabe für einen unbegrenzten USB-Betrieb behandelt. USB-Betrieb ohne Akku
kann dadurch im Schutzmodus landen. Die Prozentanzeige ist eine Schätzung
aus der Spannung, keine Messung der verbleibenden Kapazität.

Deep Sleep trennt den Akku nicht elektrisch ab. Die Softwareabschaltung
ersetzt keine Schutzschaltung; Ruhestrom und Messgenauigkeit müssen am Board
geprüft werden. Die Wiederanlauf-Hysterese bleibt bei Timer-Wakeup erhalten.
Ein vollständiger Stromverlust setzt diesen Zustand zurück.

## Zugangsdaten

- Kein festes WLAN-Passwort im Quellcode oder Build.
- Setup-Passwort nur im physisch angeschlossenen USB-Monitor; nicht in einer
  Webantwort. Das Passwort des Zielnetzes wird nicht protokolliert.
- Setup-Endpunkte nur auf der AP-Adresse, mit Prüfung von Host und Formular-Token.
- Keine Zugangsdaten in URLs, Statusantworten oder NVS; Core-Dumps deaktiviert.
- Konfigurationsformulare werden nicht gecacht. Das Portal verwendet HTTP
  innerhalb des passwortgeschützten Setup-WLANs, kein HTTPS.

Kamerastream und Status sind im verbundenen Netz ohne zusätzliche Anmeldung
erreichbar. Dafür ist ein vertrauenswürdiges WLAN bzw. ein eigener Hotspot
vorgesehen. Der RAM-Schutz verhindert keine Auslesung durch physischen
Debug-Zugriff. Flash-Verschlüsselung und Secure Boot wurden nicht aktiviert.
Alte Zugangsdaten einer zuvor installierten Firmware werden nicht automatisch
aus vorhandenen Flash-Partitionen gelöscht.

## Prüfstand

Am 09.11.2026 erfolgreich gebaut mit ESP-IDF 6.1. Die Tests für Akkuschwellen,
Formularverarbeitung und DNS-Antworten liefen auf dem tatsächlichen C-Code
unter GCC mit AddressSanitizer und UndefinedBehaviorSanitizer. Die Webseite
wurde mit Node auf Syntax, Batterieanzeige und Stream-Start/Stopp geprüft.
Der Hardwaretest dieser Integration steht noch aus:
[Testablauf](TESTABLAUF.md).

Lokale Tests mit GCC und Node, aus `firmware`:

```sh
mkdir -p build
gcc -std=c11 -Wall -Wextra -Werror -fsanitize=address,undefined -g -I main -I ../IIP_Brille/src tests/test_logic.c main/portal_protocol.c -o build/test_logic
./build/test_logic
node tests/check_web.mjs
```
