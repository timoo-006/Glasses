import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from training_metadata import collect_metadata, save_metadata


class MetadataTests(unittest.TestCase):
    def test_run_keeps_original_split_even_if_source_changes(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            data = root / "dataset.yaml"
            data.write_bytes(b"names: [red, green]\n")
            manifest = root / "split_manifest.json"
            manifest.write_bytes(b'{"test": [42]}')
            files = collect_metadata(data)
            manifest.write_bytes(b'{"test": [99]}')
            save_metadata(root / "run", files)
            saved = root / "run/dataset_provenance"
            self.assertEqual((saved / manifest.name).read_bytes(), b'{"test": [42]}')
            metadata = json.loads((saved / "metadata.json").read_text())
            self.assertEqual(metadata["sha256"][manifest.name],
                             hashlib.sha256(b'{"test": [42]}').hexdigest())

    def test_missing_manifest_is_explicit(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder) / "dataset.yaml"
            data.write_bytes(b"names: [red, green]\n")
            files = collect_metadata(data)
            self.assertFalse(json.loads(files["metadata.json"])["split_manifest_present"])
