"""Bedienzustand fuer Tastatur und Touchpads der Rev-A2-Firmware."""

from dataclasses import dataclass, replace
from http.client import HTTPException
import json
import threading
import time
from urllib.parse import urlsplit
from urllib.request import urlopen


@dataclass(frozen=True)
class ModeControls:
    mode: str = "walk"
    enabled: bool = True
    revision: int = 0

    def with_key(self, key):
        if key in (ord("w"), ord("W")) and self.mode != "walk":
            return replace(self, mode="walk")
        if key in (ord("d"), ord("D")) and self.mode != "drive":
            return replace(self, mode="drive")
        if key in (ord("p"), ord("P")):
            return replace(self, enabled=not self.enabled)
        return self


def controls_from_status(payload):
    if not isinstance(payload, dict) or payload.get("touch_ready") is not True:
        return None
    mode = payload.get("recognition_mode")
    enabled = payload.get("recognition_enabled")
    revision = payload.get("touch_revision")
    if (mode not in ("walk", "drive") or type(enabled) is not bool
            or type(revision) is not int or not 0 <= revision < 2**29):
        return None
    return ModeControls(mode, enabled, revision)


def touch_status_url(stream_url):
    stream = urlsplit(stream_url)
    if stream.scheme != "http" or not stream.hostname:
        raise ValueError("Touchpads erwarten die HTTP-Streamadresse der Rev-A2-Firmware.")
    host = f"[{stream.hostname}]" if ":" in stream.hostname else stream.hostname
    return f"http://{host}/status"


class EspTouchReader:
    """Liest den Status auf Port 80 unabhaengig von Anzeige und Stream auf 81."""

    def __init__(self, stream_url):
        self._url = touch_status_url(stream_url)
        self._stop = threading.Event()
        self._latest = (float("-inf"), None)
        self._thread = threading.Thread(target=self._read_status, daemon=True, name="esp-touch-status")
        self._thread.start()

    def _read_status(self):
        while not self._stop.is_set():
            queried_at = time.monotonic()
            try:
                with urlopen(self._url, timeout=0.5) as response:
                    controls = controls_from_status(json.loads(response.read(2048)))
            except (OSError, ValueError, HTTPException):
                controls = None
            self._latest = (queried_at, controls)
            self._stop.wait(0.15)

    def snapshot(self, now):
        queried_at, controls = self._latest
        return controls if now - queried_at <= 1.0 else None

    def close(self):
        self._stop.set()
        self._thread.join(timeout=0.6)
