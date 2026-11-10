"""Lokale Ampelerkennung mit Laptop-Kamera oder ESP32-Kamerastream.

Das Programm verarbeitet jedes Kamerabild nur im Arbeitsspeicher. Es nimmt
nichts auf und speichert keine Bilder.
"""

from __future__ import annotations

import argparse
import math
import os
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np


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
class TrafficLightBox:
    confidence: int
    bounds: tuple[int, int, int, int]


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
    """Sucht mit einem lokal gespeicherten COCO-Modell echte Ampelobjekte."""

    TRAFFIC_LIGHT_CLASS = 9

    def __init__(self, model_path: Path, confidence: float) -> None:
        if not model_path.is_file():
            raise FileNotFoundError(
                f"YOLO-Modell fehlt: {model_path}\n"
                "Das Modell muss einmal heruntergeladen werden."
            )

        from ultralytics import YOLO

        self._model = YOLO(str(model_path))
        self._confidence = confidence

    def warm_up(self) -> None:
        """Initialisiert das Modell vor dem Oeffnen der Kamera."""
        blank_frame = np.zeros((640, 640, 3), dtype=np.uint8)
        self._predict(blank_frame)

    def _predict(self, frame: np.ndarray):
        return self._model.predict(
            source=frame,
            classes=[self.TRAFFIC_LIGHT_CLASS],
            conf=self._confidence,
            imgsz=640,
            device="cpu",
            verbose=False,
        )[0]

    def find_best(self, frame: np.ndarray) -> TrafficLightBox | None:
        """Waehlt die plausibelste Ampel innerhalb des mittleren Suchrahmens."""
        result = self._predict(frame)
        if result.boxes is None or len(result.boxes) == 0:
            return None

        frame_height, frame_width = frame.shape[:2]
        area_x1, area_y1, area_x2, area_y2 = detection_region(frame)
        best: tuple[float, TrafficLightBox] | None = None

        coordinates = result.boxes.xyxy.cpu().numpy()
        confidences = result.boxes.conf.cpu().numpy()
        for coordinates_row, confidence in zip(coordinates, confidences):
            x1, y1, x2, y2 = (int(value) for value in coordinates_row)
            x1 = max(0, min(frame_width - 1, x1))
            y1 = max(0, min(frame_height - 1, y1))
            x2 = max(x1 + 1, min(frame_width, x2))
            y2 = max(y1 + 1, min(frame_height, y2))
            center_x = (x1 + x2) // 2
            center_y = (y1 + y2) // 2
            if not (area_x1 <= center_x <= area_x2 and area_y1 <= center_y <= area_y2):
                continue

            box_area = (x2 - x1) * (y2 - y1)
            score = float(confidence) * math.sqrt(box_area)
            traffic_light = TrafficLightBox(
                confidence=int(round(float(confidence) * 100)),
                bounds=(x1, y1, x2, y2),
            )
            if best is None or score > best[0]:
                best = (score, traffic_light)

        return None if best is None else best[1]


class StableResult:
    """Bestaetigt einen Zustand erst nach einer stabilen Zeitspanne."""

    def __init__(
        self,
        color_confirmation_seconds: float = 1.0,
        unknown_confirmation_seconds: float = 0.3,
    ) -> None:
        self.color_confirmation_seconds = color_confirmation_seconds
        self.unknown_confirmation_seconds = unknown_confirmation_seconds
        self._confirmed_color = "UNBEKANNT"
        self._candidate_color: str | None = None
        self._candidate_since = 0.0
        self._confirmed_color_missing_since: float | None = None

    def update(self, detection: Detection | None) -> tuple[str, str, float]:
        """Gibt bestaetigte Farbe, aktuellen Kandidaten und Fortschritt zurueck."""
        accepted = detection is not None and detection.confidence >= 72
        observed_color = detection.color if accepted else "UNBEKANNT"
        now = time.monotonic()

        # Eine echte Farbe muss eine volle Sekunde ohne Farbwechsel bestehen.
        if observed_color == "UNBEKANNT":
            self._candidate_color = None
        elif observed_color != self._candidate_color:
            self._candidate_color = observed_color
            self._candidate_since = now

        color_elapsed = now - self._candidate_since
        if (
            self._candidate_color is not None
            and color_elapsed >= self.color_confirmation_seconds
        ):
            self._confirmed_color = self._candidate_color
            self._confirmed_color_missing_since = None

        # Ist die zuletzt bestaetigte Farbe nicht mehr da, geht der Zustand
        # schneller auf UNBEKANNT. Andere kurze Fehlfarben halten das nicht auf.
        if self._confirmed_color != "UNBEKANNT":
            if observed_color == self._confirmed_color:
                self._confirmed_color_missing_since = None
            else:
                if self._confirmed_color_missing_since is None:
                    self._confirmed_color_missing_since = now
                unknown_elapsed = now - self._confirmed_color_missing_since
                if unknown_elapsed >= self.unknown_confirmation_seconds:
                    self._confirmed_color = "UNBEKANNT"
                    self._confirmed_color_missing_since = None

        if self._confirmed_color_missing_since is not None:
            unknown_elapsed = now - self._confirmed_color_missing_since
            candidate_color = "UNBEKANNT"
            progress = min(1.0, unknown_elapsed / self.unknown_confirmation_seconds)
        elif self._candidate_color is not None and self._candidate_color != self._confirmed_color:
            candidate_color = self._candidate_color
            progress = min(1.0, color_elapsed / self.color_confirmation_seconds)
        else:
            candidate_color = self._confirmed_color
            progress = 1.0

        return self._confirmed_color, candidate_color, progress


