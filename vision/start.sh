#!/bin/sh
# Startet Ampel- und Texterkennung mit der ESP-Kamera. Der ESP wird automatisch
# gesucht. Weitere Optionen werden durchgereicht, zum Beispiel:
#   ./start.sh --esp 192.168.1.156
#   ./start.sh --ocr-engine easyocr
cd "$(dirname "$0")/traffic_light_demo" || exit 1
if [ ! -x .venv/bin/python ]; then
    echo "Python-Umgebung fehlt. Zuerst ./setup.sh ausfuehren."
    exit 1
fi
exec .venv/bin/python traffic_light_detector.py --esp "$@"
