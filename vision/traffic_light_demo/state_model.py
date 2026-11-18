"""Explicit class mapping for the two supported traffic-light state datasets."""

from dataclasses import dataclass


@dataclass(frozen=True)
class TrafficLightBox:
    confidence: int
    bounds: tuple[int, int, int, int]
    label: str = "traffic light"


PEDESTRIAN_CLASSES = frozenset({"pedestrian_red", "pedestrian_green"})
VEHICLE_CLASSES = frozenset({"red", "yellow", "green", "off"})

STATE_COLORS = {
    "red": "ROT", "yellow": "GELB", "green": "GRUEN", "off": "UNBEKANNT",
    "pedestrian_red": "ROT", "pedestrian_green": "GRUEN",
}


def model_classes(names, mode):
    """Validate the checkpoint, mapping by name rather than assuming class IDs."""
    names = dict(enumerate(names)) if isinstance(names, list) else dict(names)
    if mode == "coco-hsv":
        if names.get(9) != "traffic light":
            raise ValueError("COCO-Modell mit Klasse 9 'traffic light' erwartet. Fuer trainierte Zustandsmodelle --model-mode state verwenden.")
        return {9: "traffic light"}
    if mode != "state":
        raise ValueError(f"Unknown model mode: {mode}")
    supported = (VEHICLE_CLASSES, PEDESTRIAN_CLASSES)
    if set(names.values()) not in supported or len(set(names.values())) != len(names):
        raise ValueError(f"Unbekannte Zustandsklassen: {names}. Erwartet: pedestrian_red/green oder red/yellow/green/off.")
    return names