class SerialResultSender:
    """Sendet Zustandswechsel optional als Textzeile an einen ESP."""

    def __init__(self, port: str | None) -> None:
        self._connection = None
        self._last_sent: str | None = None
        if port:
            import serial

            self._connection = serial.Serial(port=None, baudrate=115200, timeout=0.1)
            self._connection.dtr = False
            self._connection.rts = False
            self._connection.port = port
            self._connection.open()
            time.sleep(1.5)
            print(f"Serielle Ausgabe aktiv: {port} mit 115200 Baud")

    def send_if_changed(self, color: str) -> None:
        if self._connection is None or color == self._last_sent:
            return
        message = f"TRAFFIC_LIGHT:{color}\n"
        self._connection.write(message.encode("ascii"))
        self._connection.flush()
        self._last_sent = color
        print(message.strip())

    def close(self) -> None:
        if self._connection is not None:
            self._connection.close()


class MjpegStream:
    """Liest einzelne JPEG-Bilder robust aus einem ESP32-MJPEG-Stream."""

    def __init__(self, url: str) -> None:
        self._response = urllib.request.urlopen(url, timeout=5)
        self._buffer = bytearray()

    def isOpened(self) -> bool:
        return self._response is not None

    def set(self, _property: int, _value: float) -> bool:
        return False

    def read(self) -> tuple[bool, np.ndarray | None]:
        while self._response is not None:
            self._buffer.extend(self._response.read(4096))
            start = self._buffer.find(b"\xff\xd8")
            end = self._buffer.find(b"\xff\xd9", start + 2) if start >= 0 else -1
            if start >= 0 and end >= 0:
                jpeg = bytes(self._buffer[start : end + 2])
                del self._buffer[: end + 2]
                frame = cv2.imdecode(np.frombuffer(jpeg, dtype=np.uint8), cv2.IMREAD_COLOR)
                if frame is not None:
                    return True, frame
            elif len(self._buffer) > 2_000_000:
                del self._buffer[:-2]
        return False, None

    def release(self) -> None:
        if self._response is not None:
            self._response.close()
            self._response = None


def draw_interface(
    frame: np.ndarray,
    traffic_light: TrafficLightBox | None,
    detection: Detection | None,
    stable_color: str,
    candidate_color: str,
    confirmation_progress: float,
) -> None:
    x1, y1, x2, y2 = detection_region(frame)
    cv2.rectangle(frame, (x1, y1), (x2, y2), (210, 210, 210), 2)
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
    else:
        cv2.putText(
            frame,
            "YOLO: keine Ampel",
            (20, 76),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.65,
            DRAW_COLORS["UNBEKANNT"],
            2,
        )

    if detection:
        color = DRAW_COLORS[detection.color]
        if detection.kind == "FUSSGAENGER" and detection.bounds is not None:
            symbol_x1, symbol_y1, symbol_x2, symbol_y2 = detection.bounds
            cv2.rectangle(
                frame,
                (symbol_x1, symbol_y1),
                (symbol_x2, symbol_y2),
                color,
                3,
            )
            detection_label = "Fussgaenger"
        else:
            cv2.circle(frame, detection.center, detection.radius, color, 3)
            detection_label = "runde Lampe"
        cv2.putText(
            frame,
            f"Pruefung {detection_label}: {detection.color} {detection.confidence}%",
            (20, 108),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.75,
            color,
            2,
        )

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
        confirmation_seconds = 0.3 if candidate_color == "UNBEKANNT" else 1.0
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


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Lokale Ampelerkennung per Webcam")
    parser.add_argument("--camera", type=int, default=0, help="Kameraindex, normalerweise 0")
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
    return parser.parse_args()


def main() -> None:
    args = parse_arguments()
    if args.stream:
        print(f"ESP32-Stream: {args.stream}")
        print("Lokale Echtzeitverarbeitung auf dem Laptop, keine Speicherung.")
    else:
        print("Datenschutz: lokale Echtzeitverarbeitung, keine Speicherung.")
    print("Zum sicheren Beenden im Kamerafenster Q oder Esc druecken.")
    print("Lade lokales YOLO-Modell ...")

    object_detector = YoloTrafficLightDetector(args.model, args.yolo_confidence)
    object_detector.warm_up()
    print(f"YOLO bereit: {args.model}")

    camera = open_camera(args.camera, args.stream)
    serial_sender = SerialResultSender(args.port)
    stabilizer = StableResult()

    try:
        while True:
            success, frame = camera.read()
            if not success:
                raise RuntimeError("Von der Kamera kam kein Bild.")
            if not args.stream and not args.no_mirror:
                frame = cv2.flip(frame, 1)

            traffic_light = object_detector.find_best(frame)
            detection = (
                find_signal_color(frame, traffic_light.bounds)
                if traffic_light is not None
                else None
            )
            stable_color, candidate_color, confirmation_progress = stabilizer.update(detection)
            serial_sender.send_if_changed(stable_color)
            draw_interface(
                frame,
                traffic_light,
                detection,
                stable_color,
                candidate_color,
                confirmation_progress,
            )

            cv2.imshow(WINDOW_TITLE, frame)
            key = cv2.waitKey(1) & 0xFF
            if key in (ord("q"), ord("Q"), 27):
                break
    finally:
        camera.release()
        serial_sender.close()
        cv2.destroyAllWindows()
        print("Kamera freigegeben. Programm beendet.")


if __name__ == "__main__":
    main()
