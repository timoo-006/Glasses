"""Offline integration checks; no camera, downloads or training required."""
import contextlib
import io
import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import yaml
from PIL import Image

TRAINING = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TRAINING))
sys.path.insert(0, str(TRAINING.parent / "traffic_light_demo"))
from prepare_ampel_pilot import prepare, read_annotations, split_groups
from download_ampel_pilot import check_archives, download
from state_model import model_classes
from traffic_light_detector import StableResult, TrafficLightBox, YoloTrafficLightDetector, state_detection


def table(name, columns, values):
    schema = ",\n".join(f" `{column}` text" for column in columns)
    return f"CREATE TABLE `{name}` (\n{schema}\n) ENGINE=InnoDB;\nINSERT INTO `{name}` VALUES {values};\n"


def fixture(root):
    images = root / "images"
    images.mkdir()
    records, objects = [], []
    for i in range(20):
        Image.new("RGB", (64, 48), (i*10, 20, 30)).save(images / f"image{i}.png")
        records.append(f"({i},'image{i}','png',64,48)")
        objects.extend((f"({i*2},{i},0,0.3,0.5,0.2,0.4)", f"({i*2+1},{i},1,0.7,0.5,0.2,0.4)"))
    sql = table("c_classes", ["id", "name", "label"], "(1,'Red','0'),(2,'Green','1')")
    sql += table("images", ["id", "file_name", "file_ext", "img_width", "img_height"], ",".join(records))
    sql += table("objects", ["id", "image_id", "class", "x", "y", "width", "height"], ",".join(objects))
    sql_path = root / "labels.sql"
    sql_path.write_text(sql, encoding="utf-8")
    return sql_path, images


