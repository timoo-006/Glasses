# Ampelerkennung auf dem Heim-PC trainieren

Dieses Verzeichnis ist fuer das Training auf dem PC mit der RTX 2070 Super
vorbereitet. Es wird absichtlich **keine** virtuelle Umgebung mitkopiert: Eine
auf dem Laptop eingerichtete PyTorch-Version kann CPU-only oder inkompatibel mit
dem NVIDIA-Treiber des Heim-PCs sein.

Das erste Modell lernt vier Klassen direkt als Objektdetektor:

- `red`
- `yellow`
- `green`
- `off`

Damit ersetzt es spaeter die Kombination aus allgemeiner YOLO-Ampelerkennung
und Farbfilter. Der Bosch-Datensatz enthaelt vor allem Fahrzeugampeln. Schweizer
Fussgaengerampeln nehmen wir danach mit eigenen oder passend lizenzierten
Bildern als zweite Trainingsstufe hinzu.

## 1. Projekt kopieren

Klone das Team-Repository auf den Heim-PC. Setze `$Projekt` unten auf dessen
Unterordner `vision`, zum Beispiel `C:\Glasses\vision`.
Stelle ausserdem `traffic_light_demo/models/yolo26n.pt` bereit, wie in der
README im Repository-Stamm beschrieben. Die Gewichte sind nicht in Git enthalten.

## 2. Frische Python-Umgebung erstellen

Diese Befehle funktionieren unabhaengig vom aktuellen PowerShell-Ordner. Passe
nur `$Projekt` an den Ordner `vision` an:

```powershell
$Projekt = "C:\Glasses\vision"
py -3.11 -m venv "$Projekt\traffic_light_training\.venv"
& "$Projekt\traffic_light_training\.venv\Scripts\python.exe" -m pip install --upgrade pip
& "$Projekt\traffic_light_training\.venv\Scripts\python.exe" -m pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu118
& "$Projekt\traffic_light_training\.venv\Scripts\python.exe" -m pip install -r "$Projekt\traffic_light_training\requirements-training.txt"
```

Die CUDA-11.8-Variante ist eine konservative Wahl fuer die RTX 2070 Super. Falls
sie mit dem installierten NVIDIA-Treiber nicht funktioniert, waehle im
[offiziellen PyTorch-Installationsassistenten](https://pytorch.org/get-started/locally/)
`Windows`, `Pip`, `Python` und eine dort angebotene CUDA-Version. Fuehre den
angezeigten Befehl mit der Python-Datei aus unserer `.venv` aus.

GPU pruefen:

```powershell
& "$Projekt\traffic_light_training\.venv\Scripts\python.exe" "$Projekt\traffic_light_training\check_gpu.py"
```

Erwartet werden `NVIDIA GeForce RTX 2070 SUPER`, etwa 8 GB VRAM und die Meldung
`GPU-Test erfolgreich`.

## 3. Grunddatensatz laden und konvertieren

Das Skript laedt den kleinen zusaetzlichen Teil des Bosch Small Traffic Lights
Dataset (Download ca. 277 MB). Seine Lizenz erlaubt den nichtkommerziellen
Forschungs-/Uni-Einsatz; beachte die mit dem Datensatz verlinkten Bedingungen.

```powershell
& "$Projekt\traffic_light_training\download_bosch.ps1"
& "$Projekt\traffic_light_training\.venv\Scripts\python.exe" "$Projekt\traffic_light_training\prepare_bosch.py"
```

Beim Konvertieren bleiben Bilder ohne Ampel bewusst erhalten. Sie sind wichtige
Negativbeispiele, damit das Modell nicht ueberall eine Ampel erfindet. Die
Aufteilung geschieht nach Aufnahmesequenz, soweit das der Datensatz zulaesst;
dadurch landen fast identische Nachbarbilder nicht einfach in Training und
Validierung zugleich.

## 4. Grundtraining starten

```powershell
& "$Projekt\traffic_light_training\.venv\Scripts\python.exe" "$Projekt\traffic_light_training\train.py"
```

Die konservativen Startwerte fuer 8 GB VRAM sind 960 Pixel, Batchgroesse 4 und
40 Epochen. Bei einem CUDA-Speicherfehler verwende `--batch 2`. Wenn viel VRAM
frei bleibt, kann spaeter `--batch 6` oder `--batch 8` getestet werden:

```powershell
& "$Projekt\traffic_light_training\.venv\Scripts\python.exe" "$Projekt\traffic_light_training\train.py" --batch 2
```

Das beste Gewicht liegt danach normalerweise hier:

```text
traffic_light_training\runs\bosch_yolo26n_traffic_state\weights\best.pt
```

Wichtig: Das aktuelle Demo erwartet das COCO-Modell mit Ampelklasse 9.
Ein trainiertes Vierklassen-Modell ist kein direkter Ersatz per `--model`;
Klassenmapping und Zustandsauswertung muessen dafuer noch angepasst werden.
Trainingsdaten und Ergebnisse bleiben lokal und werden von Git ignoriert.

Nach dem ersten Lauf pruefen wir gemeinsam die Kennzahlen und echte
Kamerabilder. Erst dann mischen wir gezielt eigene Aufnahmen bei. Eigene Bilder
werden nicht durch blindes Vervielfachen "staerker" gewichtet; besser ist eine
kontrollierte Mischung und ein separater Testdatensatz, der nie trainiert wird.
