"""Trainiert ein kleines YOLO-Modell fuer Ampelzustand und Ampelposition."""

from __future__ import annotations

import argparse
import os
from pathlib import Path

import torch
import yaml
from training_metadata import collect_metadata, save_metadata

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
        default=None,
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
    parser.add_argument("--dataset", choices=("bosch", "ampel-pilot"), default="bosch")
    parser.add_argument("--name", help="Eigener Laufname; vorhandene Laeufe werden nicht ueberschrieben")
    parser.add_argument("--seed", type=int, default=42)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    dataset_folder = "ampel_pilot_yolo" if args.dataset == "ampel-pilot" else "bosch_yolo"
    args.data = args.data or SCRIPT_DIR / "datasets" / dataset_folder / "dataset.yaml"
    args.name = args.name or ("ampel_pilot_yolo26n_traffic_state" if args.dataset == "ampel-pilot" else "bosch_yolo26n_traffic_state")
    if args.epochs < 1 or args.imgsz < 32 or args.batch < 1 or args.workers < 0:
        raise ValueError("Ungueltige Trainingsparameter")
    if not args.data.is_file():
        raise FileNotFoundError(f"Datensatz-Konfiguration fehlt: {args.data}")
    if not args.model.is_file():
        raise FileNotFoundError(f"Ausgangsmodell fehlt: {args.model}")
    config = yaml.safe_load(args.data.read_text(encoding="utf-8"))
    names = config["names"]
    labels = set(names.values() if isinstance(names, dict) else names)
    expected = {"pedestrian_red", "pedestrian_green"} if args.dataset == "ampel-pilot" else {"red", "yellow", "green", "off"}
    if labels != expected:
        raise ValueError(f"Datensatz passt nicht zu --dataset {args.dataset}: {labels}")
    if args.device != "cpu" and not torch.cuda.is_available():
        raise RuntimeError(
            "CUDA-GPU nicht verfuegbar. Fuehre zuerst check_gpu.py aus und installiere "
            "eine CUDA-Version von PyTorch."
        )

    metadata = collect_metadata(args.data)
    model = YOLO(str(args.model))
    model.add_callback("on_pretrain_routine_start",
                       lambda trainer: save_metadata(trainer.save_dir, metadata))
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
        seed=args.seed,
        hsv_h=0.0,  # Hue shifts would change the meaning of red/green labels.
        hsv_s=0.2,
        hsv_v=0.3,
    )
    print(f"Training abgeschlossen. Ergebnisse: {results.save_dir}")
    print(f"Bestes Modell: {Path(results.save_dir) / 'weights' / 'best.pt'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
