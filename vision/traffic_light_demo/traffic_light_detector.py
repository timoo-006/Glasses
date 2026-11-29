"""Lokale Ampelerkennung mit Laptop-Kamera oder ESP32-Kamerastream.

Das Programm verarbeitet jedes Kamerabild nur im Arbeitsspeicher. Es nimmt
nichts auf und speichert keine Bilder. Mit --ocr wird auf Tastendruck (T)
zusaetzlich Text im Bild erkannt und vorgelesen (siehe text_reader.py).
"""

from __future__ import annotations

import argparse
import functools
import logging
import math
import os
import time
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, replace
from pathlib import Path

import cv2
import numpy as np

from state_model import PEDESTRIAN_CLASSES, STATE_COLORS, VEHICLE_CLASSES, TrafficLightBox, model_classes
from drive_tracking import DriveSettings, DriveTracker
from live_capture import LatestFrameReader, LatestPrediction, MjpegStream, fresh_prediction
from mode_controls import EspTouchReader, ModeControls, touch_status_url
from esp_helpers import OrientedSource, fetch_photo, find_esp, photo_url_for
# text_reader importiert die OCR-Pakete erst beim Laden; der Import ist auch
# ohne requirements-ocr.txt moeglich.
from text_reader import (
    DEFAULT_ENGINE,
    DEFAULT_LANGUAGES,
    OCR_ENGINES,
    TextReadAloud,
    ascii_for_display,
)


WINDOW_TITLE = "Lokale Ampelerkennung - Q zum Beenden"
SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_MODEL_PATH = SCRIPT_DIR / "models" / "yolo26n.pt"

# Ultralytics legt sonst Einstellungen im Windows-Benutzerprofil ab. Fuer
# dieses Projekt bleiben Modell und Einstellungen bewusst im Projektordner.
os.environ.setdefault("YOLO_CONFIG_DIR", str(SCRIPT_DIR / ".ultralytics"))
os.environ.setdefault("YOLO_OFFLINE", "true")


@dataclass
class Detection:
    color: str
    confidence: int
    center: tuple[int, int]
    radius: int
    kind: str = "RUNDE LAMPE"
    bounds: tuple[int, int, int, int] | None = None


@dataclass
class FrameAnalysis:
    image: np.ndarray
    traffic_light: TrafficLightBox | None
    detection: Detection | None
    conflict: TrafficLightBox | None = None
    rejected_kind: bool = False
    drive_boxes: tuple[TrafficLightBox, ...] | None = None


