"""Download Ampel-Pilot metadata; large split archives require --images.

The official image host returned 404 during preparation on 2026-11-06.
--check checks all archive links without downloading the dataset.
"""
from __future__ import annotations

import argparse
import shutil
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
METADATA = "https://raw.githubusercontent.com/patVlnta/Ampel-Pilot-Dataset/master/"
ARCHIVES = "https://s3.eu-central-1.amazonaws.com/ampelpilot.data/downloads/"
PARTS = ["ampelpilot_dataset." + extension for extension in ("zip", "z01", "z02", "z03")]


def check_archives(base_url: str) -> bool:
    available = True
    for name in PARTS:
        request = urllib.request.Request(base_url.rstrip("/") + "/" + name, method="HEAD")
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                print(f"{name}: HTTP {response.status}; bytes: {response.headers.get('Content-Length', '?')}")
        except (urllib.error.URLError, TimeoutError) as error:
            print(f"{name}: nicht erreichbar: {error}", file=sys.stderr)
            available = False
    return available


def download(url: str, destination: Path) -> None:
    if destination.exists():
        if destination.stat().st_size == 0:
            raise ValueError(f"Leere Datei vorhanden: {destination}")
        print(f"Vorhanden, nicht erneut geladen: {destination.name}")
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    partial = destination.with_name(destination.name + ".part")
    print(f"Lade {destination.name} ...", flush=True)
    with urllib.request.urlopen(url, timeout=60) as source, partial.open("wb") as target:
        expected = source.headers.get("Content-Length")
        shutil.copyfileobj(source, target)
    if partial.stat().st_size == 0 or (expected and partial.stat().st_size != int(expected)):
        raise OSError(f"Unvollstaendiger Download: {partial}")
    partial.replace(destination)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "downloads/ampel_pilot")
    parser.add_argument("--images", action="store_true", help="Alle vier Archivteile laden, zusammen ca. 3.7 GB")
    parser.add_argument("--check", action="store_true", help="Nur Erreichbarkeit der Bildarchive pruefen")
    parser.add_argument("--base-url", default=ARCHIVES, help="Alternative Archivquelle, falls offiziell bereitgestellt")
    args = parser.parse_args()
    try:
        if args.check:
            return 0 if check_archives(args.base_url) else 1
        for remote, local in (("database/ampelpilot_data.sql", "ampelpilot_data.sql"),
                              ("README.md", "SOURCE_README.md"), ("LICENSE", "LICENSE")):
            download(METADATA + remote, args.output / local)
        if args.images:
            if not check_archives(args.base_url):
                print("Bilddownload abgebrochen. Lokale vollstaendige Archive oder eine erreichbare Ersatzquelle erforderlich.", file=sys.stderr)
                return 1
            for name in PARTS:
                download(args.base_url.rstrip("/") + "/" + name, args.output / name)
            print("Alle Teile geladen. Mit 7-Zip das .zip oeffnen; alle .z01-.z03 muessen daneben liegen.")
        else:
            print("Nur Beschriftungen und Quellenhinweise geladen. Bilder: --check, danach --images.")
        return 0
    except (urllib.error.URLError, OSError, ValueError) as error:
        print(f"Download fehlgeschlagen: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
