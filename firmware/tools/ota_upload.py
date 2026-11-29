"""Neue Firmware per WLAN auf die Brille spielen (OTA).

Beispiel (im Ordner firmware, nach idf.py build):
    python tools/ota_upload.py 192.168.1.146

Das Passwort kommt aus firmware/ota_password.txt, die Firmware aus
build/smart_glasses.bin. Beides laesst sich mit --password-file und --bin
aendern. Braucht nur die Python-Standardbibliothek.
"""

import argparse
import http.client
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

FIRMWARE_DIR = Path(__file__).resolve().parent.parent


def request(host, method, path, password=None, body=b"", timeout=10):
    headers = {"Content-Length": str(len(body))}
    if password is not None:
        headers["X-OTA-Password"] = password
    req = urllib.request.Request(f"http://{host}{path}", data=body if method == "POST" else None,
                                 headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return response.status, response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode("utf-8", "replace")


def firmware_version(host, timeout=3):
    try:
        status, text = request(host, "GET", "/status", timeout=timeout)
        return json.loads(text).get("firmware", "?") if status == 200 else None
    except (OSError, ValueError, http.client.HTTPException):
        return None


def main():
    parser = argparse.ArgumentParser(description="Firmware per WLAN auf die Brille spielen")
    parser.add_argument("host", help="IP-Adresse der Brille, z. B. 192.168.1.146")
    parser.add_argument("--bin", type=Path, default=FIRMWARE_DIR / "build" / "smart_glasses.bin",
                        help="App-Datei (Standard: build/smart_glasses.bin)")
    parser.add_argument("--password-file", type=Path, default=FIRMWARE_DIR / "ota_password.txt")
    args = parser.parse_args()

    if not args.bin.is_file():
        sys.exit(f"Firmware nicht gefunden: {args.bin} (erst idf.py build, bei anderem Build-Ordner --bin angeben)")
    if not args.password_file.is_file():
        sys.exit(f"Passwortdatei fehlt: {args.password_file}")
    password = args.password_file.read_text(encoding="utf-8-sig").strip()
    image = args.bin.read_bytes()

    old = firmware_version(args.host)
    if old is None:
        sys.exit(f"Brille unter {args.host} nicht erreichbar")
    print(f"Brille erreichbar, Firmware {old}")

    # Erst nur das Passwort pruefen, damit ein Fehler nicht mitten im Upload kommt.
    status, text = request(args.host, "POST", "/ota", password)
    if status != 200:
        sys.exit(f"Abgelehnt ({status}): {text}")

    print(f"Lade {args.bin.name} hoch ({len(image) / 1024:.0f} KB) ...")
    started = time.monotonic()
    try:
        status, text = request(args.host, "POST", "/ota", password, image, timeout=120)
    except (OSError, http.client.HTTPException) as error:
        sys.exit(f"Upload abgebrochen: {error}")
    if status != 200:
        sys.exit(f"Update fehlgeschlagen ({status}): {text}")
    print(f"{text} ({time.monotonic() - started:.0f} s)")

    print("Warte auf die Brille ...")
    time.sleep(3)
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        new = firmware_version(args.host)
        if new is not None:
            print(f"Brille wieder da, Firmware {new}")
            if new == old:
                print("Hinweis: gleiche Version wie vorher. Entweder ohne neuen Commit gebaut "
                      "oder die neue Firmware ist nicht gestartet (Rollback). Log per USB pruefen.")
            return
        time.sleep(2)
    sys.exit("Brille nach 60 s nicht wieder im WLAN. Log per USB pruefen oder Setup-Portal nutzen.")


if __name__ == "__main__":
    main()
