# Fussgaengermodell

`pedestrian_best.pt` ist das am 17.11.2026 trainierte YOLO26n-Modell
fuer die Klassen `pedestrian_red` (0) und `pedestrian_green` (1).
Es wird mit `--model-mode state --state-confidence 0.60` verwendet.
Startbefehle stehen in der [Demo-Anleitung](../README.md).

- Dateigroesse: 5.475.589 Bytes
- SHA-256: `64acc7eab5c1bc5db2299c0fc21c86a5df38ef4fe0db7207fddda4bd66526c71`
- Ausgangsmodell: Ultralytics YOLO26n, vortrainiert auf COCO
- Trainingsdaten: [Ampel-Pilot](https://github.com/patVlnta/Ampel-Pilot-Dataset)
- Training: 60 Epochen, Bildgroesse 960, Batch 16
- Demo: Bildgroesse 640, CPU als Standard

Erste Tests mit Laptopkamera und ESP-Stream waren erfolgreich. Fahrzeugampeln
und gelbe Fussgaengersignale sind nicht enthalten. Feldtests und die Auswahl
der fuer die eigene Querung relevanten Ampel stehen noch aus.

Das Repository vergibt keine neue Lizenz fuer verwendete Datensaetze oder
Ultralytics-Komponenten. Deren jeweilige Lizenzbedingungen gelten weiterhin.
