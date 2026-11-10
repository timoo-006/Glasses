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

Die Platine verwendet einen ESP32-S3FN8 mit 8 MB Flash, Quad-PSRAM und einer
OV5640-Kamera. Der Akku besteht aus zwei parallel geschalteten 130-mAh-Zellen.
Weitere Hardwaredetails stehen in der Board-Library.

## Stand

- Die Ampelerkennung wurde mit der Notebookkamera und einem ESP-WLAN-Stream getestet.
- Das Training eines eigenen Zustandsmodells ist vorbereitet. Eine gemessene
  Verbesserung durch dieses Training liegt noch nicht vor.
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

Modelle, Trainingsdaten, Python-Umgebungen und Build-Dateien bleiben lokal.
Die Erkennung ist ein Prototyp und noch keine verlässliche Querungshilfe.
