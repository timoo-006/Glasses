#!/bin/sh
# Richtet die Python-Umgebungen fuer Ampel- und Texterkennung ein und laedt die
# OCR-Modelle. Einmalig mit Internet ausfuehren, danach laeuft alles offline.
# Das Fussgaengermodell liegt schon im Repository.
# Eine schon eingerichtete Umgebung wird nicht veraendert; nur fehlende Pakete
# fuer die Webapp werden ergaenzt.
# Anderes Python waehlen: PYTHON=python3.12 ./setup.sh
set -e
cd "$(dirname "$0")/traffic_light_demo"
PYTHON="${PYTHON:-python3}"

# YOLO, Kamerafenster und EasyOCR. EasyOCR kommt mit --no-deps, sonst zieht es
# opencv-python-headless nach und das Kamerafenster geht nicht mehr.
if .venv/bin/python -m pip show -q ultralytics easyocr opencv-python >/dev/null 2>&1; then
    echo "Hauptumgebung .venv ist schon eingerichtet."
else
    echo "Richte Hauptumgebung .venv ein ..."
    [ -x .venv/bin/python ] || "$PYTHON" -m venv .venv
    .venv/bin/python -m pip install -r requirements.txt -r requirements-ocr.txt
    .venv/bin/python -m pip install --no-deps easyocr==1.7.2
fi

# Webapp (Webserver und QR-Code); fehlt sie, wird sie auch in einer schon
# eingerichteten Umgebung nachinstalliert.
if .venv/bin/python -m pip show -q fastapi uvicorn websockets segno >/dev/null 2>&1; then
    echo "Pakete fuer die Webapp sind schon installiert."
else
    echo "Installiere Pakete fuer die Webapp ..."
    .venv/bin/python -m pip install -r requirements-web.txt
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

echo "Pruefe OCR-Modelle (Download nur beim ersten Mal) ..."
.venv/bin/python text_reader.py --engine easyocr --download-models
.venv/bin/python text_reader.py --download-models

echo
echo "Fertig. Starten mit ./start_web.sh (Webapp) oder ./start.sh (Kamerafenster)"
