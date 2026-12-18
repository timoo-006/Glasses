# Ampel- und Texterkennung

Die Brille mit dem ESP32-S3 und der OV5640 liefert den Kamerastream.
Die Auswertung läuft auf dem Laptop. Zum Testen ohne Brille lässt sich
dieselbe Webapp mit der Laptopkamera starten.

## Start unter Windows

PowerShell im Ordner `vision` öffnen. Für die erste Einrichtung mit
Internetverbindung einmal `.\setup.bat` ausführen. Danach einen Start wählen:

| Kamera | PowerShell |
| --- | --- |
| Laptop | `.\start_web.bat --webcam` |
| Brille mit automatischer Suche | `.\start_web.bat` |
| Brille mit bekannter IP | `.\start_web.bat --esp <IP>` |

Unter Linux und macOS entsprechend `./setup.sh` und `./start_web.sh` verwenden.
Für die Brille müssen Laptop und ESP im selben WLAN sein. Die
[WLAN-Einrichtung](../firmware/README.md#wlan-einrichten) erfolgt über das
Setup-Portal. Beim iPhone-Hotspot hilft «Kompatibilität maximieren».

Den QR-Code im Terminal scannen und auf dem Smartphone «Start» antippen.
Das Kamerabild und die Messwerte sind am Laptop unter
[localhost:8000/entwickler](http://localhost:8000/entwickler) sichtbar.

## Bedienung

| Touchpad | Funktion |
| --- | --- |
| TP1 | Auswertung pausieren oder fortsetzen. Der Stream läuft weiter. |
| TP2 | Walk für Fussgängerampeln |
| TP3 | Drive für Fahrzeugampeln |

Die letzte Eingabe an der Brille oder in der Webapp gilt. Bei einem
Moduswechsel beginnt die Bestätigung der Farbe von vorn.

Mit «Text lesen» fordert die Webapp ein Einzelbild an. Der Laptop wertet
den mittleren Leserahmen aus. Eine neue Ampelansage unterbricht das Vorlesen.
Die Texterkennung mit der Brillenkamera ist noch experimentell.

## Was die Tests zeigen

Im Vergleich auf 531 eindeutigen Einzelbildern aus Ampel-Pilot stieg der
Anteil richtiger Farbausgaben von 22,8 % mit YOLO und HSV auf 95,7 % mit
dem nachtrainierten Fussgängermodell. Beide Verfahren liefen ohne zeitliche
Bestätigung. Auch die Konfidenzschwelle wurde verändert.

Bei Fahrzeugampeln zählt jedes markierte Signal einzeln. Auf den ATLAS-Bildern
erkannte das Modell bei 640 Pixeln 1’301 von 4’279 Signalen richtig (30,4 %),
bei 1’280 Pixeln 2’243 (52,4 %). Besonders kleine Ampeln blieben oft unerkannt.
Im Livebetrieb sind für beide Detektoren 640 Pixel voreingestellt.

Die Zuordnung zur eigenen Querung wurde noch nicht unabhängig im Feld geprüft.
Gelbe Fussgängerampeln können als Rot erscheinen.

## Code und Versuchsaufbau

- [Demo](traffic_light_demo/README.md) mit Kameraoptionen, Walk und Drive, Texterkennung und Webapp
- [Modelle und Quellen](traffic_light_demo/models/README.md)
- [Trainingsskripte](traffic_light_training/README.md) für Ampel-Pilot und Bosch
- [Firmware der eigenen Platine](../firmware/README.md)
- [Früherer USB-Kameratest mit dem XIAO](sample_project/README.md). Die Testfirmware gehört ausschliesslich auf das XIAO-Modul.

## Ausgangsmodell für eigene Trainingsläufe

Für das Nachtraining und den ursprünglichen HSV-Vergleich wird zusätzlich
`yolo26n.pt` benötigt. Nach dem Setup lässt es sich aus `vision` einmalig
herunterladen:

```powershell
$Python = (Resolve-Path .\traffic_light_demo\.venv\Scripts\python.exe).Path
Push-Location .\traffic_light_demo\models
try { & $Python -c "from ultralytics import YOLO; YOLO('yolo26n.pt')" }
finally { Pop-Location }
```
