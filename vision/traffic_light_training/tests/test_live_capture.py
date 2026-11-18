"""Streamausfaelle, Zeitfilter und Ausgabe ohne Kamera/ESP pruefen."""
from pathlib import Path
import sys
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "traffic_light_demo"))
import traffic_light_detector as demo
from live_capture import Frame, Prediction, LatestFrameReader, LatestPrediction, MjpegStream, fresh_prediction
from mode_controls import ModeControls, controls_from_status, touch_status_url


def detection(color):
    return demo.Detection(color, 90, (10, 10), 5)


def wait_for(predicate):
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(.005)
    raise AssertionError("Hintergrund-Thread hat das erwartete Ergebnis nicht geliefert")


class StabilityTests(unittest.TestCase):
    def test_short_missing_detection_keeps_candidate_but_countercolor_resets(self):
        state = demo.StableResult()
        for t, color in ((0, "GRUEN"), (.2, "GRUEN"), (.4, None), (.5, "GRUEN"),
                         (.7, "GRUEN"), (.9, "GRUEN")):
            self.assertEqual(state.update(detection(color) if color else None, t)[0], "UNBEKANNT")
        self.assertEqual(state.update(detection("GRUEN"), 1.01)[0], "GRUEN")
        state.reset()
        for t in (0, .2, .4, .6, .8):
            state.update(detection("GRUEN"), t)
        state.update(detection("ROT"), .9)
        self.assertEqual(state.update(detection("GRUEN"), 1.01)[0], "UNBEKANNT")

    def test_long_detection_gap_restarts_confirmation(self):
        state = demo.StableResult()
        for t in (0, .2, .4, .6, .8):
            state.update(detection("GRUEN"), t)
        state.update(None, .9)
        self.assertEqual(state.update(detection("GRUEN"), 1.15)[0], "UNBEKANNT")

    def test_sparse_or_duplicate_frames_cannot_confirm(self):
        state = demo.StableResult()
        for t in (0, .5, 1.0):
            self.assertEqual(state.update(detection("GRUEN"), t)[0], "UNBEKANNT")
        for _ in range(20):
            self.assertEqual(state.update(detection("GRUEN"), 1.0)[0], "UNBEKANNT")
        self.assertEqual(state.update(detection("GRUEN"), 3)[0], "UNBEKANNT")

    def test_countercolor_and_processing_pause_remove_confirmed_green(self):
        state = demo.StableResult()
        for t in (0, .2, .4, .6, .8, 1.01):
            result = state.update(detection("GRUEN"), t)
        self.assertEqual(result[0], "GRUEN")
        self.assertEqual(state.update(detection("ROT"), 1.1)[0], "GRUEN")
        self.assertEqual(state.update(detection("ROT"), 1.41)[0], "UNBEKANNT")
        self.assertEqual(state.update(detection("ROT"), 3)[0], "UNBEKANNT")


class ConflictTests(unittest.TestCase):
    def test_uses_half_the_smaller_box_and_ignores_other_lights(self):
        pedestrian = demo.TrafficLightBox(90, (100, 100, 120, 120), "pedestrian_green")
        nearby = demo.TrafficLightBox(99, (121, 80, 200, 150), "red")
        slight_overlap = demo.TrafficLightBox(95, (111, 80, 150, 150), "red")
        agreeing = demo.TrafficLightBox(95, (90, 80, 150, 150), "green")
        half_overlap = demo.TrafficLightBox(80, (110, 80, 150, 150), "red")
        self.assertIsNone(demo.find_signal_conflict(pedestrian, [nearby, slight_overlap, agreeing]))
        self.assertEqual(demo.find_signal_conflict(pedestrian, [nearby, agreeing, half_overlap]), half_overlap)

    def test_green_is_blocked_by_yellow_and_off_and_red_by_green(self):
        bounds = (20, 20, 40, 40)
        for label, contrary in (("pedestrian_green", "yellow"), ("pedestrian_green", "off"),
                                ("pedestrian_red", "green")):
            with self.subTest(label=label, contrary=contrary):
                pedestrian = demo.TrafficLightBox(90, bounds, label)
                vehicle = demo.TrafficLightBox(90, bounds, contrary)
                self.assertEqual(demo.find_signal_conflict(pedestrian, [vehicle]), vehicle)


