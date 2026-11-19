# Modelle fuer die Demo

| Datei | Verwendung |
| --- | --- |
| `pedestrian_best.pt` | Rot und Gruen bei Fussgaengerampeln |
| `vehicle_atlas_v1_best.pt` | Rot, Gelb, Gruen und Aus bei Fahrzeugampeln |
| `art_pruefer_v1_best.pt` | Ampelart anhand des Gehaeuses |
| `art_pruefer_v2_best.pt` | Ampelart anhand der leuchtenden Flaeche |

Die [Demo-Anleitung](../README.md#walk-drive-und-pause-testen) enthaelt den
Startbefehl fuer Walk und Drive. Beide Detektoren laufen standardmaessig bei
640 Pixeln.

## Training

`pedestrian_best.pt` ist das am 17.11.2026 trainierte YOLO26n-Modell
fuer die Klassen `pedestrian_red` (0) und `pedestrian_green` (1).
- SHA-256: `64acc7eab5c1bc5db2299c0fc21c86a5df38ef4fe0db7207fddda4bd66526c71`
- Ausgangsmodell: Ultralytics YOLO26n, vortrainiert auf COCO
- Trainingsdaten: [Ampel-Pilot](https://github.com/patVlnta/Ampel-Pilot-Dataset)
- Training: 60 Epochen, Bildgroesse 960, Batch 16

Das Fahrzeugmodell wurde ueber 20 Epochen bei 1280 Pixeln mit ATLAS trainiert.
Rot-Gelb ist als Rot beschriftet. Beide Art-Pruefer wurden auf Ausschnitten aus
Ampel-Pilot und ATLAS trainiert. V2 verwendet Graustufenbilder einzelner
Lampen. Falls kein Lampenausschnitt gefunden wird, verwendet die Demo V1.

Feldtests und die Zuordnung zur eigenen Spur oder Querung stehen noch aus.

## Quellen und Lizenzen

- [The ATLAS of Traffic Lights v1.0](https://zenodo.org/records/14846709),
  Rupert Polley, Nikolai Polley, Dominik Heid, Marc Heinrich, Sven Ochs und
  J. Marius Zoellner, [FZI](https://www.fzi.de/) und KIT. Datensatz unter
  [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/).
- [Ampel-Pilot](https://github.com/patVlnta/Ampel-Pilot-Dataset), Hochschule
  Augsburg und Universitaet Tuebingen.
- Die Modell-Checkpoints nennen AGPL-3.0. Source und Lizenzhinweise stehen bei
  [Ultralytics](https://github.com/ultralytics/ultralytics/blob/main/LICENSE).
