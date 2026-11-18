"""Verfolgt einen Fahrzeugampel-Kandidaten anhand seiner Position im Bild."""

from dataclasses import dataclass
import math

from state_model import TrafficLightBox


@dataclass(frozen=True)
class DriveSettings:
    # Startwerte fuer den Versuch, an Brillenbildern noch nicht gemessen.
    lost_seconds: float = 1.0
    arrive_green_seconds: float = 2.0
    min_iou: float = 0.3
    distance_in_widths: float = 1.5
    size_ratio: tuple[float, float] = (0.5, 2.0)
    center_fraction: float = 0.15


def center(box: TrafficLightBox) -> tuple[float, float]:
    x1, y1, x2, y2 = box.bounds
    return (x1 + x2) / 2, (y1 + y2) / 2


def iou(a: TrafficLightBox, b: TrafficLightBox) -> float:
    x1, y1, x2, y2 = a.bounds
    bx1, by1, bx2, by2 = b.bounds
    intersection = max(0, min(x2, bx2) - max(x1, bx1)) * max(0, min(y2, by2) - max(y1, by1))
    union = (x2 - x1) * (y2 - y1) + (bx2 - bx1) * (by2 - by1) - intersection
    return intersection / union if union else 0.0


class DriveTracker:
    def __init__(self, settings: DriveSettings):
        self.settings = settings
        self.reset()

    def reset(self):
        self._pending: TrafficLightBox | None = None
        self._remembered: TrafficLightBox | None = None
        self._last_seen: float | None = None
        self._missing = False
        self._arrive_green = True

    @property
    def phase(self):
        if self._remembered is not None:
            return "GEMERKT"
        return "SUCHEN" if self._arrive_green or self._pending is not None else "VERLOREN"

    def interrupt(self):
        """Beendet bei Bildausfall die Verfolgung und verlangt danach wieder Rot."""
        if self._remembered is not None:
            self._arrive_green = False
        self._pending = self._remembered = None
        self._last_seen = None
        self._missing = False

    def _match(self, previous, boxes, allow_distance):
        overlapping = [box for box in boxes if iou(previous, box) >= self.settings.min_iou]
        if overlapping:
            return overlapping[0] if len(overlapping) == 1 else None
        if not allow_distance:
            return None
        width = previous.bounds[2] - previous.bounds[0]
        low, high = self.settings.size_ratio
        nearby = [box for box in boxes
                  if low * width <= box.bounds[2] - box.bounds[0] <= high * width
                  and math.dist(center(previous), center(box)) < self.settings.distance_in_widths * width]
        # Ein Farbwechsel braucht Ueberlappung. Ein Nachbarsignal allein darf ihn nicht ausloesen.
        if len(nearby) == 1 and nearby[0].label == previous.label:
            return nearby[0]
        return None

    def select(self, boxes, frame_size, region, now):
        """Liefert den aktuellen Treffer und ob die Farbbestaetigung neu beginnen muss."""
        if self._remembered is not None:
            if now - self._last_seen >= self.settings.lost_seconds:
                self.interrupt()
                return None, True
            match = self._match(self._remembered, boxes, allow_distance=not self._missing)
            if self._missing and match is not None and match.label != self._remembered.label:
                match = None
            self._missing = match is None
            if match is None:
                return None, True
            self._remembered, self._last_seen = match, now
            return match, False

        width, height = frame_size
        min_x, min_y, max_x, max_y = region
        red_candidates = []
        green_candidates = []
        for box in boxes:
            x, y = center(box)
            if not (min_x <= x <= max_x and min_y <= y <= max_y):
                continue
            if box.label == "red":
                distance = math.hypot(x / width - .5, y / height - .5)
                red_candidates.append((distance, -box.confidence, box))
            elif (box.label == "green" and self._arrive_green
                  and abs(x / width - .5) <= self.settings.center_fraction):
                green_candidates.append(box)
        closest_red = min(red_candidates, key=lambda candidate: candidate[:2], default=None)
        selected = closest_red[2] if closest_red is not None else None
        if selected is None and len(green_candidates) == 1:
            selected = green_candidates[0]
        restart = (selected is None or self._pending is None
                   or self._match(self._pending, boxes, allow_distance=True) is not selected)
        self._pending = selected
        return selected, restart

    def confirmation_seconds(self, box, normal_seconds):
        if self._remembered is None and box is not None and box.label == "green":
            return self.settings.arrive_green_seconds
        return normal_seconds

    def remember_if_confirmed(self, box, confirmed, now):
        if self._remembered is None and box is not None:
            expected = {"red": "ROT", "green": "GRUEN"}.get(box.label)
            if expected is not None and expected == confirmed:
                self._remembered, self._last_seen = box, now
                self._pending = None
                self._arrive_green = False