class ModeTests(unittest.TestCase):
    def test_type_filter_skips_wrong_type_and_keeps_matching_candidate(self):
        image = np.zeros((480, 640, 3), dtype=np.uint8)
        wrong = demo.TrafficLightBox(95, (250, 100, 310, 200), "pedestrian_green")
        right = demo.TrafficLightBox(85, (350, 120, 380, 190), "pedestrian_red")
        detector = demo.YoloTrafficLightDetector.__new__(demo.YoloTrafficLightDetector)
        detector._scored_boxes = lambda _: iter([(10., wrong), (5., right)])
        result = demo.analyse_frame(image, detector, "state", accept_kind=lambda box: box == right)
        self.assertEqual(result.traffic_light, right)
        self.assertEqual(result.detection.color, "ROT")
        rejected = demo.analyse_frame(image, detector, "state", accept_kind=lambda _: False)
        self.assertIsNone(rejected.detection)
        self.assertTrue(rejected.rejected_kind)

    def test_touch_status_requires_supported_firmware_and_valid_values(self):
        state = {"touch_ready": True, "recognition_mode": "drive", "recognition_enabled": False,
                 "touch_revision": 8}
        self.assertEqual(controls_from_status(state), ModeControls("drive", False, 8))
        self.assertIsNone(controls_from_status({"connected": True}))
        self.assertIsNone(controls_from_status(dict(state, touch_ready=False)))
        self.assertIsNone(controls_from_status(dict(state, recognition_enabled="false")))
        self.assertIsNone(controls_from_status(dict(state, recognition_mode="unknown")))
        self.assertEqual(touch_status_url("http://192.168.4.1:81/stream"), "http://192.168.4.1/status")


class StreamTests(unittest.TestCase):
    def test_mjpeg_handles_split_markers_buffered_images_and_eof(self):
        image = np.zeros((16, 16, 3), dtype=np.uint8)
        jpeg = cv2.imencode(".jpg", image)[1].tobytes()
        response = Mock()
        response.read1.side_effect = [b"header\xff", jpeg[1:] + jpeg, b""]
        with patch("live_capture.urllib.request.urlopen", return_value=response):
            stream = MjpegStream("http://test.invalid")
        self.assertTrue(stream.read()[0])
        self.assertTrue(stream.read()[0])
        self.assertEqual(response.read1.call_count, 2)
        with self.assertRaises(EOFError):
            stream.read()
        stream.release()
        response.close.assert_called_once()

    def test_mjpeg_rejects_unbounded_garbage(self):
        response = Mock()
        response.read1.return_value = b"x" * 2_000_001
        with patch("live_capture.urllib.request.urlopen", return_value=response):
            stream = MjpegStream("http://test.invalid")
        with self.assertRaises(ValueError):
            stream.read()
        stream.release()

    def test_reader_reconnects_keeps_latest_and_stalled_snapshot_does_not_block(self):
        release = threading.Event()
        failed = Mock()
        failed.read.side_effect = EOFError()
        source = Mock()
        counter = 0
        def read():
            nonlocal counter
            counter += 1
            if counter > 20:
                release.wait(2)
                raise EOFError()
            return True, np.full((2, 2, 3), counter, dtype=np.uint8)
        source.read.side_effect = read
        factory = Mock(side_effect=[failed, source])
        reader = LatestFrameReader(factory, retry_seconds=.01)
        try:
            wait_for(lambda: reader.snapshot()[0] is not None and reader.snapshot()[0].sequence == 20)
            before = time.monotonic()
            frame, _ = reader.snapshot()
            self.assertLess(time.monotonic() - before, .1)
            self.assertEqual(int(frame.image[0, 0, 0]), 20)
            self.assertEqual(frame.connection, 2)
            failed.release.assert_called_once()
        finally:
            reader._stop.set()
            release.set()
            reader.close()
        source.release.assert_called_once()

    def test_inference_skips_backlog_and_never_reprocesses_same_frame(self):
        image = np.zeros((2, 2, 3), dtype=np.uint8)
        latest = [Frame(1, time.monotonic(), image)]
        reader = SimpleNamespace(snapshot=lambda: (latest[0], "ok"))
        started, unblock = threading.Event(), threading.Event()
        calls = []
        def process(frame):
            calls.append(int(frame[0, 0, 0]))
            started.set()
            unblock.wait(2)
            return "ROT"
        worker = LatestPrediction(reader, process, max_age=2)
        try:
            self.assertTrue(started.wait(1))
            latest[0] = Frame(10, time.monotonic(), image + 10)
            unblock.set()
            wait_for(lambda: worker.snapshot()[0] is not None and worker.snapshot()[0].frame.sequence == 10)
            self.assertEqual(calls, [0, 10])
        finally:
            unblock.set()
            worker.close()

    def test_freshness_rejects_disconnect_old_results_and_old_connections(self):
        image = np.zeros((2, 2, 3), dtype=np.uint8)
        frame = Frame(10, 2, image, 2)
        prediction = Prediction(frame, "GRUEN", .1)
        self.assertTrue(fresh_prediction(frame, prediction, 2.1, .5))
        self.assertFalse(fresh_prediction(None, prediction, 2.1, .5))
        self.assertFalse(fresh_prediction(frame, prediction, 3, .5))
        self.assertFalse(fresh_prediction(Frame(11, 3, image, 2), prediction, 3, .5))
        self.assertFalse(fresh_prediction(Frame(11, 2.1, image, 3), prediction, 2.1, .5))


