"""Explicit class mapping for the two supported traffic-light state datasets."""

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
    supported = ({"red", "yellow", "green", "off"}, {"pedestrian_red", "pedestrian_green"})
    if set(names.values()) not in supported or len(set(names.values())) != len(names):
        raise ValueError(f"Unbekannte Zustandsklassen: {names}. Erwartet: pedestrian_red/green oder red/yellow/green/off.")
    return names