def state_detection(box: TrafficLightBox | None) -> Detection | None:
    """Use the trained class directly; never apply HSV in state mode."""
    if box is None:
        return None
    color = STATE_COLORS[box.label]
    if color == "UNBEKANNT":
        return None
    x1, y1, x2, y2 = box.bounds
    return Detection(color, box.confidence, ((x1+x2)//2, (y1+y2)//2),
                     max(1, min(x2-x1, y2-y1)//2), "MODELL", box.bounds)


COLOR_RULES = {
    "ROT": (
        ((0, 100, 70), (12, 255, 255)),
        ((165, 100, 70), (179, 255, 255)),
    ),
    "GELB": (((16, 100, 90), (38, 255, 255)),),
    "GRUEN": (((40, 70, 60), (95, 255, 255)),),
}

DRAW_COLORS = {
    "ROT": (0, 0, 255),
    "GELB": (0, 220, 255),
    "GRUEN": (0, 210, 0),
    "UNBEKANNT": (180, 180, 180),
}


def make_color_mask(hsv: np.ndarray, color: str) -> np.ndarray:
    """Erzeugt eine Schwarz-Weiss-Maske fuer den gewuenschten HSV-Farbbereich."""
    mask = np.zeros(hsv.shape[:2], dtype=np.uint8)
    for lower, upper in COLOR_RULES[color]:
        mask |= cv2.inRange(hsv, np.array(lower), np.array(upper))

    kernel = np.ones((5, 5), dtype=np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
    return cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)


def detection_region(frame: np.ndarray) -> tuple[int, int, int, int]:
    """Mittlerer Suchbereich; Randobjekte sollen keine Ampel ausloesen."""
    height, width = frame.shape[:2]
    margin_x = int(width * 0.18)
    margin_y = int(height * 0.10)
    return margin_x, margin_y, width - margin_x, height - margin_y


def color_contrast(
    hsv: np.ndarray, contour: np.ndarray, center: tuple[int, int], radius: int
) -> tuple[float, float]:
    """Vergleicht die Signalfarbe mit einem Ring direkt um die Lampe."""
    inside = np.zeros(hsv.shape[:2], dtype=np.uint8)
    cv2.drawContours(inside, [contour], -1, 255, -1)

    outer = np.zeros(hsv.shape[:2], dtype=np.uint8)
    cv2.circle(outer, center, max(radius + 5, int(radius * 1.65)), 255, -1)
    ring = cv2.subtract(outer, inside)

    inside_saturation = cv2.mean(hsv[:, :, 1], mask=inside)[0]
    ring_saturation = cv2.mean(hsv[:, :, 1], mask=ring)[0]
    inside_brightness = cv2.mean(hsv[:, :, 2], mask=inside)[0]
    ring_brightness = cv2.mean(hsv[:, :, 2], mask=ring)[0]
    return inside_saturation - ring_saturation, inside_brightness - ring_brightness


def find_best_colored_circle(
    frame: np.ndarray,
    search_region: tuple[int, int, int, int],
) -> Detection | None:
    """Sucht eine Signalfarbe ausschliesslich in einer erkannten Ampel."""
    blurred = cv2.GaussianBlur(frame, (7, 7), 0)
    hsv = cv2.cvtColor(blurred, cv2.COLOR_BGR2HSV)
    region_x1, region_y1, region_x2, region_y2 = search_region
    region_area = (region_x2 - region_x1) * (region_y2 - region_y1)
    region_mask = np.zeros(frame.shape[:2], dtype=np.uint8)
    region_mask[region_y1:region_y2, region_x1:region_x2] = 255
    best: tuple[float, Detection] | None = None

    for color in COLOR_RULES:
        mask = cv2.bitwise_and(make_color_mask(hsv, color), region_mask)
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        for contour in contours:
            area = cv2.contourArea(contour)
            if area < max(25, region_area * 0.001) or area > region_area * 0.40:
                continue

            perimeter = cv2.arcLength(contour, True)
            if perimeter <= 0:
                continue

            circularity = 4.0 * math.pi * area / (perimeter * perimeter)
            x, y, width, height = cv2.boundingRect(contour)
            aspect_ratio = width / max(height, 1)
            fill_ratio = area / max(width * height, 1)

            if circularity < 0.62 or not 0.70 <= aspect_ratio <= 1.30 or fill_ratio < 0.55:
                continue

            (center_x, center_y), radius = cv2.minEnclosingCircle(contour)
            center = (int(center_x), int(center_y))
            radius_int = max(4, int(radius))
            saturation_difference, brightness_difference = color_contrast(
                hsv, contour, center, radius_int
            )
            if saturation_difference < 22 and brightness_difference < 18:
                continue

            contrast_score = min(1.0, max(saturation_difference, brightness_difference) / 80.0)
            confidence = int(
                min(99, 20 + circularity * 40 + fill_ratio * 20 + contrast_score * 20)
            )
            score = area * (0.6 + circularity) * fill_ratio * (0.7 + contrast_score)
            detection = Detection(
                color=color,
                confidence=confidence,
                center=center,
                radius=radius_int,
            )

            if best is None or score > best[0]:
                best = (score, detection)

    return None if best is None else best[1]


def find_pedestrian_signal(
    frame: np.ndarray,
    search_region: tuple[int, int, int, int],
) -> Detection | None:
    """Sucht als Rueckfall eine rote oder gruene Fussgaenger-Silhouette."""
    blurred = cv2.GaussianBlur(frame, (5, 5), 0)
    hsv = cv2.cvtColor(blurred, cv2.COLOR_BGR2HSV)
    region_x1, region_y1, region_x2, region_y2 = search_region
    region_width = region_x2 - region_x1
    region_height = region_y2 - region_y1
    region_area = region_width * region_height
    if region_area <= 0:
        return None

    best: tuple[float, Detection] | None = None
    for color in ("ROT", "GRUEN"):
        mask = np.zeros(hsv.shape[:2], dtype=np.uint8)
        for lower, upper in COLOR_RULES[color]:
            mask |= cv2.inRange(hsv, np.array(lower), np.array(upper))

        crop = mask[region_y1:region_y2, region_x1:region_x2]
        kernel = np.ones((3, 3), dtype=np.uint8)
        crop = cv2.morphologyEx(crop, cv2.MORPH_OPEN, kernel)
        crop = cv2.morphologyEx(crop, cv2.MORPH_CLOSE, kernel)

        # Kopf und Koerper eines Symbols koennen getrennte Farbteile sein.
        # Kleine einzelne Reflexionen werden entfernt, die uebrigen Teile
        # werden gemeinsam als eine Silhouette bewertet.
        label_count, labels, stats, _ = cv2.connectedComponentsWithStats(crop)
        cleaned = np.zeros_like(crop)
        minimum_component_area = max(4, int(region_area * 0.0004))
        for label in range(1, label_count):
            component_area = int(stats[label, cv2.CC_STAT_AREA])
            if minimum_component_area <= component_area <= region_area * 0.18:
                cleaned[labels == label] = 255

        colored_area = cv2.countNonZero(cleaned)
        coverage = colored_area / region_area
        if not 0.003 <= coverage <= 0.22:
            continue

        points_y, points_x = np.where(cleaned > 0)
        if len(points_x) == 0:
            continue

        local_x1, local_x2 = int(points_x.min()), int(points_x.max()) + 1
        local_y1, local_y2 = int(points_y.min()), int(points_y.max()) + 1
        symbol_width = local_x2 - local_x1
        symbol_height = local_y2 - local_y1
        aspect_ratio = symbol_width / max(symbol_height, 1)
        fill_ratio = colored_area / max(symbol_width * symbol_height, 1)
        relative_height = symbol_height / region_height
        if (
            not 0.18 <= aspect_ratio <= 1.80
            or not 0.08 <= fill_ratio <= 0.65
            or not 0.08 <= relative_height <= 0.90
        ):
            continue

        full_mask = np.zeros(hsv.shape[:2], dtype=np.uint8)
        full_mask[region_y1:region_y2, region_x1:region_x2] = cleaned
        mean_saturation = cv2.mean(hsv[:, :, 1], mask=full_mask)[0]
        mean_brightness = cv2.mean(hsv[:, :, 2], mask=full_mask)[0]
        region_saturation = float(
            np.mean(hsv[region_y1:region_y2, region_x1:region_x2, 1])
        )
        if mean_saturation < region_saturation + 25 or mean_brightness < 75:
            continue

        absolute_bounds = (
            region_x1 + local_x1,
            region_y1 + local_y1,
            region_x1 + local_x2,
            region_y1 + local_y2,
        )
        center = (
            (absolute_bounds[0] + absolute_bounds[2]) // 2,
            (absolute_bounds[1] + absolute_bounds[3]) // 2,
        )
        shape_score = min(1.0, coverage / 0.035)
        contrast_score = min(1.0, (mean_saturation - region_saturation) / 100.0)
        confidence = int(min(94, 70 + shape_score * 12 + contrast_score * 12))
        score = colored_area * (0.7 + shape_score) * (0.7 + contrast_score)
        detection = Detection(
            color=color,
            confidence=confidence,
            center=center,
            radius=max(4, max(symbol_width, symbol_height) // 2),
            kind="FUSSGAENGER",
            bounds=absolute_bounds,
        )
        if best is None or score > best[0]:
            best = (score, detection)

    return None if best is None else best[1]


def find_signal_color(
    frame: np.ndarray,
    search_region: tuple[int, int, int, int],
) -> Detection | None:
    """Vergleicht runde Lampen und Fussgaengersymbole miteinander."""
    circle = find_best_colored_circle(frame, search_region)
    pedestrian = find_pedestrian_signal(frame, search_region)

    if pedestrian is None:
        return circle
    if circle is None:
        return pedestrian

    # Der Kopf eines Fussgaengers kann selbst wie eine kleine runde Lampe
    # aussehen. Eine plausible gesamte Silhouette darf diesen Kreis deshalb
    # auch dann ueberstimmen, wenn ihre Bewertung geringfuegig niedriger ist.
    if pedestrian.confidence >= 72 and pedestrian.confidence >= circle.confidence - 8:
        return pedestrian
    return circle


class YoloTrafficLightDetector:
    """Sucht Ampeln mit einem COCO- oder trainierten Zustandsmodell."""

    TRAFFIC_LIGHT_CLASS = 9

    def __init__(self, model_path: Path, confidence: float, mode: str = "coco-hsv",
                 device: str = "cpu", imgsz: int = 640) -> None:
        if not 0 < confidence <= 1:
            raise ValueError("Confidence muss groesser als 0 und hoechstens 1 sein.")
        if not model_path.is_file():
            raise FileNotFoundError(
                f"YOLO-Modell fehlt: {model_path}\n"
                "Das Modell muss einmal heruntergeladen werden."
            )

        Path(os.environ["YOLO_CONFIG_DIR"]).mkdir(parents=True, exist_ok=True)
        from ultralytics import YOLO

        self._model = YOLO(str(model_path))
        self._confidence = confidence
        self._classes = model_classes(self._model.names, mode)
        self._device = device
        self._imgsz = imgsz

    def warm_up(self) -> None:
        """Initialisiert das Modell vor dem Oeffnen der Kamera."""
        blank_frame = np.zeros((640, 640, 3), dtype=np.uint8)
        self._predict(blank_frame)

    def _predict(self, frame: np.ndarray):
        return self._model.predict(
            source=frame,
            classes=list(self._classes),
            conf=self._confidence,
            imgsz=self._imgsz,
            device=self._device,
            verbose=False,
        )[0]

    @property
    def class_labels(self) -> frozenset[str]:
        return frozenset(self._classes.values())

    def _scored_boxes(self, frame: np.ndarray) -> Iterator[tuple[float, TrafficLightBox]]:
        result = self._predict(frame)
        if result.boxes is None or len(result.boxes) == 0:
            return

        frame_height, frame_width = frame.shape[:2]
        coordinates = result.boxes.xyxy.cpu().numpy()
        confidences = result.boxes.conf.cpu().numpy()
        classes = result.boxes.cls.cpu().numpy()
        for coordinates_row, confidence, class_id in zip(coordinates, confidences, classes):
            if int(class_id) not in self._classes or confidence < self._confidence:
                continue
            x1, y1, x2, y2 = (int(value) for value in coordinates_row)
            x1 = max(0, min(frame_width - 1, x1))
            y1 = max(0, min(frame_height - 1, y1))
            x2 = max(x1 + 1, min(frame_width, x2))
            y2 = max(y1 + 1, min(frame_height, y2))
            box_area = (x2 - x1) * (y2 - y1)
            score = float(confidence) * math.sqrt(box_area)
            traffic_light = TrafficLightBox(
                confidence=int(round(float(confidence) * 100)),
                bounds=(x1, y1, x2, y2),
                label=self._classes[int(class_id)],
            )
            yield score, traffic_light

    def find_all(self, frame: np.ndarray) -> Iterator[TrafficLightBox]:
        """Auch Treffer ausserhalb des Suchrahmens fuer die Gegenprobe liefern."""
        for _, box in self._scored_boxes(frame):
            yield box

    def find_best(self, frame: np.ndarray,
                  accept: Callable[[TrafficLightBox], bool] | None = None) -> TrafficLightBox | None:
        """Waehlt die plausibelste Ampel innerhalb des mittleren Suchrahmens."""
        area_x1, area_y1, area_x2, area_y2 = detection_region(frame)
        best: tuple[float, TrafficLightBox] | None = None
        for score, traffic_light in self._scored_boxes(frame):
            x1, y1, x2, y2 = traffic_light.bounds
            center_x = (x1 + x2) // 2
            center_y = (y1 + y2) // 2
            if not (area_x1 <= center_x <= area_x2 and area_y1 <= center_y <= area_y2):
                continue
            if (best is None or score > best[0]) and (accept is None or accept(traffic_light)):
                best = (score, traffic_light)

        return None if best is None else best[1]


def find_signal_conflict(
    pedestrian: TrafficLightBox, vehicle_boxes: Iterable[TrafficLightBox]
) -> TrafficLightBox | None:
    """Findet eine Gegenfarbe, die mindestens die halbe kleinere Box ueberlappt."""
    opposing_labels = {"red", "yellow", "off"} if pedestrian.label == "pedestrian_green" else {"green"}
    x1, y1, x2, y2 = pedestrian.bounds
    pedestrian_area = (x2 - x1) * (y2 - y1)
    for vehicle in vehicle_boxes:
        if vehicle.label not in opposing_labels:
            continue
        vx1, vy1, vx2, vy2 = vehicle.bounds
        width = max(0, min(x2, vx2) - max(x1, vx1))
        height = max(0, min(y2, vy2) - max(y1, vy1))
        vehicle_area = (vx2 - vx1) * (vy2 - vy1)
        if 2 * width * height >= min(pedestrian_area, vehicle_area):
            return vehicle
    return None


def analyse_frame(
    frame: np.ndarray,
    detector: YoloTrafficLightDetector,
    mode: str,
    vehicle_detector: YoloTrafficLightDetector | None = None,
    accept_kind: Callable[[TrafficLightBox], bool] | None = None,
) -> FrameAnalysis:
    rejected_kind = False

    def accept(box):
        nonlocal rejected_kind
        if accept_kind(box):
            return True
        rejected_kind = True
        return False

    traffic_light = detector.find_best(frame, accept) if accept_kind else detector.find_best(frame)
    if traffic_light is None:
        return FrameAnalysis(frame, None, None, rejected_kind=rejected_kind)
    if vehicle_detector is not None:
        conflict = find_signal_conflict(traffic_light, vehicle_detector.find_all(frame))
        if conflict is not None:
            return FrameAnalysis(frame, traffic_light, None, conflict)
    detection = (state_detection(traffic_light) if mode == "state"
                 else find_signal_color(frame, traffic_light.bounds))
    return FrameAnalysis(frame, traffic_light, detection)


def analyse_mode_frame(frame, pedestrian_detector, vehicle_detector, classifier, mode):
    def accepts(box, expected):
        kind = classifier.classify(frame, box.bounds)
        return kind == expected or (kind == "unklar" and STATE_COLORS[box.label] == "ROT")

    if mode == "walk":
        return analyse_frame(frame, pedestrian_detector, "state", vehicle_detector,
                             lambda box: accepts(box, "fussgaenger"))

    candidates = tuple(box for box in vehicle_detector.find_all(frame) if accepts(box, "fahrzeug"))
    return FrameAnalysis(frame, None, None, drive_boxes=candidates)


class StableResult:
    """Bestaetigt einen Zustand erst nach einer stabilen Zeitspanne."""

    def __init__(
        self,
        color_confirmation_seconds: float = 1.0,
        unknown_confirmation_seconds: float = 0.3,
        min_confidence: int = 72,
        gap_tolerance_seconds: float = 0.2,
        min_frames: int = 5,
        max_observation_gap: float = 0.5,
    ) -> None:
        self.color_confirmation_seconds = color_confirmation_seconds
        self.unknown_confirmation_seconds = unknown_confirmation_seconds
        self.min_confidence = min_confidence
        self.gap_tolerance_seconds = gap_tolerance_seconds
        self.min_frames = min_frames
        self.max_observation_gap = max_observation_gap
        self.reset()

    def reset(self) -> None:
        """Bei fehlenden/frueheren Bildern keine Bestaetigung weiterverwenden."""
        self._confirmed_color = "UNBEKANNT"
        self._candidate_color: str | None = None
        self._candidate_since = 0.0
        self._confirmed_color_missing_since: float | None = None
        self._candidate_missing_since: float | None = None
        self._candidate_frames = 0
        self._last_update: float | None = None

    def update(self, detection: Detection | None, now: float | None = None) -> tuple[str, str, float]:
        """Gibt bestaetigte Farbe, aktuellen Kandidaten und Fortschritt zurueck."""
        accepted = detection is not None and detection.confidence >= self.min_confidence
        observed_color = detection.color if accepted else "UNBEKANNT"
        now = time.monotonic() if now is None else now
        if self._last_update is not None:
            if now <= self._last_update:
                return self.status(now)  # Doppelte Frames zaehlen nicht als Beleg.
            if now - self._last_update > self.max_observation_gap:
                self.reset()
        self._last_update = now

        # Kurze Erkennungsluecken tolerieren, Gegenfarben starten immer neu.
        if (self._candidate_missing_since is not None
                and now - self._candidate_missing_since > self.gap_tolerance_seconds):
            self._candidate_color = None
        if observed_color == "UNBEKANNT":
            if self._candidate_missing_since is None:
                self._candidate_missing_since = now
        else:
            if observed_color != self._candidate_color:
                self._candidate_color = observed_color
                self._candidate_since = now
                self._candidate_frames = 0
            self._candidate_missing_since = None
            self._candidate_frames += 1

        # Zuerst die alte Farbe entfernen, erst danach einen Kandidaten bestaetigen.
        if self._confirmed_color != "UNBEKANNT":
            if observed_color == self._confirmed_color:
                self._confirmed_color_missing_since = None
            else:
                if self._confirmed_color_missing_since is None:
                    self._confirmed_color_missing_since = now
                if now - self._confirmed_color_missing_since >= self.unknown_confirmation_seconds:
                    self._confirmed_color = "UNBEKANNT"
                    self._confirmed_color_missing_since = None
        if (
            self._candidate_color is not None
            and observed_color == self._candidate_color
            and now - self._candidate_since >= self.color_confirmation_seconds
            and self._candidate_frames >= self.min_frames
        ):
            self._confirmed_color = self._candidate_color
            self._confirmed_color_missing_since = None
        return self.status(now)

    def status(self, now: float) -> tuple[str, str, float]:
        if self._confirmed_color_missing_since is not None:
            unknown_elapsed = now - self._confirmed_color_missing_since
            candidate_color = "UNBEKANNT"
            progress = min(1.0, unknown_elapsed / self.unknown_confirmation_seconds)
        elif self._candidate_color is not None and self._candidate_color != self._confirmed_color:
            candidate_color = self._candidate_color
            progress = min(1.0, max(0, now - self._candidate_since) / self.color_confirmation_seconds,
                           self._candidate_frames / self.min_frames)
        else:
            candidate_color = self._confirmed_color
            progress = 1.0

        return self._confirmed_color, candidate_color, progress


class SerialResultSender:
    """Sendet Aenderungen und alle 0,5 s ein Lebenszeichen an den ESP."""

    def __init__(self, port: str | None) -> None:
        self._connection = None
        self._last_sent: str | None = None
        self._last_sent_at = float("-inf")
        if port:
            import serial

            self._connection = serial.Serial(port=None, baudrate=115200, timeout=0.1,
                                             write_timeout=0.1)
            self._connection.dtr = False
            self._connection.rts = False
            self._connection.port = port
            self._connection.open()
            time.sleep(1.5)
            print(f"Serielle Ausgabe aktiv: {port} mit 115200 Baud")

    def send_if_changed(self, color: str, force: bool = False) -> None:
        now = time.monotonic()
        if self._connection is None:
            return
        if not force and color == self._last_sent and now - self._last_sent_at < 0.5:
            return
        message = f"TRAFFIC_LIGHT:{color}\n"
        try:
            self._connection.write(message.encode("ascii"))
        except OSError:
            print("Serielle Verbindung unterbrochen; Ausgabe beendet.")
            self._connection.close()
            self._connection = None
            return
        if color != self._last_sent:
            print(message.strip())
        self._last_sent = color
        self._last_sent_at = now

    def close(self) -> None:
        if self._connection is not None:
            try:
                self.send_if_changed("UNBEKANNT", force=True)
            finally:
                if self._connection is not None:
                    self._connection.close()
                    self._connection = None


def draw_interface(
    frame: np.ndarray,
    traffic_light: TrafficLightBox | None,
    detection: Detection | None,
    stable_color: str,
    candidate_color: str,
    confirmation_progress: float,
    stabilizer: StableResult,
    conflict: TrafficLightBox | None = None,
    text: bool = True,
) -> None:
    """Zeichnet Rahmen und Erkennung ein. text=False laesst alle Beschriftungen
    weg, ausser der Konfidenz an der erkannten Ampel (Webapp-Livebild)."""
    x1, y1, x2, y2 = detection_region(frame)
    cv2.rectangle(frame, (x1, y1), (x2, y2), (210, 210, 210), 2)
    if text:
        cv2.putText(
            frame,
            "Ampellicht innerhalb dieses Rahmens halten",
            (x1 + 8, y1 + 26),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.58,
            (240, 240, 240),
            2,
        )

    if traffic_light:
        box_x1, box_y1, box_x2, box_y2 = traffic_light.bounds
        cv2.rectangle(frame, (box_x1, box_y1), (box_x2, box_y2), (255, 160, 40), 3)
        cv2.putText(
            frame,
            f"YOLO-Ampel {traffic_light.confidence}%",
            (box_x1, max(62, box_y1 - 8)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.65,
            (255, 160, 40),
            2,
        )
    elif text:
        cv2.putText(
            frame,
            "YOLO: keine Ampel",
            (20, 76),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.65,
            DRAW_COLORS["UNBEKANNT"],
            2,
        )

    if traffic_light and conflict is not None:
        x1, y1, x2, y2 = conflict.bounds
        cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 180, 255), 2)
        primary_color = STATE_COLORS[traffic_light.label]
        vehicle_color = "AUS" if conflict.label == "off" else STATE_COLORS[conflict.label]
        if text:
            cv2.putText(frame, f"Konflikt: Fussg. {primary_color} / Fahrzeug {vehicle_color}",
                        (20, 108), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 180, 255), 2)
    elif detection:
        color = DRAW_COLORS[detection.color]
        if detection.kind in ("FUSSGAENGER", "MODELL") and detection.bounds is not None:
            symbol_x1, symbol_y1, symbol_x2, symbol_y2 = detection.bounds
            cv2.rectangle(
                frame,
                (symbol_x1, symbol_y1),
                (symbol_x2, symbol_y2),
                color,
                3,
            )
            detection_label = "Modellzustand" if detection.kind == "MODELL" else "Fussgaenger"
        else:
            cv2.circle(frame, detection.center, detection.radius, color, 3)
            detection_label = "runde Lampe"
        if text:
            cv2.putText(
                frame,
                f"Pruefung {detection_label}: {detection.color} {detection.confidence}%",
                (20, 108),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.75,
                color,
                2,
            )

    if not text:
        return
    status_color = DRAW_COLORS[stable_color]
    cv2.rectangle(frame, (0, 0), (frame.shape[1], 46), (25, 25, 25), -1)
    cv2.putText(
        frame,
        f"AMPEL: {stable_color}",
        (16, 32),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.9,
        status_color,
        2,
    )
    if candidate_color != stable_color:
        confirmation_seconds = (stabilizer.unknown_confirmation_seconds if candidate_color == "UNBEKANNT"
                                else stabilizer.color_confirmation_seconds)
        cv2.putText(
            frame,
            f"Bestaetigung {candidate_color}: "
            f"{confirmation_progress * confirmation_seconds:.1f}/{confirmation_seconds:.1f} s",
            (20, 140),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.65,
            DRAW_COLORS[candidate_color],
            2,
        )
    cv2.putText(
        frame,
        "Lokale Auswertung - keine Aufnahme | Q: Beenden",
        (16, frame.shape[0] - 16),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.55,
        (255, 255, 255),
        2,
    )


def draw_text_reader(frame: np.ndarray, text_reader: TextReadAloud) -> None:
    """Zeigt Zustand und zuletzt erkannten Text der Vorlesefunktion an."""
    lines = [ascii_for_display(line.text) for line in text_reader.last_lines[:3]]
    if len(text_reader.last_lines) > 3:
        lines.append("...")
    rows = [ascii_for_display(text_reader.status)] + lines
    line_height = 26
    # Oberhalb der Statuszeile der Live-Auswertung bleiben.
    panel_bottom = frame.shape[0] - 70
    panel_top = panel_bottom - line_height * len(rows) - 10

    overlay = frame.copy()
    cv2.rectangle(overlay, (0, panel_top), (frame.shape[1], panel_bottom), (25, 25, 25), -1)
    cv2.addWeighted(overlay, 0.6, frame, 0.4, 0, dst=frame)
    for index, row in enumerate(rows):
        cv2.putText(
            frame,
            row[:90],
            (16, panel_top + 26 + index * line_height),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.6,
            (255, 230, 160) if index == 0 else (255, 255, 255),
            2 if index == 0 else 1,
        )


def open_camera(index: int, stream_url: str | None) -> cv2.VideoCapture | MjpegStream:
    if stream_url:
        camera = MjpegStream(stream_url)
        source_name = stream_url
    else:
        backend = cv2.CAP_DSHOW if os.name == "nt" else cv2.CAP_ANY
        camera = cv2.VideoCapture(index, backend)
        camera.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        source_name = f"Kamera {index}"
    camera.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    if not camera.isOpened():
        camera.release()
        raise RuntimeError(
            f"{source_name} konnte nicht geoeffnet werden. "
            "Pruefe die Adresse, das WLAN und ob der ESP-Stream aktiv ist."
        )
    return camera


def build_parser() -> argparse.ArgumentParser:
    """Gemeinsame Optionen fuer das Kamerafenster und die Webapp (web_server.py)."""
    parser = argparse.ArgumentParser(description="Lokale Ampelerkennung per Webcam")
    parser.add_argument("--camera", type=int, default=0, help="Kameraindex, normalerweise 0")
    parser.add_argument(
        "--esp",
        nargs="?",
        const="",
        metavar="ADRESSE",
        help="ESP-Kamera suchen und nutzen. Ohne Adresse werden iip-brille, "
        "ampel-esp.local und 192.168.4.1 probiert, sonst z. B. --esp 192.168.1.156",
    )
    parser.add_argument(
        "--stream",
        help="ESP32-MJPEG-Stream, zum Beispiel http://172.20.10.2:81/stream",
    )
    parser.add_argument("--port", help="Optionaler ESP-Port, zum Beispiel COM5")
    parser.add_argument(
        "--model",
        type=Path,
        default=DEFAULT_MODEL_PATH,
        help="Pfad zum lokal gespeicherten YOLO-Modell",
    )
    parser.add_argument(
        "--yolo-confidence",
        type=float,
        default=0.20,
        help="Minimale YOLO-Sicherheit zwischen 0 und 1 (Standard: 0.20)",
    )
    parser.add_argument("--no-mirror", action="store_true", help="Webcambild nicht spiegeln")
    parser.add_argument("--model-mode", choices=("coco-hsv", "state"), default="coco-hsv",
                        help="state: trainierte Farbklasse direkt verwenden, ohne HSV")
    parser.add_argument("--state-confidence", type=float, default=0.60,
                        help="Mindestkonfidenz des Zustandsmodells (Standard: 0.60)")
    parser.add_argument("--device", default="cpu", help="cpu oder z.B. 0 fuer NVIDIA-GPU")
    parser.add_argument("--imgsz", type=int, default=640, help="YOLO-Eingangsgroesse, z.B. 640 oder 960")
    parser.add_argument("--vehicle-model", type=Path,
                        help="Fahrzeugmodell als Gegenprobe zum Fussgaengermodell im state-Modus")
    parser.add_argument("--vehicle-imgsz", type=int, default=640,
                        help="YOLO-Eingangsgroesse fuer die Gegenprobe (Standard: 640)")
    parser.add_argument("--art-model", type=Path,
                        help="Art-Pruefer v1 fuer Walk/Drive (W/D) und Pause (P)")
    parser.add_argument("--art-model-v2", type=Path,
                        help="Art-Pruefer v2 fuer die leuchtende Lampe (v1 als Rueckfall)")
    parser.add_argument("--min-art-px", type=int, default=15)
    parser.add_argument("--art-confidence", type=float, default=0.70)
    parser.add_argument("--debug-art", action="store_true", help="Version, Klasse und Konfidenz im Terminal ausgeben")
    drive_defaults = DriveSettings()
    parser.add_argument("--drive-lost-s", type=float, default=drive_defaults.lost_seconds)
    parser.add_argument("--drive-arrive-green-s", type=float, default=drive_defaults.arrive_green_seconds)
    parser.add_argument("--drive-iou", type=float, default=drive_defaults.min_iou)
    parser.add_argument("--drive-distance-in-widths", type=float, default=drive_defaults.distance_in_widths)
    parser.add_argument("--drive-size-ratio", type=float, nargs=2, default=drive_defaults.size_ratio)
    parser.add_argument("--drive-center-fraction", type=float, default=drive_defaults.center_fraction)
    parser.add_argument("--esp-touch", action="store_true",
                        help="Walk/Drive und Pause ueber die Touchpads der Rev-A2-Firmware steuern")
    parser.add_argument("--frame-timeout", type=float, default=0.5,
                        help="Maximales Bildalter seit Empfang in Sekunden (Standard: 0.5)")
    parser.add_argument("--flip-stream", action="store_true",
                        help="ESP-Bild zurueckspiegeln, falls es seitenverkehrt ankommt")
    parser.add_argument("--flip-vertical", action="store_true",
                        help="ESP-Bild senkrecht spiegeln, falls es kopfueber ankommt "
                        "(zusammen mit --flip-stream: um 180 Grad drehen)")
    parser.add_argument("--rotate", type=int, choices=(0, 90, 180, 270), default=0,
                        help="ESP-Bild im Uhrzeigersinn drehen (vor dem Spiegeln). "
                        "Rev-A2-Brille: --rotate 90 --flip-stream")
    ocr = parser.add_argument_group("Texterkennung (optional, braucht requirements-ocr.txt)")
    ocr.add_argument("--ocr", action="store_true",
                     help="Texterkennung einschalten: T erkennt und liest vor, "
                     "R wiederholt, S stoppt")
    ocr.add_argument("--photo-url",
                     help="Adresse des ESP-Einzelfotos fuer die Texterkennung "
                     "(Standard: Stream-Adresse mit /capture auf Port 80)")
    ocr.add_argument("--no-photo", action="store_true",
                     help="Text aus dem Stream lesen statt aus einem hochaufgeloesten Foto")
    ocr.add_argument("--ocr-languages", default=",".join(DEFAULT_LANGUAGES),
                     help="Sprachen der Texterkennung, kommagetrennt (Standard: de,en)")
    ocr.add_argument("--ocr-engine", choices=OCR_ENGINES, default=DEFAULT_ENGINE,
                     help="Texterkennung: paddle oder easyocr (Standard: paddle)")
    ocr.add_argument("--voice", help="Stimme fuer das Vorlesen, z. B. Hedda oder Anna")
    return parser


def parse_arguments() -> argparse.Namespace:
    parser = build_parser()
    return validate_arguments(parser, parser.parse_args())


def validate_arguments(parser: argparse.ArgumentParser, args: argparse.Namespace) -> argparse.Namespace:
    if min(args.imgsz, args.vehicle_imgsz) < 32:
        parser.error("imgsz und vehicle-imgsz muessen mindestens 32 sein")
    if not math.isfinite(args.frame_timeout) or not 0 < args.frame_timeout <= 2:
        parser.error("frame-timeout muss groesser als 0 und hoechstens 2 sein")
    if args.vehicle_model and args.model_mode != "state":
        parser.error("--vehicle-model erfordert --model-mode state")
    if args.art_model and not args.vehicle_model:
        parser.error("--art-model erfordert --vehicle-model")
    if args.art_model_v2 and not args.art_model:
        parser.error("--art-model-v2 erfordert --art-model als Rueckfall")
    if args.min_art_px < 1 or not 0 < args.art_confidence <= 1:
        parser.error("min-art-px muss positiv sein und art-confidence zwischen 0 und 1 liegen")
    max_ratio = args.drive_size_ratio[1]
    if (not all(math.isfinite(value) and value > 0 for value in
                (args.drive_lost_s, args.drive_arrive_green_s, args.drive_distance_in_widths, max_ratio))
            or not 0 < args.drive_iou <= 1 or not 0 < args.drive_center_fraction <= .5
            or not 0 < args.drive_size_ratio[0] <= 1 <= max_ratio):
        parser.error("Ungueltige Parameter fuer die Ampelverfolgung im Fahrmodus")
    args.drive_settings = DriveSettings(args.drive_lost_s, args.drive_arrive_green_s, args.drive_iou,
                                       args.drive_distance_in_widths, tuple(args.drive_size_ratio),
                                       args.drive_center_fraction)
    if args.esp_touch:
        if not (args.stream or args.esp is not None) or not args.art_model:
            parser.error("--esp-touch erfordert --stream oder --esp sowie --art-model")
        if args.stream:
            try:
                touch_status_url(args.stream)
            except ValueError as exc:
                parser.error(str(exc))
    return args


def create_text_reader(args: argparse.Namespace, speaker=None) -> TextReadAloud:
    """speaker ersetzt die Sprachausgabe des Laptops, z. B. durch die Browser der Webapp."""
    languages = tuple(
        language.strip() for language in args.ocr_languages.split(",") if language.strip()
    )
    photo = None
    if args.stream and not args.no_photo:
        photo_url = args.photo_url or photo_url_for(args.stream)
        print(f"Texterkennung nutzt hochaufgeloeste Fotos: {photo_url}")
        photo = functools.partial(fetch_photo, photo_url, args.flip_stream, args.flip_vertical,
                                  args.rotate)
    if speaker is None:
        print("T: Text im Bild erkennen und vorlesen, R: wiederholen, S: Vorlesen stoppen.")
    return TextReadAloud(languages, voice=args.voice, region=detection_region,
                         engine=args.ocr_engine, photo=photo, speaker=speaker)


def merge_touch_controls(
    current: ModeControls | None,
    remote: ModeControls | None,
    seen_revision: int | None,
    required: bool,
) -> tuple[ModeControls | None, int | None]:
    """Verbindet den Touchpad-Status der Brille mit der Bedienung am Laptop.

    required=True (Kamerafenster mit --esp-touch): Nur die Brille bestimmt.
    Ohne aktuellen Status wird gewartet (None).

    required=False (Webapp): Wer zuletzt bedient hat, gilt. Ein neuer
    Touch-Zaehlerstand uebernimmt Modus und Pause der Brille; sonst bleibt die
    Auswahl aus der Webapp. Ohne Status laeuft die Erkennung weiter.

    Gibt den neuen Bedienzustand und den zuletzt gesehenen Zaehlerstand zurueck.
    """
    if required:
        return (current if remote == current else remote), seen_revision
    if remote is None or remote.revision == seen_revision:
        return current, seen_revision
    if current is not None and (remote.mode, remote.enabled) == (current.mode, current.enabled):
        # Gleicher Zustand: keine neue Bestaetigung anstossen.
        return current, remote.revision
    return remote, remote.revision


@dataclass
class EngineState:
    """Ergebnis eines Durchlaufs, fuer das Kamerafenster und die Webapp."""

    frame: np.ndarray
    stable_color: str
    candidate_color: str
    confirmation_progress: float
    status: str
    controls: ModeControls | None
    camera_ok: bool
    conflict: bool
    frame_age: float | None = None
    analysis_fps: float | None = None


class RecognitionEngine:
    """Kamera, Auswertung, Bestaetigung und Texterkennung ohne eigenes Fenster.

    main() zeigt die Ergebnisse im OpenCV-Fenster, web_server.py im Browser.
    start(), step(), die Bedienmethoden und close() laufen alle im selben
    Thread. Kamera, YOLO, Touch-Status und Texterkennung arbeiten selbst im
    Hintergrund.
    """

    def __init__(self, args: argparse.Namespace, speaker=None, touch_required: bool = True) -> None:
        self.args = args
        self._touch_required = touch_required
        # False: Livebild ohne Beschriftungen (Webapp zeigt Zustand selbst an).
        self.show_overlay_text = True
        self._flip = (getattr(args, "flip_stream", False), getattr(args, "flip_vertical", False),
                      getattr(args, "rotate", 0))
        if getattr(args, "esp", None) is not None and not args.stream:
            # Zuerst den ESP suchen: Fehlt er, merkt man das, ohne auf YOLO zu warten.
            try:
                args.stream = find_esp(args.esp or None)
            except RuntimeError as error:
                raise SystemExit(str(error)) from None
        if args.stream:
            print(f"ESP32-Stream: {args.stream}")
            print("Lokale Echtzeitverarbeitung auf dem Laptop, keine Speicherung.")
        else:
            print("Datenschutz: lokale Echtzeitverarbeitung, keine Speicherung.")
        print("Lade lokales YOLO-Modell ...")

        confidence = args.state_confidence if args.model_mode == "state" else args.yolo_confidence
        self.object_detector = YoloTrafficLightDetector(args.model, confidence, args.model_mode,
                                                        args.device, args.imgsz)
        self.vehicle_detector = None
        if args.vehicle_model:
            if self.object_detector.class_labels != PEDESTRIAN_CLASSES:
                raise ValueError("--model muss mit --vehicle-model ein Fussgaengermodell sein.")
            self.vehicle_detector = YoloTrafficLightDetector(args.vehicle_model, args.state_confidence,
                                                             "state", args.device, args.vehicle_imgsz)
            if self.vehicle_detector.class_labels != VEHICLE_CLASSES:
                raise ValueError("--vehicle-model braucht die Klassen red, yellow, green und off.")
            self.vehicle_detector.warm_up()
            print(f"Fahrzeugmodell als Gegenprobe bereit: {args.vehicle_model}")
        self.classifier = None
        if args.art_model:
            from ampelart import AmpelartClassifier

            if args.debug_art:
                art_logger = logging.getLogger("ampelart")
                art_logger.addHandler(logging.StreamHandler())
                art_logger.setLevel(logging.DEBUG)
            self.classifier = AmpelartClassifier(args.art_model, args.device, args.art_model_v2,
                                                 args.min_art_px, args.art_confidence)
            print("Walk/Drive per Brille (TP1/TP2/TP3)." if args.esp_touch
                  else "W: Walk | D: Drive | P: Erkennung pausieren/fortsetzen")
        self.object_detector.warm_up()
        print(f"YOLO bereit: {args.model}")

        self.serial_sender = SerialResultSender(args.port)
        # State detections have already passed the YOLO threshold. The old 72-point
        # heuristic score is only meaningful for the HSV/shape classifier.
        self.stabilizer = StableResult(min_confidence=0 if args.model_mode == "state" else 72,
                                       max_observation_gap=args.frame_timeout)
        self._normal_confirmation_seconds = self.stabilizer.color_confirmation_seconds
        self.drive_tracker = DriveTracker(args.drive_settings)
        self.reader = None
        self.predictor = None
        self.touch_reader = None
        self.touch_connected = False
        self._touch_revision: int | None = None
        self.controls = None if args.esp_touch and touch_required else ModeControls()
        self.text_reader = create_text_reader(args, speaker) if getattr(args, "ocr", False) else None
        self._last_controls = self.controls
        self._last_sequence = 0
        self._drive_box = None
        self._result = ("UNBEKANNT", "UNBEKANNT", 1.0)

    @property
    def modes_available(self) -> bool:
        """Walk/Drive gibt es nur mit Ampelart-Pruefer und Fahrzeugmodell."""
        return self.classifier is not None

    def _open_source(self):
        camera = open_camera(self.args.camera, self.args.stream)
        if self.args.stream and any(self._flip):
            camera = OrientedSource(camera, *self._flip)
        return camera

    def _process(self, frame):
        active_controls = self.controls
        if not self.args.stream and not self.args.no_mirror:
            frame = cv2.flip(frame, 1)
        if active_controls is None or not active_controls.enabled:
            return active_controls, FrameAnalysis(frame, None, None)
        if self.classifier is None:
            return active_controls, analyse_frame(frame, self.object_detector, self.args.model_mode,
                                                  self.vehicle_detector)

        analysis = analyse_mode_frame(frame, self.object_detector, self.vehicle_detector, self.classifier,
                                      active_controls.mode)
        return active_controls, analysis

    def start(self) -> None:
        self.serial_sender.send_if_changed("UNBEKANNT")
        if self.args.esp_touch:
            self.touch_reader = EspTouchReader(self.args.stream)
        self.reader = LatestFrameReader(self._open_source)
        self.predictor = LatestPrediction(self.reader, self._process, self.args.frame_timeout)

    def step(self) -> EngineState:
        """Ein Durchlauf: Zustand bestaetigen, Ausgang setzen, Bild beschriften."""
        args = self.args
        stabilizer, drive_tracker = self.stabilizer, self.drive_tracker
        latest, capture_status = self.reader.snapshot()
        prediction, error = self.predictor.snapshot()
        now = time.monotonic()
        if self.touch_reader is not None:
            remote_controls = self.touch_reader.snapshot(now)
            self.touch_connected = remote_controls is not None
            self.controls, self._touch_revision = merge_touch_controls(
                self.controls, remote_controls, self._touch_revision, self._touch_required)
        controls = self.controls
        stable_color, candidate_color, confirmation_progress = self._result
        drive_box = self._drive_box
        if controls is not self._last_controls:
            stabilizer.reset()
            stabilizer.color_confirmation_seconds = self._normal_confirmation_seconds
            drive_tracker.reset()
            drive_box = None
            stable_color, candidate_color, confirmation_progress = "UNBEKANNT", "UNBEKANNT", 1.0
            self._last_controls = controls
        fresh = fresh_prediction(latest, prediction, now, args.frame_timeout)
        analysis = None
        frame_age = analysis_fps = None
        if fresh and error is None and controls is not None and controls.enabled:
            source_controls, result = prediction.value
            if source_controls is controls:
                analysis = result
        if analysis is not None:
            frame = analysis.image.copy()
            traffic_light, detection, conflict = analysis.traffic_light, analysis.detection, analysis.conflict
            if prediction.frame.sequence != self._last_sequence:
                self._last_sequence = prediction.frame.sequence
                if conflict is not None or analysis.rejected_kind:
                    # Ein verworfener Treffer soll keinen alten Zustand erhalten.
                    stabilizer.reset()
                if analysis.drive_boxes is not None:
                    timestamp = prediction.frame.received_at
                    drive_box, restart = drive_tracker.select(
                        analysis.drive_boxes, (frame.shape[1], frame.shape[0]), detection_region(frame), timestamp)
                    detection = state_detection(drive_box)
                    if restart or detection is None or (stable_color == "GRUEN" and detection.color != "GRUEN"):
                        stabilizer.reset()
                    stabilizer.color_confirmation_seconds = drive_tracker.confirmation_seconds(
                        drive_box, self._normal_confirmation_seconds)
                stable_color, candidate_color, confirmation_progress = stabilizer.update(
                    detection, now=prediction.frame.received_at)
                if analysis.drive_boxes is not None:
                    drive_tracker.remember_if_confirmed(drive_box, stable_color, prediction.frame.received_at)
            frame_age = now - prediction.frame.received_at
            analysis_fps = 1 / max(prediction.seconds, .001)
            status = (f"Bildalter ab Empfang: {frame_age:.2f} s"
                      f" | Auswertung: {analysis_fps:.1f} Bilder/s")
            if analysis.drive_boxes is not None:
                traffic_light, detection = drive_box, state_detection(drive_box)
                status = f"{drive_tracker.phase} | {status}"
            if analysis.rejected_kind:
                status = "Ampelart passt nicht zum Modus oder ist unklar"
        else:
            stabilizer.reset()
            drive_tracker.interrupt()
            drive_box = None
            stable_color, candidate_color, confirmation_progress = "UNBEKANNT", "UNBEKANNT", 1.0
            traffic_light = detection = conflict = None
            # Ein eingefrorenes Kamerabild nicht weiter als Livebild darstellen.
            frame = np.zeros((720, 1280, 3), dtype=np.uint8)
            if controls is None:
                status = "Warte auf Touchpad-Status der Brille"
            elif not controls.enabled:
                status = "Erkennung pausiert"
            elif error:
                status = error
            elif latest is None or now - latest.received_at > args.frame_timeout:
                status = "Kein aktuelles Bild | " + capture_status
            else:
                status = "Warte auf aktuelle Auswertung"
        self._result = (stable_color, candidate_color, confirmation_progress)
        self._drive_box = drive_box
        self.serial_sender.send_if_changed(stable_color)
        draw_interface(
            frame,
            traffic_light,
            detection,
            stable_color,
            candidate_color,
            confirmation_progress,
            stabilizer,
            conflict,
            text=self.show_overlay_text,
        )
        if self.show_overlay_text and controls is not None and (
                self.classifier is not None or not controls.enabled):
            label = controls.mode.capitalize() + (" / Pause" if not controls.enabled else "")
            cv2.putText(frame, label, (max(260, frame.shape[1] - 165), 32),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.75, (230, 230, 230), 2)
        if self.show_overlay_text:
            cv2.putText(frame, status, (20, frame.shape[0] - 48), cv2.FONT_HERSHEY_SIMPLEX,
                        0.55, (230, 230, 230), 2)
        camera_ok = latest is not None and now - latest.received_at <= args.frame_timeout
        if self.text_reader is not None:
            # OCR braucht das ungespiegelte Rohbild ohne eingezeichnete Rahmen.
            if camera_ok:
                self.text_reader.offer_frame(latest.image)
            if self.show_overlay_text:
                draw_text_reader(frame, self.text_reader)
        return EngineState(frame, stable_color, candidate_color, confirmation_progress, status,
                           controls, camera_ok, conflict is not None, frame_age, analysis_fps)

    def handle_key(self, key: int) -> None:
        """Tastatur im Kamerafenster: W/D/P und T/R/S."""
        if self.classifier is not None and self.touch_reader is None:
            self.controls = self.controls.with_key(key)
        if self.text_reader is not None:
            if key in (ord("t"), ord("T")):
                self.request_text()
            elif key in (ord("r"), ord("R")):
                self.repeat_text()
            elif key in (ord("s"), ord("S")):
                self.stop_text()

    def request_text(self) -> bool:
        if self.text_reader is None:
            return False
        if not self.text_reader.request():
            print(f"Texterkennung gerade nicht moeglich: {self.text_reader.status}")
            return False
        return True

    def repeat_text(self) -> None:
        if self.text_reader is not None:
            self.text_reader.repeat()

    def stop_text(self) -> None:
        if self.text_reader is not None:
            self.text_reader.stop_speaking()

    def set_mode(self, mode: str) -> bool:
        """Walk oder Drive aus der Webapp; die Touchpads koennen danach wieder umschalten."""
        if mode not in ("walk", "drive") or not self.modes_available or self.controls is None:
            return False
        if self.controls.mode != mode:
            self.controls = replace(self.controls, mode=mode)
        return True

    def set_enabled(self, enabled: bool) -> bool:
        """Erkennung aus der Webapp pausieren (False) oder fortsetzen (True)."""
        if self.controls is None:
            return False
        if self.controls.enabled != enabled:
            self.controls = replace(self.controls, enabled=enabled)
        return True

    def release_output(self) -> None:
        """Ausgang sofort zuruecksetzen, bevor auf Hintergrund-Threads gewartet wird."""
        self.serial_sender.close()

    def close(self) -> None:
        self.release_output()
        if self.text_reader is not None:
            self.text_reader.close()
        if self.predictor is not None:
            self.predictor.close()
        if self.reader is not None:
            self.reader.close()
        if self.touch_reader is not None:
            self.touch_reader.close()


def main() -> None:
    args = parse_arguments()
    engine = RecognitionEngine(args)
    print("Zum sicheren Beenden im Kamerafenster Q oder Esc druecken.")
    try:
        engine.start()
        cv2.namedWindow(WINDOW_TITLE, cv2.WINDOW_NORMAL)
        while True:
            state = engine.step()
            cv2.imshow(WINDOW_TITLE, state.frame)
            key = cv2.waitKey(20) & 0xFF
            if key in (ord("q"), ord("Q"), 27) or cv2.getWindowProperty(WINDOW_TITLE, cv2.WND_PROP_VISIBLE) < 1:
                break
            engine.handle_key(key)
    finally:
        engine.release_output()
        cv2.destroyAllWindows()
        engine.close()
        print("Programm beendet.")


if __name__ == "__main__":
    main()
