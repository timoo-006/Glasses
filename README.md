# Smart Glasses

Wir entwickeln im IIP eine Brille mit Kamera und ESP32-S3. Die Bilder werden
über WLAN übertragen und auf einem Notebook ausgewertet. Im Mittelpunkt
stehen die Ampelerkennung und die Erkennung von Schrift. Die Auswertung auf
einem Smartphone ist ein weiterer Entwicklungsschritt.

## Aufbau

| Ordner | Inhalt |
| --- | --- |
| [IIP_Brille](IIP_Brille/README.md) | Pinbelegung und Board-Funktionen der eigenen Platine, Rev A2 |
| [firmware](firmware/README.md) | Kamerastream, WLAN-Einrichtung und Akkuüberwachung |
| [vision](vision/README.md) | Ampelerkennung, Trainingsskripte und frühere XIAO-Kameratests |
| [cad](cad/README.md) | Fusion-Modell des Gehäuses, STL-Dateien für den Druck und Linsenschablone |

Die Platine verwendet einen ESP32-S3FN8 mit 8 MB Flash, Quad-PSRAM und einer
OV5640-Kamera. Der Akku besteht aus zwei parallel geschalteten 130-mAh-Zellen.
Weitere Hardwaredetails stehen in der Board-Library.

## Stand

- Die Ampelerkennung wurde mit der Notebookkamera und einem ESP-WLAN-Stream getestet.
- Ein eigenes Modell fuer rote und gruene Fussgaengerampeln wurde trainiert.
  Der Vergleich auf Ampel-Pilot zeigt eine Verbesserung. Erste Tests mit
  Laptopkamera und ESP-Stream mit Moritz' bisheriger Kamerafirmware waren
  erfolgreich. Feldtests und Ausfalltests an der Hardware stehen noch aus.
- Die Firmware ist an die Board-Library angepasst und lässt sich mit ESP-IDF 6.1
  bauen. Der Test dieser Integration an der Platine steht noch aus.
- Die OCR-Erweiterung liegt auf dem Branch `moritz` und ist hier noch nicht integriert.

## Team

| Name | Schwerpunkt |
| --- | --- |
| Mauro Blatter | Hardware und Unterstützung bei der Firmware |
| Timo Oswald | Firmware und 3D-Design |
| Valentin Müller | Kameralogik und Ampelerkennung |
| Moritz Rast | Software und Unterstützung beim 3D-Design |

Die [vier Modelle](vision/traffic_light_demo/models/README.md) für Walk und
Drive liegen im Repository. Für den Teamtest siehe [Ampel-Demo](vision/traffic_light_demo/README.md#walk-drive-und-pause-testen).
Andere Gewichte, Trainingsdaten, Python-Umgebungen und Build-Dateien bleiben lokal.
Die Erkennung ist ein Prototyp und noch keine verlässliche Querungshilfe.
