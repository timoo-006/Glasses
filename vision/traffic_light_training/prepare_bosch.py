"""Konvertiert die Bosch Small Traffic Lights Dataset-Labels ins YOLO-Format."""

from __future__ import annotations

import argparse
import random
import shutil
from collections import defaultdict
from pathlib import Path

import cv2
import yaml


CLASS_NAMES = ("red", "yellow", "green", "off")


def parse_args() -> argparse.Namespace:
    script_dir = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--images-root",
        type=Path,
        default=script_dir / "downloads" / "bosch_additional",
        help="Ordner, in den dataset_additional_rgb.zip entpackt wurde",
    )
    parser.add_argument(
        "--labels-yaml",
        type=Path,
        default=script_dir / "downloads" / "additional_train.yaml",
        help="Originale Bosch-YAML-Datei",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=script_dir / "datasets" / "bosch_yolo",
        help="Ausgabeordner des fertigen YOLO-Datensatzes",
    )
    parser.add_argument("--val-fraction", type=float, default=0.20)
    parser.add_argument("--seed", type=int, default=42)
    return parser.parse_args()


def normalise_class(label: str) -> int | None:
    """Fasst z. B. RedLeft als Rot zusammen und ignoriert unbekannte Klassen."""
    compact = "".join(character for character in label.lower() if character.isalpha())
    for class_id, class_name in enumerate(CLASS_NAMES):
        if compact.startswith(class_name):
            return class_id
    return None


def locate_image(images_root: Path, dataset_path: str) -> Path:
    relative = Path(dataset_path.replace("\\", "/").removeprefix("./"))
    candidates = [images_root / relative, images_root / relative.name]
    for candidate in candidates:
        if candidate.is_file():
            return candidate

    matches = list(images_root.rglob(relative.name))
    relative_text = relative.as_posix().lower()
    suffix_matches = [
        match for match in matches if match.as_posix().lower().endswith(relative_text)
    ]
    if len(suffix_matches) == 1:
        return suffix_matches[0]
    if len(matches) == 1:
        return matches[0]
    if not matches:
        raise FileNotFoundError(f"Bild nicht gefunden: {dataset_path}")
    raise RuntimeError(
        f"Mehrere Bilder heissen {relative.name}, aber keines passt eindeutig zu {dataset_path}."
    )


def split_recording_groups(records: list[dict], val_fraction: float, seed: int) -> set[str]:
    groups: dict[str, list[dict]] = defaultdict(list)
    for record in records:
        path = Path(str(record.get("path", "")).replace("\\", "/"))
        groups[path.parent.as_posix()].append(record)

    group_names = list(groups)
    random.Random(seed).shuffle(group_names)
    if len(group_names) < 2:
        return set()

    target = max(1, round(len(records) * val_fraction))
    selected: set[str] = set()
    count = 0
    for group_name in group_names:
        if len(selected) == len(group_names) - 1:
            break
        selected.add(group_name)
        count += len(groups[group_name])
        if count >= target:
            break
    return selected


def safe_name(dataset_path: str) -> str:
    path = Path(dataset_path.replace("\\", "/").removeprefix("./"))
    parts = [part for part in path.with_suffix("").parts if part not in (".", "rgb", "additional")]
    return "__".join(parts) + path.suffix.lower()


def main() -> int:
    args = parse_args()
    if not 0.05 <= args.val_fraction <= 0.5:
        raise ValueError("--val-fraction muss zwischen 0.05 und 0.5 liegen.")
    if not args.labels_yaml.is_file():
        raise FileNotFoundError(f"Label-Datei fehlt: {args.labels_yaml}")
    if not args.images_root.is_dir():
        raise FileNotFoundError(f"Bildordner fehlt: {args.images_root}")

    with args.labels_yaml.open("r", encoding="utf-8") as handle:
        records = yaml.safe_load(handle) or []
    if not isinstance(records, list) or not records:
        raise ValueError("Die Bosch-YAML-Datei enthaelt keine Bild-Eintraege.")

    val_groups = split_recording_groups(records, args.val_fraction, args.seed)
    fallback_random = random.Random(args.seed)
    counts = defaultdict(int)

    for split in ("train", "val"):
        (args.output / "images" / split).mkdir(parents=True, exist_ok=True)
        (args.output / "labels" / split).mkdir(parents=True, exist_ok=True)

    for record in records:
        dataset_path = str(record["path"])
        group = Path(dataset_path.replace("\\", "/")).parent.as_posix()
        if val_groups:
            split = "val" if group in val_groups else "train"
        else:
            split = "val" if fallback_random.random() < args.val_fraction else "train"

        source = locate_image(args.images_root, dataset_path)
        image = cv2.imread(str(source))
        if image is None:
            raise RuntimeError(f"Bild kann nicht gelesen werden: {source}")
        height, width = image.shape[:2]

        image_name = safe_name(dataset_path)
        target_image = args.output / "images" / split / image_name
        target_label = args.output / "labels" / split / f"{Path(image_name).stem}.txt"
        shutil.copy2(source, target_image)

        yolo_lines: list[str] = []
        for box in record.get("boxes", []):
            class_id = normalise_class(str(box.get("label", "")))
            if class_id is None:
                counts["ignored_boxes"] += 1
                continue

            x_min = max(0.0, min(float(box["x_min"]), width - 1.0))
            x_max = max(0.0, min(float(box["x_max"]), width - 1.0))
            y_min = max(0.0, min(float(box["y_min"]), height - 1.0))
            y_max = max(0.0, min(float(box["y_max"]), height - 1.0))
            box_width = x_max - x_min
            box_height = y_max - y_min
            if box_width <= 0 or box_height <= 0:
                counts["invalid_boxes"] += 1
                continue

            x_center = (x_min + x_max) / 2.0 / width
            y_center = (y_min + y_max) / 2.0 / height
            yolo_lines.append(
                f"{class_id} {x_center:.7f} {y_center:.7f} "
                f"{box_width / width:.7f} {box_height / height:.7f}"
            )
            counts[f"box_{CLASS_NAMES[class_id]}"] += 1

        target_label.write_text("\n".join(yolo_lines), encoding="utf-8")
        counts[f"image_{split}"] += 1
        if not yolo_lines:
            counts["negative_images"] += 1

    dataset_yaml = {
        "path": args.output.resolve().as_posix(),
        "train": "images/train",
        "val": "images/val",
        "names": {index: name for index, name in enumerate(CLASS_NAMES)},
    }
    with (args.output / "dataset.yaml").open("w", encoding="utf-8") as handle:
        yaml.safe_dump(dataset_yaml, handle, sort_keys=False)

    print(f"Datensatz erstellt: {args.output.resolve()}")
    for key in sorted(counts):
        print(f"  {key}: {counts[key]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
