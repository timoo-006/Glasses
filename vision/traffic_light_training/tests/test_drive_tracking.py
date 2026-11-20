"""Ampelart und Zuordnung im Fahrmodus ohne Kamera oder Modellgewichte pruefen."""

from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "traffic_light_demo"))
from ampelart import AmpelartClassifier
from drive_tracking import DriveSettings, DriveTracker
from traffic_light_detector import TrafficLightBox, analyse_mode_frame


class ArtTests(unittest.TestCase):
    def test_lamp_model_only_falls_back_when_the_crop_is_missing(self):
        v1, v2 = Mock(), Mock()
        v1.predict.return_value = [SimpleNamespace(names={0: "fahrzeug"},
                                                   probs=SimpleNamespace(top1=0, top1conf=.96))]
        v2.predict.return_value = [SimpleNamespace(names={0: "fussgaenger"},
                                                   probs=SimpleNamespace(top1=0, top1conf=.81))]
        with patch.object(AmpelartClassifier, "_load", side_effect=[v1, v2]):
            classifier = AmpelartClassifier(Path("v1.pt"), "cpu", Path("v2.pt"))
        frame = np.zeros((90, 90, 3), dtype=np.uint8)
        bounds = (20, 10, 40, 80)
        self.assertEqual(classifier.classify(frame, bounds), "fahrzeug")
        v1.predict.assert_called_once()
        v2.predict.assert_not_called()

        frame[20:30, 26:35] = (0, 255, 0)
        self.assertEqual(classifier.classify(frame, bounds), "fussgaenger")
        crop = np.asarray(v2.predict.call_args.args[0])
        self.assertEqual(crop.shape, (64, 64, 3))
        np.testing.assert_array_equal(crop[..., 0], crop[..., 1])
        v2.predict.return_value[0].probs.top1conf = .60
        self.assertEqual(classifier.classify(frame, bounds), "unklar")
        self.assertEqual(classifier.classify(frame, (26, 10, 35, 80)), "unklar")
        v1.predict.assert_called_once()
        self.assertEqual(v2.predict.call_count, 2)

    def test_drive_accepts_unknown_red_but_neither_unknown_green_nor_pedestrians(self):
        red = TrafficLightBox(80, (280, 180, 310, 260), "red")
        green = TrafficLightBox(90, (330, 180, 360, 260), "green")
        pedestrian = TrafficLightBox(95, (250, 180, 275, 260), "red")
        vehicle = Mock()
        vehicle.find_all.return_value = [red, green, pedestrian]
        classifier = Mock()
        classifier.classify.side_effect = ["unklar", "unklar", "fussgaenger"]
        frame = np.zeros((480, 640, 3), dtype=np.uint8)
        analysis = analyse_mode_frame(frame, Mock(), vehicle, classifier, "drive")
        self.assertEqual(analysis.drive_boxes, (red,))


class DriveTrackingTests(unittest.TestCase):
    own_red = TrafficLightBox(85, (300, 190, 330, 270), "red")
    side_green = TrafficLightBox(98, (380, 190, 410, 270), "green")
    own_green = TrafficLightBox(85, (301, 190, 331, 270), "green")

    def setUp(self):
        self.tracker = DriveTracker(DriveSettings())

    def select(self, boxes, now):
        return self.tracker.select(boxes, (640, 480), (115, 48, 525, 432), now)

    def lock_red(self):
        self.assertEqual(self.select([self.side_green, self.own_red], 0), (self.own_red, True))
        self.tracker.remember_if_confirmed(self.own_red, "UNBEKANNT", 0)
        self.assertEqual(self.tracker.phase, "SUCHEN")
        self.tracker.remember_if_confirmed(self.own_red, "ROT", 1.01)
        self.assertEqual(self.tracker.phase, "GEMERKT")

    def test_green_next_to_red_is_ignored_until_the_same_signal_changes(self):
        self.lock_red()
        self.assertEqual(self.select([self.side_green, self.own_red], 1.2), (self.own_red, False))
        self.assertEqual(self.select([self.side_green, self.own_green], 1.4), (self.own_green, False))
        self.assertEqual(self.tracker.confirmation_seconds(self.own_green, 1.0), 1.0)

    def test_loss_blocks_other_green_even_after_lost_timeout(self):
        self.lock_red()
        near_green = TrafficLightBox(98, (335, 190, 365, 270), "green")
        self.assertEqual(self.select([near_green], 1.2), (None, True))
        self.assertEqual(self.select([self.own_green], 1.4), (None, True))
        self.assertEqual(self.select([near_green], 2.2), (None, True))
        self.assertEqual(self.tracker.phase, "VERLOREN")
        self.assertEqual(self.select([self.side_green], 4.8), (None, True))
        self.assertEqual(self.select([self.side_green, self.own_red], 5), (self.own_red, True))

    def test_distance_match_keeps_color_and_ambiguous_matches_clear_selection(self):
        self.lock_red()
        moved_red = TrafficLightBox(85, (333, 190, 363, 270), "red")
        self.assertEqual(self.select([moved_red], 1.2), (moved_red, False))
        duplicate = TrafficLightBox(91, (331, 190, 361, 270), "green")
        self.assertEqual(self.select([moved_red, duplicate], 1.3), (None, True))

    def test_arriving_on_green_requires_one_center_candidate_and_longer_confirmation(self):
        far_green = TrafficLightBox(98, (435, 190, 465, 270), "green")
        self.assertEqual(self.select([far_green], 0), (None, True))
        self.assertEqual(self.select([self.own_green, self.side_green], .2), (None, True))
        self.assertEqual(self.select([self.own_green], .4), (self.own_green, True))
        self.assertEqual(self.tracker.confirmation_seconds(self.own_green, 1.0), 2.0)
        self.tracker.remember_if_confirmed(self.own_green, "GRUEN", 2.4)
        self.tracker.interrupt()
        self.assertEqual(self.select([self.side_green], 4), (None, True))
