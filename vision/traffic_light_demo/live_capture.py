"""Kamera und Auswertung im Hintergrund, ohne Warteschlange alter Bilder."""

from dataclasses import dataclass
import threading
import time
import urllib.request

import cv2
import numpy as np


class MjpegStream:
    """Begrenzt gepufferter JPEG-Leser; EOF und defekte Streams brechen ab."""

    def __init__(self, url):
        self._response = urllib.request.urlopen(url, timeout=2)
        self._buffer = bytearray()

    def isOpened(self):
        return self._response is not None

    def set(self, _property, _value):
        return False

    def read(self):
        while self._response is not None:
            # Vor erneutem Netzwerklesen bereits vollstaendige Bilder auswerten.
            start = self._buffer.find(b"\xff\xd8")
            end = self._buffer.find(b"\xff\xd9", start + 2) if start >= 0 else -1
            if start >= 0 and end >= 0:
                jpeg = bytes(self._buffer[start:end + 2])
                del self._buffer[:end + 2]
                frame = cv2.imdecode(np.frombuffer(jpeg, dtype=np.uint8), cv2.IMREAD_COLOR)
                if frame is not None:
                    return True, frame
                continue
            # read1 wartet nicht darauf, einen ganzen 4096-Byte-Block zu fuellen.
            read = getattr(self._response, "read1", self._response.read)
            chunk = read(4096)
            if not chunk:
                raise EOFError("Kamerastream beendet")
            self._buffer.extend(chunk)
            if len(self._buffer) > 2_000_000:
                raise ValueError("Kein gueltiges JPEG im Kamerastream")
        return False, None

    def release(self):
        if self._response is not None:
            self._response.close()
            self._response = None


@dataclass(frozen=True)
class Frame:
    sequence: int
    received_at: float
    image: np.ndarray
    connection: int = 0


class LatestFrameReader:
    """Ein Lese-Thread ersetzt den letzten Frame und verbindet bei Fehlern neu."""

    def __init__(self, open_source, retry_seconds=1.0):
        self._open_source = open_source
        self._retry_seconds = retry_seconds
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._latest = None
        self._status = "Verbinde Kamera"
        self._thread = threading.Thread(target=self._run, daemon=True, name="camera-reader")
        self._thread.start()

    def snapshot(self):
        with self._lock:
            return self._latest, self._status

    def _run(self):
        sequence = 0
        connection = 0
        while not self._stop.is_set():
            source = None
            try:
                source = self._open_source()
                connection += 1
                while not self._stop.is_set():
                    success, image = source.read()
                    if not success or image is None:
                        raise EOFError("Kein Kamerabild")
                    sequence += 1
                    frame = Frame(sequence, time.monotonic(), image, connection)
                    with self._lock:
                        self._latest = frame
                        self._status = "Kamera verbunden"
            except Exception:
                # Keine URL/Credentials oder endlose Fehlermeldungen ausgeben.
                with self._lock:
                    self._latest = None
                    self._status = "Kein Bild - verbinde erneut"
            finally:
                if source is not None:
                    try:
                        source.release()
                    except Exception:
                        pass
            self._stop.wait(self._retry_seconds)

    def close(self):
        self._stop.set()
        # Ein blockierter Treiber darf das Schliessen der Anzeige nicht verhindern.
        self._thread.join(timeout=2.5)


@dataclass(frozen=True)
class Prediction:
    frame: Frame
    value: object
    seconds: float


class LatestPrediction:
    """Ein Auswertungs-Thread; uebersprungene Frames werden nicht nachgeholt."""

    def __init__(self, reader, process, max_age):
        self._reader = reader
        self._process = process
        self._max_age = max_age
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._latest = None
        self._error = None
        self._thread = threading.Thread(target=self._run, daemon=True, name="camera-inference")
        self._thread.start()

    def snapshot(self):
        with self._lock:
            return self._latest, self._error

    def _run(self):
        last_sequence = 0
        while not self._stop.is_set():
            frame, _ = self._reader.snapshot()
            if (frame is None or frame.sequence == last_sequence
                    or time.monotonic() - frame.received_at > self._max_age):
                self._stop.wait(0.005)
                continue
            last_sequence = frame.sequence
            start = time.monotonic()
            try:
                value = self._process(frame.image)
                prediction = Prediction(frame, value, time.monotonic() - start)
                with self._lock:
                    self._latest = prediction
            except Exception as exc:
                with self._lock:
                    self._latest = None
                    self._error = f"Auswertung fehlgeschlagen ({type(exc).__name__})"
                return

    def close(self):
        self._stop.set()
        self._thread.join(timeout=0.2)


def fresh_prediction(frame, prediction, now, max_age):
    """Sowohl Empfang als auch ausgewertetes Bild muessen aktuell sein."""
    return (frame is not None and prediction is not None
            and frame.connection == prediction.frame.connection
            and 0 <= now - frame.received_at <= max_age
            and 0 <= now - prediction.frame.received_at <= max_age)
