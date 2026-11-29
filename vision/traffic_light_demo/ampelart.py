"""Prueft die Ampelart anhand eines Ausschnitts des Kamerabilds."""

import logging

import cv2
from PIL import Image

from art_crops import CROP_PX, crop_lamp, crop_light


class AmpelartClassifier:
    def __init__(self, path, device, lamp_model=None, min_width=15, min_confidence=0.70):
        self._whole = self._load(path)
        self._lamp = self._load(lamp_model) if lamp_model is not None else None
        self._device = device
        self._min_width = min_width
        self._min_confidence = min_confidence

    @staticmethod
    def _load(path):
        if not path.is_file():
            raise FileNotFoundError(f"Ampelart-Modell fehlt: {path}")
        from ultralytics import YOLO

        model = YOLO(str(path))
        if model.task != "classify" or set(model.names.values()) != {"fussgaenger", "fahrzeug"}:
            raise ValueError(f"Ampelart-Modell braucht die Klassen fussgaenger und fahrzeug: {path}")
        return model

    def classify(self, frame, bounds):
        if bounds[2] - bounds[0] < self._min_width:
            return "unklar"
        image = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        crop = crop_lamp(image, *bounds) if self._lamp is not None else None
        if crop is None:
            model, version = self._whole, "v1"
            crop = crop_light(image, *bounds)
        else:
            model, version = self._lamp, "v2"
        result = model.predict(crop, imgsz=CROP_PX, device=self._device, verbose=False)[0]
        label = result.names[int(result.probs.top1)]
        confidence = float(result.probs.top1conf)
        logging.getLogger(__name__).debug("%s %s %s %.3f", version, bounds, label, confidence)
        return label if confidence >= self._min_confidence else "unklar"
