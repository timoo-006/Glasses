"""Hilfsprozess fuer PaddleOCR, laeuft in der eigenen Umgebung .venv-paddle.

PaddleOCR bringt ein eigenes OpenCV (opencv-contrib-python) und ein aelteres
numpy mit. In der normalen .venv wuerde das EasyOCR, YOLO und das
Kamerafenster stoeren. text_reader.py startet dieses Skript deshalb mit dem
Python aus .venv-paddle und tauscht die Bilder ueber stdin/stdout aus:

    Anfrage: eine JSON-Zeile {"height": h, "width": w}, danach h*w*3 Bytes BGR
    Antwort: eine JSON-Zeile [[ecken, text, sicherheit], ...]

Alle Ausgaben von Paddle selbst gehen nach stderr, damit sie das Protokoll
nicht stoeren. Bilder werden nur im Arbeitsspeicher verarbeitet.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="PaddleOCR-Hilfsprozess fuer text_reader.py")
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--lang", default="de")
    parser.add_argument("--allow-download", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = parse_arguments()
    # Das Protokoll bekommt eine eigene Kopie von stdout; alles andere, auch
    # Ausgaben aus dem C++-Teil von Paddle, landet ab jetzt auf stderr.
    protocol = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)
    sys.stdout = sys.stderr

    model_files = args.model_dir / "official_models"
    if not args.allow_download and not any(model_files.glob("*")):
        raise SystemExit(
            f"PaddleOCR-Modelle fehlen in {args.model_dir}\n"
            "Einmalig mit Internet ausfuehren: "
            "python text_reader.py --engine paddle --download-models"
        )
    os.environ["PADDLE_PDX_CACHE_HOME"] = str(args.model_dir)
    # Ohne diese Variable prueft Paddle beim Start die Verbindung zu den
    # Modellservern. Im ESP-WLAN ohne Internet wuerde das haengen.
    os.environ["PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK"] = "True"

    import numpy as np
    from paddleocr import PaddleOCR

    ocr = PaddleOCR(
        lang=args.lang,
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,
    )

    def send(message: object) -> None:
        protocol.write(json.dumps(message, ensure_ascii=False).encode("utf-8") + b"\n")
        protocol.flush()

    send({"ready": True})
    requests = sys.stdin.buffer
    while header := requests.readline():
        size = json.loads(header)
        height, width = size["height"], size["width"]
        data = requests.read(height * width * 3)
        frame = np.frombuffer(data, dtype=np.uint8).reshape(height, width, 3)
        result = ocr.predict(frame)[0]
        send([
            [polygon.tolist(), text, float(score)]
            for polygon, text, score in zip(
                result["rec_polys"], result["rec_texts"], result["rec_scores"]
            )
        ])


if __name__ == "__main__":
    main()