class OutputTests(unittest.TestCase):
    def sender(self):
        sender = demo.SerialResultSender(None)
        sender._connection = Mock()
        return sender

    def test_heartbeat_changes_and_shutdown_unknown(self):
        sender = self.sender()
        connection = sender._connection
        with patch("traffic_light_detector.time.monotonic", side_effect=[0, .1, .51, .6, .7]):
            sender.send_if_changed("GRUEN")
            sender.send_if_changed("GRUEN")
            sender.send_if_changed("GRUEN")
            sender.send_if_changed("ROT")
            sender.close()
        self.assertEqual([c.args[0] for c in connection.write.call_args_list],
                         [b"TRAFFIC_LIGHT:GRUEN\n", b"TRAFFIC_LIGHT:GRUEN\n",
                          b"TRAFFIC_LIGHT:ROT\n", b"TRAFFIC_LIGHT:UNBEKANNT\n"])
        connection.close.assert_called_once()

    def test_serial_disconnect_does_not_crash_display(self):
        sender = self.sender()
        sender._connection.write.side_effect = OSError("disconnected")
        sender.send_if_changed("GRUEN")
        self.assertIsNone(sender._connection)
        sender.close()

    def test_main_displays_unknown_on_stream_loss_and_closes_workers(self):
        states, connection, reader, predictor = self.run_main_with_simulated_stream()
        self.assertEqual(states[5], "GRUEN")
        self.assertEqual(states[6:], ["UNBEKANNT", "UNBEKANNT"])
        self.assertEqual(connection.write.call_args_list[-1].args[0], b"TRAFFIC_LIGHT:UNBEKANNT\n")
        reader.close.assert_called_once()
        predictor.close.assert_called_once()

    def test_conflict_clears_confirmed_green_and_requires_new_confirmation(self):
        states, connection, _, _ = self.run_main_with_simulated_stream(with_conflict=True)
        self.assertEqual(states[5], "GRUEN")
        self.assertEqual(states[6:], ["UNBEKANNT", "UNBEKANNT"])
        self.assertEqual([c.args[0] for c in connection.write.call_args_list],
                         [b"TRAFFIC_LIGHT:UNBEKANNT\n", b"TRAFFIC_LIGHT:UNBEKANNT\n",
                          b"TRAFFIC_LIGHT:GRUEN\n", b"TRAFFIC_LIGHT:UNBEKANNT\n",
                          b"TRAFFIC_LIGHT:UNBEKANNT\n"])

    def test_mode_change_and_pause_invalidate_old_confirmations(self):
        states, _, _, _ = self.run_main_with_simulated_stream(with_modes=True)
        self.assertEqual(states[5:8], ["GRUEN", "UNBEKANNT", "UNBEKANNT"])
        self.assertEqual(states[11:], ["ROT", "UNBEKANNT", "UNBEKANNT"])

    def run_main_with_simulated_stream(self, with_conflict=False, with_modes=False):
        # Die echte Hauptschleife mit simulierten Frames, ohne GUI/Kamera.
        timestamps = [0, .2, .4, .6, .8, 1.01, 1.1, 1.2 if with_conflict else 1.7]
        if with_modes:
            timestamps = [0, .2, .4, .6, .8, 1.01, 1.1, 1.3, 1.5, 1.7, 1.9, 2.11, 2.21, 2.31]
        step = [0]
        image = np.zeros((200, 400, 3), dtype=np.uint8)
        def frame():
            return Frame(step[0] + 1, timestamps[step[0]], image)
        reader = Mock()
        reader.snapshot.side_effect = lambda: (
            frame() if step[0] < 6 or with_conflict or with_modes else None, "Kein Bild")
        predictor = Mock()
        primary = Mock(class_labels=demo.PEDESTRIAN_CLASSES)
        vehicle = Mock(class_labels=demo.VEHICLE_CLASSES)
        def candidate(label):
            box = demo.TrafficLightBox(90, (140, 60, 160, 100), label)
            return lambda _frame, accept=None: box if accept is None or accept(box) else None
        primary.find_best.side_effect = candidate("pedestrian_green")
        vehicle.find_best.side_effect = candidate("green")
        vehicle.find_all.side_effect = lambda _: [
            demo.TrafficLightBox(99, (250, 60, 300, 100), "red"),
            demo.TrafficLightBox(90, (135, 40, 165, 105), "red" if step[0] == 6 else "green"),
        ]
        if with_modes:
            vehicle.find_all.side_effect = None
            vehicle.find_all.return_value = [
                demo.TrafficLightBox(99, (250, 60, 280, 100), "green"),
                demo.TrafficLightBox(85, (185, 60, 215, 105), "red"),
            ]
        def make_predictor(_reader, process, _max_age):
            predictor.snapshot.side_effect = lambda: (Prediction(frame(), process(image), .05), None)
            return predictor
        def key(_):
            if step[0] == len(timestamps) - 1:
                return ord("q")
            pressed = {5: ord("d"), 11: ord("p"), 12: ord("p")}.get(step[0], -1) if with_modes else -1
            step[0] += 1
            return pressed
        sender = self.sender()
        connection = sender._connection
        args = SimpleNamespace(stream="http://test.invalid", port=None, camera=0, no_mirror=False,
                               state_confidence=.6, model_mode="state", yolo_confidence=.2,
                               model=Path("fake.pt"), device="cpu", imgsz=640, frame_timeout=.5,
                               vehicle_model=Path("vehicle.pt") if with_conflict or with_modes else None,
                               vehicle_imgsz=640, art_model=Path("art.pt") if with_modes else None,
                               art_model_v2=None, min_art_px=15, art_confidence=.7, debug_art=False,
                               drive_settings=demo.DriveSettings(), esp_touch=False)
        classifier = Mock()
        classifier.classify.side_effect = lambda _, bounds: (
            "fussgaenger" if bounds == (140, 60, 160, 100) else "fahrzeug")
        with patch.object(demo, "parse_arguments", return_value=args), \
             patch("ampelart.AmpelartClassifier", return_value=classifier), \
             patch.object(demo, "YoloTrafficLightDetector", side_effect=[primary, vehicle]), \
             patch.object(demo, "SerialResultSender", return_value=sender), \
             patch.object(demo, "LatestFrameReader", return_value=reader), \
             patch.object(demo, "LatestPrediction", side_effect=make_predictor), \
             patch.object(demo.time, "monotonic", side_effect=lambda: timestamps[step[0]]), \
             patch.object(demo.cv2, "namedWindow"), patch.object(demo.cv2, "imshow"), \
             patch.object(demo.cv2, "destroyAllWindows"), \
             patch.object(demo.cv2, "getWindowProperty", return_value=1), \
             patch.object(demo.cv2, "waitKey", side_effect=key), \
             patch.object(demo, "draw_interface") as draw:
            demo.main()
        states = [call.args[3] for call in draw.call_args_list]
        if with_modes:
            self.assertEqual(classifier.classify.call_count, 6 + 7 * 2)
        return states, connection, reader, predictor


if __name__ == "__main__":
    unittest.main()
