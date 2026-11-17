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
        # Die echte Hauptschleife mit simulierten Frames, ohne GUI/Kamera.
        timestamps = [0, .2, .4, .6, .8, 1.01, 1.1, 1.7]
        step = [0]
        image = np.zeros((200, 400, 3), dtype=np.uint8)
        def frame():
            return Frame(step[0] + 1, timestamps[step[0]], image)
        reader = Mock()
        reader.snapshot.side_effect = lambda: (frame() if step[0] < 6 else None, "Kein Bild")
        predictor = Mock()
        predictor.snapshot.side_effect = lambda: (
            Prediction(frame(), (image, None, detection("GRUEN")), .05), None)
        def key(_):
            if step[0] == len(timestamps) - 1:
                return ord("q")
            step[0] += 1
            return -1
        sender = self.sender()
        connection = sender._connection
        args = SimpleNamespace(stream="http://test.invalid", port=None, camera=0, no_mirror=False,
                               state_confidence=.6, model_mode="state", yolo_confidence=.2,
                               model=Path("fake.pt"), device="cpu", imgsz=640, frame_timeout=.5)
        with patch.object(demo, "parse_arguments", return_value=args), \
             patch.object(demo, "YoloTrafficLightDetector"), \
             patch.object(demo, "SerialResultSender", return_value=sender), \
             patch.object(demo, "LatestFrameReader", return_value=reader), \
             patch.object(demo, "LatestPrediction", return_value=predictor), \
             patch.object(demo.time, "monotonic", side_effect=lambda: timestamps[step[0]]), \
             patch.object(demo.cv2, "namedWindow"), patch.object(demo.cv2, "imshow"), \
             patch.object(demo.cv2, "destroyAllWindows"), \
             patch.object(demo.cv2, "getWindowProperty", return_value=1), \
             patch.object(demo.cv2, "waitKey", side_effect=key), \
             patch.object(demo, "draw_interface") as draw:
            demo.main()
        states = [call.args[3] for call in draw.call_args_list]
        self.assertEqual(states[5], "GRUEN")
        self.assertEqual(states[6:], ["UNBEKANNT", "UNBEKANNT"])
        self.assertEqual(connection.write.call_args_list[-1].args[0], b"TRAFFIC_LIGHT:UNBEKANNT\n")
        reader.close.assert_called_once()
        predictor.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
