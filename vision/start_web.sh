#!/bin/sh
# Startet die Webapp: Der Laptop erkennt Ampel und Text, das Handy zeigt das
# Ergebnis an und spricht es. Der ESP wird automatisch gesucht. Adresse und
# QR-Code fuer das Handy erscheinen nach dem Start.
# Weitere Optionen werden durchgereicht, zum Beispiel:
#   ./start_web.sh --esp 192.168.1.156
#   ./start_web.sh --webcam        (Laptopkamera statt ESP, z. B. ohne Brille)
#   ./start_web.sh --webcam --camera 1   (andere Kamera am Laptop)
#   ./start_web.sh --web-port 8080
#   ./start_web.sh --window        (zusaetzlich das Kamerafenster)
# Liegen die Modelle fuer Walk/Drive in traffic_light_demo/models, werden sie
# mitgeladen. Dann gehen auch Drive und (mit ESP) die Touchpads der Brille.
cd "$(dirname "$0")/traffic_light_demo" || exit 1
if [ ! -x .venv/bin/python ]; then
    echo "Python-Umgebung fehlt. Zuerst ./setup.sh ausfuehren."
    exit 1
fi
if ! .venv/bin/python -c "import fastapi, uvicorn, segno" 2>/dev/null; then
    echo "Pakete fuer die Webapp fehlen. Zuerst ./setup.sh ausfuehren."
    exit 1
fi

# --webcam herausfiltern, alle anderen Optionen unveraendert weitergeben.
WEBCAM=
for arg do
    shift
    if [ "$arg" = "--webcam" ]; then
        WEBCAM=1
    else
        set -- "$@" "$arg"
    fi
done

if [ -f models/vehicle_atlas_v1_best.pt ] && [ -f models/art_pruefer_v1_best.pt ]; then
    if [ -f models/art_pruefer_v2_best.pt ]; then
        set -- --art-model-v2 models/art_pruefer_v2_best.pt "$@"
    fi
    if [ -n "$WEBCAM" ]; then
        echo "Walk/Drive-Modelle gefunden: Walk und Drive aktiv (Laptopkamera, ohne Touchpads)."
    else
        set -- --esp-touch "$@"
        echo "Walk/Drive-Modelle gefunden: Walk, Drive und Touchpads aktiv."
    fi
    set -- --vehicle-model models/vehicle_atlas_v1_best.pt \
        --art-model models/art_pruefer_v1_best.pt "$@"
else
    echo "Nur Fussgaengermodell: Walk und Pause."
    echo "Fuer Drive die Walk/Drive-Modelle nach traffic_light_demo/models kopieren."
fi
if [ -n "$WEBCAM" ]; then
    echo "Laptopkamera statt ESP."
else
    # Rev-A2-Brille: Bild aufrecht drehen
    set -- --esp --rotate 90 --flip-stream "$@"
fi
exec .venv/bin/python web_server.py \
    --model models/pedestrian_best.pt --model-mode state --state-confidence 0.60 \
    --ocr "$@"
