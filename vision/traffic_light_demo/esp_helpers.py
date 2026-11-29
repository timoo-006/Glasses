"""Hilfsfunktionen fuer die ESP-Kamera: Suche, Bildausrichtung und Einzelfoto.

Alle Bilder bleiben im Arbeitsspeicher, es wird nichts gespeichert.
"""

from __future__ import annotations

import socket
import urllib.parse
import urllib.request

import cv2
import numpy as np


# Der ESP braucht fuer ein grosses Foto etwa eine Sekunde, ueber den
# Handy-Hotspot kommt die Uebertragung dazu.
PHOTO_TIMEOUT_SECONDS = 10

# Reihenfolge der Suche ohne Adresse:
#   iip-brille.local / iip-brille: Firmware in firmware/ (Hostname im WLAN)
#   ampel-esp.local:                bisherige XIAO-Firmware mit mDNS
#   192.168.4.1:                    eigenes Netz des ESP
ESP_HOSTS = ("iip-brille.local", "iip-brille", "ampel-esp.local", "192.168.4.1")
ESP_STREAM_PORT = 81
ESP_CONNECT_TIMEOUT_SECONDS = 2


def photo_url_for(stream_url: str) -> str:
    """Adresse des Einzelfotos, z. B. http://172.20.10.2/capture."""
    parts = urllib.parse.urlsplit(stream_url)
    return f"{parts.scheme}://{parts.hostname}/capture"


_ROTATIONS = {
    90: cv2.ROTATE_90_CLOCKWISE,
    180: cv2.ROTATE_180,
    270: cv2.ROTATE_90_COUNTERCLOCKWISE,
}


def correct_orientation(frame: np.ndarray, horizontal: bool, vertical: bool,
                        rotate: int = 0) -> np.ndarray:
    """Dreht ein gedreht, seitenverkehrt oder kopfueber ankommendes ESP-Bild zurueck.

    Zuerst wird um `rotate` Grad im Uhrzeigersinn gedreht, danach gespiegelt.
    Beide Spiegelungen zusammen entsprechen einer Drehung um 180 Grad.
    """
    if rotate:
        frame = cv2.rotate(frame, _ROTATIONS[rotate])
    if horizontal and vertical:
        return cv2.flip(frame, -1)
    if horizontal:
        return cv2.flip(frame, 1)
    if vertical:
        return cv2.flip(frame, 0)
    return frame


class OrientedSource:
    """Kameraquelle, deren Bilder vor der Auswertung richtig gedreht werden."""

    def __init__(self, source, horizontal: bool, vertical: bool, rotate: int = 0) -> None:
        self._source = source
        self._horizontal = horizontal
        self._vertical = vertical
        self._rotate = rotate

    def isOpened(self) -> bool:
        return self._source.isOpened()

    def set(self, prop, value):
        return self._source.set(prop, value)

    def read(self):
        success, frame = self._source.read()
        if success and frame is not None:
            frame = correct_orientation(frame, self._horizontal, self._vertical, self._rotate)
        return success, frame

    def release(self) -> None:
        self._source.release()


def fetch_photo(url: str, flip_horizontal: bool, flip_vertical: bool,
                rotate: int = 0) -> np.ndarray:
    """Holt ein hochaufgeloestes Einzelfoto vom ESP (nur im Arbeitsspeicher)."""
    with urllib.request.urlopen(url, timeout=PHOTO_TIMEOUT_SECONDS) as response:
        data = response.read()
    frame = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
    if frame is None:
        raise RuntimeError(f"{url} lieferte kein JPEG-Bild")
    return correct_orientation(frame, flip_horizontal, flip_vertical, rotate)


def find_esp(address: str | None) -> str:
    """Sucht den ESP und liefert die Adresse seines Kamerastreams.

    Ohne Adresse werden die bekannten Namen und danach das eigene Netz des
    ESP probiert. Der Name wird einmal in eine IP aufgeloest, damit spaetere
    Fotos nicht jedes Mal neu suchen muessen.
    """
    if address and "://" in address:
        address = urllib.parse.urlsplit(address).hostname
    hosts = [address] if address else list(ESP_HOSTS)
    problems = []
    for host in hosts:
        print(f"Suche ESP unter {host} ...")
        try:
            ip = socket.getaddrinfo(host, ESP_STREAM_PORT, socket.AF_INET, socket.SOCK_STREAM)[0][4][0]
            with socket.create_connection((ip, ESP_STREAM_PORT), ESP_CONNECT_TIMEOUT_SECONDS):
                pass
        except OSError as error:
            problems.append(f"  {host}: {error}")
            continue
        print(f"ESP gefunden: {ip}" if ip == host else f"ESP gefunden: {host} = {ip}")
        return f"http://{ip}:{ESP_STREAM_PORT}/stream"
    raise RuntimeError(
        "ESP-Kamera nicht gefunden:\n"
        + "\n".join(problems)
        + "\nIst der ESP eingeschaltet und der Laptop im selben WLAN wie der ESP? "
        "Die IP des ESP steht beim Start im USB-Monitor (idf.py monitor), "
        "dann so starten: --esp <IP>"
    )
