"""Convert the official Ampel-Pilot SQL labels and extracted images to YOLO.

No SQL is executed. Only literal INSERT rows from three known tables are read.
Use --inspect-only to check annotations without downloading the images.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import random
import re
import shutil
from collections import Counter, defaultdict
from pathlib import Path

import cv2
import yaml
from PIL import Image

ROOT = Path(__file__).resolve().parent
NAMES = {0: "pedestrian_red", 1: "pedestrian_green"}
TOKEN = re.compile(r"\s*('(?:\\.|''|[^'\\])*'|NULL|[-+]?\d+(?:\.\d*)?(?:[eE][-+]?\d+)?|[(),])")


def sql_rows(sql: str, table: str) -> list[dict]:
    schema = re.search(r"CREATE TABLE `" + re.escape(table) + r"` \((.*?)\) ENGINE", sql, re.S)
    if schema is None:
        raise ValueError(f"Missing table: {table}")
    columns = re.findall(r"^\s*`([^`]+)`", schema[1], re.M)
    rows = []
    for insert in re.finditer(r"INSERT INTO `" + re.escape(table) + r"` VALUES (.*?);", sql, re.S):
        values = insert[1]
        position = 0
        row = None
        expect_value = True
        while position < len(values):
            match = TOKEN.match(values, position)
            if match is None:
                if not values[position:].strip():
                    break
                raise ValueError(f"Unsupported SQL literal in {table}")
            token = match[1]
            position = match.end()
            if token == "(":
                if row is not None:
                    raise ValueError("Nested SQL value")
                row, expect_value = [], True
            elif token == ")":
                if row is None or expect_value or len(row) != len(columns):
                    raise ValueError(f"Unexpected row length in {table}")
                rows.append(dict(zip(columns, row)))
                row = None
            elif token == ",":
                if row is not None:
                    if expect_value:
                        raise ValueError("Missing SQL value")
                    expect_value = True
            else:
                if row is None or not expect_value:
                    raise ValueError("Unexpected SQL value")
                if token.startswith("'"):
                    value = token[1:-1].replace("''", "'").replace("\\'", "'").replace("\\\\", "\\")
                elif token == "NULL":
                    value = None
                else:
                    value = float(token) if any(c in token.lower() for c in ".e") else int(token)
                row.append(value)
                expect_value = False
        if row is not None:
            raise ValueError("Incomplete SQL row")
    if not rows:
        raise ValueError(f"No rows in {table}")
    return rows


def read_annotations(path: Path) -> tuple[dict, dict]:
    sql = path.read_text(encoding="utf-8-sig")
    # objects.class references c_classes.label (0/1), not c_classes.id (1/2).
    classes = {int(row["label"]): str(row["name"]).lower() for row in sql_rows(sql, "c_classes")}
    if classes != {0: "red", 1: "green"}:
        raise ValueError(f"Unexpected class mapping: {classes}")
    records = sql_rows(sql, "images")
    images = {int(row["id"]): row for row in records}
    if len(images) != len(records):
        raise ValueError("Duplicate image IDs")
    boxes = defaultdict(list)
    for row in sql_rows(sql, "objects"):
        image_id, class_id = int(row["image_id"]), int(row["class"])
        if image_id not in images or class_id not in NAMES:
            raise ValueError(f"Unknown image/class in object {row['id']}")
        x, y, w, h = (float(row[key]) for key in ("x", "y", "width", "height"))
        if not all(math.isfinite(v) for v in (x, y, w, h)) or w <= 0 or h <= 0:
            raise ValueError(f"Invalid box in object {row['id']}")
        x1, y1 = max(0., x - w / 2), max(0., y - h / 2)
        x2, y2 = min(1., x + w / 2), min(1., y + h / 2)
        if x2 <= x1 or y2 <= y1:
            raise ValueError(f"Box outside image: {row['id']}")
        boxes[image_id].append((class_id, (x1+x2)/2, (y1+y2)/2, x2-x1, y2-y1))
    return images, boxes


def split_groups(ids: list[int], groups: dict[int, str], hashes: dict[int, str], seed: int,
                 val_fraction: float, test_fraction: float) -> dict[int, str]:
    """Keep user-supplied scene groups and pixel-identical images together."""
    parent = {i: i for i in ids}

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    seen = {}
    for i in sorted(ids):
        for key in (("group", groups.get(i, str(i))), ("hash", hashes[i])):
            if key in seen:
                parent[find(i)] = find(seen[key])
            seen[key] = i
    clusters = defaultdict(list)
    for i in sorted(ids):
        clusters[find(i)].append(i)
    clusters = list(clusters.values())
    if len(clusters) < 3:
        raise ValueError("Need at least three independent image groups")
    random.Random(seed).shuffle(clusters)
    targets = {"test": max(1, round(len(ids)*test_fraction)), "val": max(1, round(len(ids)*val_fraction))}
    result, counts = {}, Counter()
    for index, cluster in enumerate(clusters):
        remaining = len(clusters) - index
        if counts["test"] < targets["test"] and remaining > 2:
            split = "test"
        elif counts["val"] < targets["val"] and remaining > 1:
            split = "val"
        else:
            split = "train"
        result.update({i: split for i in cluster})
        counts[split] += len(cluster)
    if set(result.values()) != {"train", "val", "test"}:
        raise ValueError("Could not create three nonempty splits")
    return result


def prepare(sql_path: Path, images_root: Path, output: Path, groups_path: Path | None = None,
            seed: int = 42, val_fraction: float = .15, test_fraction: float = .15) -> dict:
    if not (0 < val_fraction < .5 and 0 < test_fraction < .5 and val_fraction+test_fraction < .8):
        raise ValueError("Invalid validation/test fractions")
    if output.exists():
        raise FileExistsError(f"Output already exists; choose a new --output: {output}")
    images, boxes = read_annotations(sql_path)
    if not images_root.is_dir():
        raise FileNotFoundError(f"Extracted images missing: {images_root}")
    index = defaultdict(list)
    for path in sorted(images_root.rglob("*")):
        if path.is_file():
            index[path.name.lower()].append(path)
    sources, hashes = {}, {}
    for i, row in sorted(images.items()):
        name = f"{row['file_name']}.{row['file_ext']}".lower()
        matches = index[name]
        if len(matches) != 1:
            raise ValueError(f"Expected exactly one image {name}, found {len(matches)}. No partial dataset exported.")
        source = matches[0]
        with Image.open(source) as image:
            if image.size != (row["img_width"], row["img_height"]):
                raise ValueError(f"Image dimensions disagree with annotations: {name}")
            if image.getexif().get(274, 1) != 1:
                raise ValueError(f"EXIF rotation needs manual label verification: {name}")
            hashes[i] = hashlib.sha256(image.convert("RGB").tobytes()).hexdigest()
        sources[i] = source
    groups = {}
    if groups_path:
        with groups_path.open(encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                i = int(row["image_id"])
                if i not in images or i in groups or not row["group"].strip():
                    raise ValueError("Invalid/duplicate group CSV row")
                groups[i] = row["group"].strip()
        if set(groups) != set(images):
            raise ValueError("Group CSV must assign every image exactly once")
    splits = split_groups(list(images), groups, hashes, seed, val_fraction, test_fraction)
    class_counts = {s: Counter(box[0] for i in images if splits[i] == s for box in boxes[i])
                    for s in ("train", "val", "test")}
    if any(set(counts) != set(NAMES) for counts in class_counts.values()):
        raise ValueError("Each split must contain red and green. Review groups or seed.")
    output.mkdir(parents=True)
    for split in ("train", "val", "test"):
        (output / "images" / split).mkdir(parents=True)
        (output / "labels" / split).mkdir(parents=True)
    manifest = []
    previews = Counter()
    for i, source in sorted(sources.items()):
        split = splits[i]
        image_name = f"{i}{source.suffix.lower()}"
        shutil.copy2(source, output / "images" / split / image_name)
        lines = [f"{c} {x:.8f} {y:.8f} {w:.8f} {h:.8f}" for c, x, y, w, h in boxes[i]]
        (output / "labels" / split / f"{i}.txt").write_text("\n".join(lines)+"\n", encoding="utf-8")
        manifest.append({"id": i, "source": source.name, "split": split, "group": groups.get(i), "pixel_sha256": hashes[i]})
        if previews[split] < 4:
            frame = cv2.imread(str(source))
            height, width = frame.shape[:2]
            for c, x, y, w, h in boxes[i]:
                a, b = (int((x-w/2)*width), int((y-h/2)*height)), (int((x+w/2)*width), int((y+h/2)*height))
                color = (0, 0, 255) if c == 0 else (0, 200, 0)
                cv2.rectangle(frame, a, b, color, 3)
                cv2.putText(frame, NAMES[c], a, cv2.FONT_HERSHEY_SIMPLEX, .7, color, 2)
            preview_dir = output / "previews"
            preview_dir.mkdir(exist_ok=True)
            cv2.imwrite(str(preview_dir / f"{split}_{i}.jpg"), frame)
            previews[split] += 1
    config = {"path": output.resolve().as_posix(), "train": "images/train", "val": "images/val", "test": "images/test", "names": NAMES}
    (output / "dataset.yaml").write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    report = {"seed": seed, "annotation_sha256": hashlib.sha256(sql_path.read_bytes()).hexdigest(),
              "images": dict(Counter(splits.values())), "boxes": class_counts,
              "negative_images": sum(not boxes[i] for i in images),
              "grouped_by_scene": bool(groups_path), "manifest": manifest}
    (output / "split_manifest.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    if not groups_path:
        print("WARNING: Random image split, exact duplicates grouped. Nearby scenes may still leak. Use --groups and a separate ESP test set.")
    print(f"Dataset: {output / 'dataset.yaml'}; images: {report['images']}; boxes: {class_counts}")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sql", type=Path, default=ROOT / "downloads/ampel_pilot/ampelpilot_data.sql")
    parser.add_argument("--images-root", type=Path, default=ROOT / "downloads/ampel_pilot/images")
    parser.add_argument("--output", type=Path, default=ROOT / "datasets/ampel_pilot_yolo")
    parser.add_argument("--groups", type=Path, help="CSV: image_id,group; same scene/recording = same group")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--val-fraction", type=float, default=.15)
    parser.add_argument("--test-fraction", type=float, default=.15)
    parser.add_argument("--inspect-only", action="store_true")
    args = parser.parse_args()
    if args.inspect_only:
        images, boxes = read_annotations(args.sql)
        print(f"Images: {len(images)}; boxes: {sum(map(len, boxes.values()))}; classes: {Counter(b[0] for bs in boxes.values() for b in bs)}")
        return
    prepare(args.sql, args.images_root, args.output, args.groups, args.seed, args.val_fraction, args.test_fraction)


if __name__ == "__main__":
    main()
