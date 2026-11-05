#!/bin/sh
# Richtet die Python-Umgebungen fuer Ampel- und Texterkennung ein und laedt die
# OCR-Modelle. Einmalig mit Internet ausfuehren, danach laeuft alles offline.
# Eine schon eingerichtete Umgebung wird nicht veraendert.
# Anderes Python waehlen: PYTHON=python3.12 ./setup.sh
set -e
cd "$(dirname "$0")/traffic_light_demo"
PYTHON="${PYTHON:-python3}"
YOLO_DOWNLOAD="import os; os.environ['YOLO_CONFIG_DIR'] = os.path.abspath('.ultralytics'); \
os.makedirs('models', exist_ok=True); os.chdir('models'); \
from ultralytics import YOLO; YOLO('yolo26n.pt')"

# YOLO, Kamerafenster und EasyOCR. EasyOCR kommt mit --no-deps, sonst zieht es
# opencv-python-headless nach und das Kamerafenster geht nicht mehr.
if .venv/bin/python -m pip show -q ultralytics easyocr opencv-python >/dev/null 2>&1; then
    echo "Hauptumgebung .venv ist schon eingerichtet."
else
    echo "Richte Hauptumgebung .venv ein ..."
    [ -x .venv/bin/python ] || "$PYTHON" -m venv .venv
    .venv/bin/python -m pip install -r requirements.txt
    .venv/bin/python -m pip install --no-deps easyocr==1.7.2
fi

# PaddleOCR braucht ein eigenes OpenCV und numpy und laeuft deshalb getrennt.
if .venv-paddle/bin/python -m pip show -q paddlepaddle paddleocr setuptools >/dev/null 2>&1; then
    echo "PaddleOCR-Umgebung .venv-paddle ist schon eingerichtet."
else
    echo "Richte PaddleOCR-Umgebung .venv-paddle ein ..."
    [ -x .venv-paddle/bin/python ] || "$PYTHON" -m venv .venv-paddle
    .venv-paddle/bin/python -m pip install setuptools
    .venv-paddle/bin/python -m pip install paddlepaddle==3.2.1 \
        -i https://www.paddlepaddle.org.cn/packages/stable/cpu/
    .venv-paddle/bin/python -m pip install "paddleocr>=3.4.0"
fi

# Das YOLO-Modell liegt nicht in Git, Ultralytics laedt es von GitHub.
if [ ! -f models/yolo26n.pt ]; then
    echo "Lade YOLO-Modell ..."
    .venv/bin/python -c "$YOLO_DOWNLOAD"
fi

echo "Pruefe OCR-Modelle (Download nur beim ersten Mal) ..."
.venv/bin/python text_reader.py --engine easyocr --download-models
.venv/bin/python text_reader.py --download-models

echo
echo "Fertig. Starten mit ./start.sh"
