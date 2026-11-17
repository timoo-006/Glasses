# Training der Ampelerkennung

Die Skripte bereiten zwei Datensätze für YOLO vor. Ziel ist, Position und
Signalzustand direkt mit dem Modell zu erkennen. Die bisherige Demo verwendet
standardmässig noch COCO-YOLO und HSV-Farbfilter.

| Datensatz | Klassen | Verwendung |
| --- | --- | --- |
| Bosch Small Traffic Lights | `red`, `yellow`, `green`, `off` | Fahrzeugampeln |
| Ampel-Pilot | `pedestrian_red`, `pedestrian_green` | Fussgängerampeln |

Die Klassen werden nicht automatisch zusammengelegt. Eigene Aufnahmen sind
für die spätere Anpassung an Kamera, Perspektive und Lichtverhältnisse nötig.
Am 17.11.2026 wurde ein erstes Fussgängermodell mit 60 Epochen, Bildgrösse
960 und Batch 16 auf einer RTX 2070 Super trainiert. Im mitgelieferten
Vergleich auf 531 Testbildern mit auswertbarem Ampelzustand im Suchbereich
stieg die richtige Zustandsausgabe von 121/531 (22,8 %) mit COCO/HSV auf
508/531 (95,7 %) mit dem neuen Modell bei Konfidenz 0,60 und Bildgrösse 640.
Dieser Vergleich erfolgte ohne zeitliche Bestätigung. Er belegt noch keine
Zuverlässigkeit mit der Brillenkamera. Nur wenige echte Negativbilder und
mögliche Ähnlichkeiten zwischen Szenen begrenzen die Aussagekraft.

## Umgebung

