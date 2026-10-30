"""Trainiert ein kleines YOLO-Modell fuer Ampelzustand und Ampelposition."""

from __future__ import annotations

import argparse
import os
from pathlib import Path

import torch

SCRIPT_DIR = Path(__file__).resolve().parent
LOCAL_YOLO_CONFIG = SCRIPT_DIR / ".ultralytics"
LOCAL_YOLO_CONFIG.mkdir(exist_ok=True)
os.environ.setdefault("YOLO_CONFIG_DIR", str(LOCAL_YOLO_CONFIG))
from ultralytics import YOLO


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data",
        type=Path,
        default=SCRIPT_DIR / "datasets" / "bosch_yolo" / "dataset.yaml",
    )
    parser.add_argument(
        "--model",
        type=Path,
        default=SCRIPT_DIR.parent / "traffic_light_demo" / "models" / "yolo26n.pt",
        help="Vortrainiertes Ausgangsmodell",
    )
    parser.add_argument("--epochs", type=int, default=40)
    parser.add_argument("--imgsz", type=int, default=960)
    parser.add_argument("--batch", type=int, default=4)
    parser.add_argument("--device", default="0", help="0 fuer erste NVIDIA-GPU, cpu nur zum Test")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--name", default="bosch_yolo26n_traffic_state")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if not args.data.is_file():
        raise FileNotFoundError(f"Datensatz-Konfiguration fehlt: {args.data}")
    if not args.model.is_file():
        raise FileNotFoundError(f"Ausgangsmodell fehlt: {args.model}")
    if args.device != "cpu" and not torch.cuda.is_available():
        raise RuntimeError(
            "CUDA-GPU nicht verfuegbar. Fuehre zuerst check_gpu.py aus und installiere "
            "eine CUDA-Version von PyTorch."
        )

    model = YOLO(str(args.model))
    results = model.train(
        data=str(args.data),
        epochs=args.epochs,
        imgsz=args.imgsz,
        batch=args.batch,
        device=args.device,
        workers=args.workers,
        project=str(SCRIPT_DIR / "runs"),
        name=args.name,
        pretrained=True,
        patience=12,
        close_mosaic=10,
        cache=False,
        plots=True,
    )
    print(f"Training abgeschlossen. Ergebnisse: {results.save_dir}")
    print(f"Bestes Modell: {Path(results.save_dir) / 'weights' / 'best.pt'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
