"""Datensatzkonfiguration und Aufteilung einem Trainingslauf zuordnen."""
import hashlib
import json
from pathlib import Path


def collect_metadata(data):
    data = Path(data).resolve()
    files = {"dataset.yaml": data.read_bytes()}
    manifest = data.parent / "split_manifest.json"
    if manifest.is_file():
        files[manifest.name] = manifest.read_bytes()
    metadata = {
        "source_config": str(data),
        "sha256": {name: hashlib.sha256(content).hexdigest() for name, content in files.items()},
        "split_manifest_present": manifest.is_file(),
    }
    files["metadata.json"] = json.dumps(metadata, indent=2).encode("utf-8")
    return files


def save_metadata(save_dir, files):
    destination = Path(save_dir) / "dataset_provenance"
    destination.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        (destination / name).write_bytes(content)