Python 3.11 und für das GPU-Training eine CUDA-fähige PyTorch-Installation.
Die bisherigen Startwerte sind für eine RTX 2070 Super mit 8 GB VRAM vorgesehen.
Installation von PyTorch nach der [offiziellen Anleitung](https://pytorch.org/get-started/locally/).

Aus diesem Ordner:

```powershell
py -3.11 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements-training.txt
& .\.venv\Scripts\python.exe check_gpu.py
```

Vor dem Training muss `check_gpu.py` eine nutzbare CUDA-GPU melden.
`train.py` erwartet das Ausgangsmodell unter
`../traffic_light_demo/models/yolo26n.pt`; alternativ `--model` angeben.
Einrichtung des Modells: [vision/README.md](../README.md).

## Bosch

```powershell
.\download_bosch.ps1
& .\.venv\Scripts\python.exe prepare_bosch.py
& .\.venv\Scripts\python.exe train.py --dataset bosch
```

Verwendet wird der zusätzliche Datensatzteil mit rund 277 MB Download.
Die Umwandlung erhält Bilder ohne Ampeln als Negativbeispiele und trennt
Trainings- und Validierungsdaten nach den verfügbaren Sequenzangaben.
Die Forschungs-/Nutzungsbedingungen des Datensatzes sind zu beachten.

## Ampel-Pilot

Quelle: [Ampel-Pilot-Dataset](https://github.com/patVlnta/Ampel-Pilot-Dataset).
Die SQL-Beschriftungen enthalten 3'696 Bilder und 4'311 Markierungen. Der
Parser liest sie ohne Datenbankinstallation und führt kein SQL aus.

**Downloadproblem:** Bei der Prüfung am 06.11.2026 lieferten die vier
offiziellen Bildarchive HTTP 404. Das Training benötigt eine erreichbare
Quelle oder bereits vorhandene vollständige Bildarchive. Für den abgeschlossenen
Lauf wurden laut Trainingsbericht archivierte Kopien über die Wayback Machine
verwendet. Der Originaldownload wird dadurch nicht wieder funktionsfähig.

```powershell
& .\.venv\Scripts\python.exe download_ampel_pilot.py
& .\.venv\Scripts\python.exe download_ampel_pilot.py --check
# Erst bei erreichbaren Archivlinks, ca. 3.7 GB:
& .\.venv\Scripts\python.exe download_ampel_pilot.py --images
```

Es handelt sich um ein mehrteiliges ZIP (`.zip`, `.z01`, `.z02`, `.z03`). Alle
Teile zusammen mit 7-Zip nach `downloads/ampel_pilot/images` entpacken.
Vorhandene Bilder können über `--images-root` angegeben werden.

```powershell
& .\.venv\Scripts\python.exe prepare_ampel_pilot.py
& .\.venv\Scripts\python.exe train.py --dataset ampel-pilot --epochs 1 --imgsz 640 --batch 2 --workers 0 --name pedestrian_smoke
& .\.venv\Scripts\python.exe train.py --dataset ampel-pilot --name pedestrian_v1
```

Vor dem Training die Kontrollbilder unter `datasets/ampel_pilot_yolo/previews`
ansehen. Die hier enthaltene Konvertierung wurde mit künstlichen Bildern getestet.
Fehlende Originalbilder, abweichende Bildgrössen und EXIF-Drehungen führen
zum Abbruch, damit kein unbemerkt unvollständiger Datensatz entsteht.
Der abgeschlossene Lauf verwendete eine auf dem Trainings-PC erweiterte
Konvertierung für geprüfte EXIF-Drehungen und Szenengruppen. Diese Erweiterung
liegt im zurückgebrachten Ergebnispaket; sie ist in diesem Skript noch nicht
übernommen. Für die Reproduktion dieses Laufs die zugehörige Aufteilung
`ampel_pilot_yolo_v2` verwenden, nicht die alte zufällige Aufteilung.

Die Aufteilung erfolgt mit festem Seed in ungefähr 70 % Training, 15 %
Validierung und 15 % Test. Pixelgleiche Bilder bleiben zusammen. Ähnliche
Aufnahmen derselben Szene können ohne weitere Angaben trotzdem in mehreren
Teilen landen. Für eine Gruppierung `--groups gruppen.csv` verwenden:
Spalten `image_id,group`, genau eine Zuordnung pro Bild.

## Auswertung und Verwendung

Standardwerte: 40 Epochen, Bildgrösse 960, Batch 4. Bei zu wenig GPU-Speicher
zunächst `--batch 2` verwenden. Die Farbton-Verschiebung ist deaktiviert, damit
die Datenaugmentation die Bedeutung der Rot-/Grün-Klassen nicht verändert.
Gewichte und Kennzahlen liegen unter `runs/<Laufname>/`. Neue Läufe legen unter
`dataset_provenance/` die verwendete Konfiguration, ein vorhandenes
`split_manifest.json` und SHA-256-Prüfsummen ab. Ein fehlendes Manifest wird
ausdrücklich vermerkt. Die Kopien ersetzen nicht die Sicherung der Bilddaten.

Modell und Schwellenwerte anhand der Validierung auswählen. Den separaten
Ampel-Pilot-Testteil erst für die abschliessende Auswertung verwenden:

```powershell
& .\.venv\Scripts\python.exe evaluate.py --model .\runs\pedestrian_v1\weights\best.pt --data .\datasets\ampel_pilot_yolo_v2\dataset.yaml
```

`--data` ist verpflichtend: Die Testbilder dürfen nicht im Training des
gewählten Modells enthalten gewesen sein. Für einen anderen Lauf den zu ihm
gehörenden Datensatzpfad einsetzen.

Für die Demo `best.pt` kopieren und mit `--model <Pfad> --model-mode state`
starten. Die Farbe kommt dann direkt aus der Modellklasse. `--state-confidence`
hat zunächst den Wert 0.60; dieser muss anhand der Validierung geprüft werden.
Zeitliche Bestätigung und Rückkehr zu `UNBEKANNT` bleiben aktiv.

Das Zweiklassenmodell erkennt kein Gelb. Fehlende Erkennung ergibt `UNBEKANNT`,
dies ist keine eigene gelernte Klasse. Eigene ESP-Testaufnahmen separat halten
und auch Bilder ohne Ampel, Bewegung, Gegenlicht und verschiedene Abstände
prüfen. Aus Tests mit Handydisplays allein lässt sich keine robuste Erkennung
im Strassenraum ableiten.

Datensätze und Trainingsläufe sind von Git ausgeschlossen. Das getestete
`traffic_light_demo/models/pedestrian_best.pt` ist als gezielte Ausnahme
enthalten; andere Gewichte bleiben lokal.
Offline-Tests: `python -m unittest discover -s tests -v`.
