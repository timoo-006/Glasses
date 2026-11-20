"""Evaluate a trained checkpoint once on the held-out test split."""
import argparse
from pathlib import Path

from train import SCRIPT_DIR, YOLO


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--data", type=Path, required=True,
                        help="dataset.yaml der zum Modell gehoerenden, getrennten Testaufteilung")
    parser.add_argument("--device", default="0")
    parser.add_argument("--imgsz", type=int, default=640, help="Wie Live-Erkennung; separat auch Trainingsaufloesung pruefen")
    parser.add_argument("--batch", type=int, default=2)
    args = parser.parse_args()
    if not args.model.is_file() or not args.data.is_file():
        raise FileNotFoundError("Modell oder dataset.yaml fehlt")
    YOLO(str(args.model)).val(data=str(args.data), split="test", device=args.device,
                             imgsz=args.imgsz, batch=args.batch, workers=0,
                             project=str(SCRIPT_DIR / "runs"), name="held_out_test", plots=True)


if __name__ == "__main__":
    main()
