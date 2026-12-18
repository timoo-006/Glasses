# Modelle für Walk und Drive

Die [Webapp](../../README.md) lädt diese vier Dateien beim Start.
Beide Detektoren arbeiten standardmässig mit 640 Pixeln.

| Modell | Aufgabe | Trainingsdaten |
| --- | --- | --- |
| `pedestrian_best.pt` | Fussgängerampeln erkennen und Rot oder Grün bestimmen | Ampel-Pilot |
| `vehicle_atlas_v1_best.pt` | Fahrzeugampeln erkennen und Rot, Gelb, Grün oder Aus bestimmen | ATLAS |
| `art_pruefer_v2_best.pt` | Leuchtende Fläche in Graustufen einordnen | Ausschnitte aus beiden Datensätzen |
| `art_pruefer_v1_best.pt` | Gehäuse in Farbe einordnen | Ausschnitte aus beiden Datensätzen |

Der Detektor liefert Position und Signalzustand. V2 prüft anschliessend die
Ampelart. V1 kommt nur zum Einsatz, wenn kein geeigneter Ausschnitt der
leuchtenden Fläche vorliegt. Ist die Konfidenz von V2 zu tief, bleibt die
Art unklar. Die [Demo-Anleitung](../README.md#walk-drive-und-pause-testen)
beschreibt, wie die Software diese Fälle behandelt.

## Training

Das Fussgängermodell wurde am 17.11.2026 auf einer RTX 2070 Super mit
960 Pixeln, Batchgrösse 16 und 60 Epochen trainiert. Die Klassen sind
`pedestrian_red` (0) und `pedestrian_green` (1).

SHA-256 von `pedestrian_best.pt`:
`64acc7eab5c1bc5db2299c0fc21c86a5df38ef4fe0db7207fddda4bd66526c71`

Das Fahrzeugmodell wurde mit 1’280 Pixeln über 20 Epochen trainiert.
Die 25 ATLAS-Klassen wurden zu vier Zuständen zusammengefasst.
Rot-Gelb zählt als Rot.

## Quellen und Lizenzen

- Ausgangsmodell: Ultralytics YOLO26n, vortrainiert auf [COCO (Lin et al., 2014)](https://doi.org/10.1007/978-3-319-10602-1_48).
- [The ATLAS of Traffic Lights v1.0](https://zenodo.org/records/14846709),
  Rupert Polley, Nikolai Polley, Dominik Heid, Marc Heinrich, Sven Ochs und
  J. Marius Zöllner, [FZI](https://www.fzi.de/) und KIT. Datensatz unter
  [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/).
- [Ampel-Pilot](https://github.com/patVlnta/Ampel-Pilot-Dataset), Hochschule
  Augsburg und Universität Tübingen.
- Die Modell-Checkpoints nennen AGPL-3.0. Quellcode und Lizenzhinweise stehen bei
  [Ultralytics](https://github.com/ultralytics/ultralytics/blob/main/LICENSE).