class DatasetTests(unittest.TestCase):
    def test_conversion_labels_splits_previews_and_manifest(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            sql, images = fixture(root)
            output = root / "output"
            with contextlib.redirect_stdout(io.StringIO()):
                report = prepare(sql, images, output)
            self.assertEqual(report["images"], {"train": 14, "val": 3, "test": 3})
            self.assertEqual(len(report["manifest"]), 20)
            config = yaml.safe_load((output / "dataset.yaml").read_text())
            self.assertEqual(config["names"], {0: "pedestrian_red", 1: "pedestrian_green"})
            for split in ("train", "val", "test"):
                self.assertTrue(list((output / "previews").glob(f"{split}_*.jpg")))
                self.assertEqual(len(list((output / "images" / split).iterdir())), report["images"][split])
                for label in (output / "labels" / split).glob("*.txt"):
                    rows = [line.split() for line in label.read_text().splitlines()]
                    self.assertEqual([r[0] for r in rows], ["0", "1"])
                    np.testing.assert_allclose([float(v) for v in rows[0][1:]], [.3, .5, .2, .4])
            self.assertEqual(json.loads((output / "split_manifest.json").read_text())["seed"], 42)
            with self.assertRaises(FileExistsError):
                prepare(sql, images, output)

    def test_missing_image_does_not_export_partial_dataset(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            sql, images = fixture(root)
            (images / "image19.png").unlink()
            with self.assertRaisesRegex(ValueError, "No partial dataset"):
                prepare(sql, images, root / "output")
            self.assertFalse((root / "output").exists())

    def test_duplicate_pixels_and_scenes_stay_together(self):
        ids = list(range(20))
        hashes = {i: str(i) for i in ids}
        hashes[1] = hashes[0]
        groups = {i: str(i) for i in ids}
        groups[2] = groups[1]
        result = split_groups(ids, groups, hashes, 42, .15, .15)
        self.assertEqual(result[0], result[1])
        self.assertEqual(result[1], result[2])
        self.assertEqual(set(result.values()), {"train", "val", "test"})
        self.assertEqual(result, split_groups(ids, groups, hashes, 42, .15, .15))

    def test_unknown_class_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            sql, _ = fixture(Path(folder))
            sql.write_text(sql.read_text().replace("(0,0,0,0.3", "(0,0,9,0.3"))
            with self.assertRaisesRegex(ValueError, "Unknown image/class"):
                read_annotations(sql)

    def test_exif_rotation_requires_review(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            sql, images = fixture(root)
            exif = Image.Exif()
            exif[274] = 6
            Image.new("RGB", (64, 48)).save(images / "image0.png", exif=exif)
            with self.assertRaisesRegex(ValueError, "EXIF rotation"):
                prepare(sql, images, root / "output")


class DownloadTests(unittest.TestCase):
    def test_unavailable_archive_returns_failure(self):
        error = urllib.error.HTTPError("https://example.invalid", 404, "Not Found", {}, None)
        with patch("download_ampel_pilot.urllib.request.urlopen", side_effect=error) as request:
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertFalse(check_archives("https://example.invalid"))
        self.assertEqual(request.call_count, 4)

    def test_complete_download_is_published_and_not_overwritten(self):
        with tempfile.TemporaryDirectory() as folder:
            destination = Path(folder) / "test.sql"
            source = io.BytesIO(b"labels")
            source.headers = {"Content-Length": "6"}
            with patch("download_ampel_pilot.urllib.request.urlopen", return_value=source) as request:
                with contextlib.redirect_stdout(io.StringIO()):
                    download("https://example.invalid", destination)
                    download("https://example.invalid", destination)
            self.assertEqual(destination.read_bytes(), b"labels")
            self.assertEqual(request.call_count, 1)

    def test_incomplete_download_never_becomes_final_file(self):
        with tempfile.TemporaryDirectory() as folder:
            destination = Path(folder) / "test.zip"
            source = io.BytesIO(b"short")
            source.headers = {"Content-Length": "100"}
            with patch("download_ampel_pilot.urllib.request.urlopen", return_value=source):
                with contextlib.redirect_stdout(io.StringIO()):
                    with self.assertRaisesRegex(OSError, "Unvollstaendiger Download"):
                        download("https://example.invalid", destination)
            self.assertFalse(destination.exists())


class Tensor:
    def __init__(self, values):
        self.values = np.array(values)
    def cpu(self):
        return self
    def numpy(self):
        return self.values


class Boxes:
    def __init__(self):
        self.xyxy = Tensor([[250, 180, 350, 360]] * 3)
        self.conf = Tensor([.59, .67, .99])
        self.cls = Tensor([1, 0, 9])
    def __len__(self):
        return 3


class StateTests(unittest.TestCase):
    def test_names_not_numbers_define_state(self):
        classes = model_classes({0: "pedestrian_green", 1: "pedestrian_red"}, "state")
        detection = state_detection(TrafficLightBox(85, (10, 10, 30, 50), classes[0]))
        self.assertEqual(detection.color, "GRUEN")
        self.assertEqual(detection.kind, "MODELL")
        self.assertEqual(state_detection(TrafficLightBox(80, (10, 10, 30, 50), "red")).color, "ROT")
        self.assertIsNone(state_detection(TrafficLightBox(99, (10, 10, 30, 50), "off")))
        self.assertIsNone(state_detection(None))

    def test_wrong_checkpoint_fails_before_camera(self):
        with self.assertRaises(ValueError):
            model_classes({9: "traffic light"}, "state")
        with self.assertRaises(ValueError):
            model_classes({0: "pedestrian_red", 1: "pedestrian_green"}, "coco-hsv")
        with self.assertRaises(ValueError):
            model_classes({0: "red", 1: "green", 2: "person"}, "state")
        self.assertEqual(model_classes({0: "person", 9: "traffic light"}, "coco-hsv"), {9: "traffic light"})

    def test_detector_filters_confidence_and_unknown_classes(self):
        detector = YoloTrafficLightDetector.__new__(YoloTrafficLightDetector)
        detector._classes = {0: "pedestrian_green", 1: "pedestrian_red"}
        detector._confidence = .6
        detector._predict = lambda frame: SimpleNamespace(boxes=Boxes())
        result = detector.find_best(np.zeros((480, 640, 3), dtype=np.uint8))
        self.assertEqual(result.label, "pedestrian_green")
        self.assertEqual(result.confidence, 67)

    def test_confirmation_and_fast_unknown_with_model_confidence(self):
        stabilizer = StableResult(min_confidence=0)
        detection = state_detection(TrafficLightBox(60, (10, 10, 30, 50), "pedestrian_red"))
        for timestamp in (0, .2, .4, .6, .8):
            self.assertEqual(stabilizer.update(detection, now=timestamp)[0], "UNBEKANNT")
        self.assertEqual(stabilizer.update(detection, now=1.01)[0], "ROT")
        self.assertEqual(stabilizer.update(None, now=1.1)[0], "ROT")
        self.assertEqual(stabilizer.update(None, now=1.41)[0], "UNBEKANNT")
        old_mode = StableResult()
        with patch("traffic_light_detector.time.monotonic", side_effect=[0, 2]):
            old_mode.update(detection)
            self.assertEqual(old_mode.update(detection)[0], "UNBEKANNT")


if __name__ == "__main__":
    unittest.main()
