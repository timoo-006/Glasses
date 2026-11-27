"""Webapp: Bedienung von Brille und Browser, Befehle, Zustand, HTTP und WebSocket.

Laeuft ohne Kamera, Modelle oder Browser.
"""
import io
from pathlib import Path
import sys
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.error import HTTPError

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "traffic_light_demo"))
import traffic_light_detector as demo
import web_server
from live_capture import Frame, Prediction
from mode_controls import EspSleepRequest, ModeControls


class MergeTouchControlsTests(unittest.TestCase):
    def test_web_choice_stays_until_the_next_touch(self):
        web = ModeControls("drive", True, 3)
        self.assertEqual(demo.merge_touch_controls(web, ModeControls("walk", True, 3), 3, False), (web, 3))

    def test_new_touch_revision_wins(self):
        remote = ModeControls("walk", False, 4)
        controls, seen = demo.merge_touch_controls(ModeControls("drive", True, 3), remote, 3, False)
        self.assertIs(controls, remote)
        self.assertEqual(seen, 4)

    def test_first_status_with_the_same_state_keeps_the_confirmation(self):
        current = ModeControls()
        controls, seen = demo.merge_touch_controls(current, ModeControls("walk", True, 7), None, False)
        self.assertIs(controls, current)
        self.assertEqual(seen, 7)

    def test_missing_status_keeps_the_web_choice(self):
        current = ModeControls("walk", True)
        self.assertEqual(demo.merge_touch_controls(current, None, 2, False), (current, 2))

    def test_window_mode_follows_only_the_glasses(self):
        current = ModeControls("walk", True, 1)
        self.assertEqual(demo.merge_touch_controls(current, None, None, True), (None, None))
        remote = ModeControls("drive", True, 1)
        self.assertIs(demo.merge_touch_controls(current, remote, None, True)[0], remote)
        self.assertIs(demo.merge_touch_controls(current, ModeControls("walk", True, 1), None, True)[0], current)


def bare_engine(classifier=None):
    engine = demo.RecognitionEngine.__new__(demo.RecognitionEngine)
    engine.classifier = classifier
    engine.controls = ModeControls()
    engine.text_reader = None
    engine.touch_reader = None
    return engine


class EngineCommandTests(unittest.TestCase):
    def test_drive_needs_the_mode_models(self):
        engine = bare_engine()
        self.assertFalse(engine.set_mode("drive"))
        self.assertEqual(engine.controls.mode, "walk")

    def test_mode_change_creates_new_controls_only_when_needed(self):
        engine = bare_engine(classifier=Mock())
        before = engine.controls
        self.assertTrue(engine.set_mode("walk"))
        self.assertIs(engine.controls, before)
        self.assertTrue(engine.set_mode("drive"))
        self.assertEqual(engine.controls.mode, "drive")
        self.assertFalse(engine.set_mode("fliegen"))

    def test_pause_works_without_mode_models(self):
        engine = bare_engine()
        self.assertTrue(engine.set_enabled(False))
        self.assertFalse(engine.controls.enabled)
        engine.controls = None
        self.assertFalse(engine.set_enabled(True))


class EngineTouchTests(unittest.TestCase):
    """Webapp und Touchpads im Wechsel: die letzte Aktion gilt."""

    def test_last_action_wins_between_web_and_touchpads(self):
        image = np.zeros((120, 160, 3), dtype=np.uint8)
        frame = Frame(1, .05, image)
        reader, predictor, touch = Mock(), Mock(), Mock()
        reader.snapshot.return_value = (frame, "ok")
        touch.snapshot.side_effect = [ModeControls("walk", True, 5), ModeControls("walk", True, 5),
                                      ModeControls("walk", False, 6), None]
        primary, vehicle = Mock(class_labels=demo.PEDESTRIAN_CLASSES), Mock(class_labels=demo.VEHICLE_CLASSES)

        def make_predictor(_reader, process, _max_age):
            predictor.snapshot.side_effect = lambda: (Prediction(frame, process(image), .05), None)
            return predictor

        args = SimpleNamespace(stream="http://test.invalid", esp=None, port=None, camera=0, no_mirror=False,
                               state_confidence=.6, model_mode="state", yolo_confidence=.2,
                               model=Path("fake.pt"), device="cpu", imgsz=640, frame_timeout=.5,
                               vehicle_model=Path("vehicle.pt"), vehicle_imgsz=640, art_model=Path("art.pt"),
                               art_model_v2=None, min_art_px=15, art_confidence=.7, debug_art=False,
                               drive_settings=demo.DriveSettings(), esp_touch=True, ocr=False,
                               flip_stream=False, flip_vertical=False)
        with patch.object(demo, "YoloTrafficLightDetector", side_effect=[primary, vehicle]), \
             patch("ampelart.AmpelartClassifier"), \
             patch.object(demo, "SerialResultSender"), \
             patch.object(demo, "EspTouchReader", return_value=touch), \
             patch.object(demo, "LatestFrameReader", return_value=reader), \
             patch.object(demo, "LatestPrediction", side_effect=make_predictor), \
             patch.object(demo, "analyse_mode_frame",
                          side_effect=lambda image, *_: demo.FrameAnalysis(image, None, None)), \
             patch.object(demo.time, "monotonic", return_value=.1), \
             patch.object(demo, "draw_interface"):
            engine = demo.RecognitionEngine(args, touch_required=False)
            engine.start()
            first = engine.step()  # Brille meldet denselben Zustand wie der Start
            self.assertEqual((first.controls.mode, first.controls.enabled), ("walk", True))
            engine.set_mode("drive")  # Webapp schaltet um ...
            self.assertEqual(engine.step().controls.mode, "drive")  # ... alter Touch-Stand aendert nichts
            paused = engine.step()  # neues Antippen an der Brille: Walk und Pause
            self.assertEqual((paused.controls.mode, paused.controls.enabled), ("walk", False))
            self.assertEqual(paused.status, "Erkennung pausiert")
            lost = engine.step()  # Touch-Status fehlt: letzter Zustand bleibt
            self.assertFalse(engine.touch_connected)
            self.assertIs(lost.controls, paused.controls)
            engine.close()


class BrowserSpeakerTests(unittest.TestCase):
    def test_numbers_change_for_new_text_and_stop(self):
        speaker = web_server.BrowserSpeaker()
        speaker.speak("   ")
        self.assertEqual(speaker.snapshot(), (0, "", 0))
        speaker.speak("Ausgang")
        speaker.speak("Ausgang")
        speaker.stop()
        self.assertEqual(speaker.snapshot(), (2, "Ausgang", 1))
        self.assertFalse(speaker.is_speaking())


class EspSleepRequestTests(unittest.TestCase):
    def run_request(self, opener):
        sleeper = EspSleepRequest("http://192.0.2.7:81/stream", opener=opener)
        self.assertTrue(sleeper.request())
        for _ in range(100):
            if not sleeper._busy:
                break
            time.sleep(0.01)
        return sleeper

    def test_posts_to_port_80_and_reports_success(self):
        seen = []

        def opener(request, timeout):
            seen.append((request.full_url, request.get_method(), timeout))
            response = Mock()
            response.__enter__ = Mock(return_value=response)
            response.__exit__ = Mock(return_value=False)
            response.read.return_value = b"ok"
            return response

        sleeper = self.run_request(opener)
        self.assertEqual(seen, [("http://192.0.2.7/sleep", "POST", 3.0)])
        self.assertIn("schläft", sleeper.status(time.monotonic()))
        self.assertEqual(sleeper.status(time.monotonic() + 61), "")

    def test_reports_refusal_and_unreachable_glasses(self):
        refusal = HTTPError("http://192.0.2.7/sleep", 503, "x", {},
                            io.BytesIO("Touchpads nicht bereit".encode()))
        sleeper = self.run_request(Mock(side_effect=refusal))
        self.assertEqual(sleeper.status(time.monotonic()), "Brille schläft nicht: Touchpads nicht bereit")
        sleeper = self.run_request(Mock(side_effect=OSError("timeout")))
        self.assertEqual(sleeper.status(time.monotonic()), "Brille nicht erreicht.")


class HubTests(unittest.TestCase):
    def test_only_known_commands_are_queued(self):
        hub = web_server.EngineHub()
        accepted = [{"cmd": "text_read"}, {"cmd": "mode", "value": "drive"}, {"cmd": "pause", "value": True}]
        rejected = ["text_read", {"cmd": "mode", "value": "fly"}, {"cmd": "pause", "value": "ja"},
                    {"cmd": "quit"}, None]
        self.assertTrue(all(hub.command(message) for message in accepted))
        self.assertFalse(any(hub.command(message) for message in rejected))
        self.assertEqual(list(hub.pending_commands()),
                         [("text_read", None), ("mode", "drive"), ("pause", True)])
        self.assertEqual(list(hub.pending_commands()), [])

    def test_glasses_sleep_goes_to_the_sleeper_only(self):
        hub = web_server.EngineHub()
        self.assertTrue(hub.command({"cmd": "glasses_sleep", "value": "egal"}))
        self.assertEqual(list(hub.pending_commands()), [("glasses_sleep", None)])
        engine, sleeper = Mock(), Mock()
        web_server.apply_command(engine, "glasses_sleep", None, sleeper)
        sleeper.request.assert_called_once_with()
        self.assertEqual(engine.method_calls, [])
        web_server.apply_command(engine, "glasses_sleep", None)  # ohne Brille: nichts tun
        self.assertEqual(engine.method_calls, [])

    def test_commands_reach_the_engine(self):
        engine = Mock()
        for cmd, value in (("text_read", None), ("text_repeat", None), ("text_stop", None),
                           ("mode", "drive"), ("pause", True)):
            web_server.apply_command(engine, cmd, value)
        engine.request_text.assert_called_once_with()
        engine.repeat_text.assert_called_once_with()
        engine.stop_text.assert_called_once_with()
        engine.set_mode.assert_called_once_with("drive")
        engine.set_enabled.assert_called_once_with(False)

    def test_state_payload_contains_no_images(self):
        speaker = web_server.BrowserSpeaker()
        speaker.speak("Gleis 3")
        text_reader = SimpleNamespace(ready=True, busy=False, status="bereit",
                                      last_lines=[SimpleNamespace(text="Gleis 3")])
        engine = SimpleNamespace(text_reader=text_reader, modes_available=False, touch_reader=None,
                                 touch_connected=False)
        state = demo.EngineState(np.zeros((4, 4, 3), np.uint8), "GRUEN", "GRUEN", 1.0, "ok",
                                 ModeControls("walk", True), True, False, 0.123, 9.87)
        payload = web_server.state_payload(engine, state, speaker, "http://192.0.2.5:8000")
        self.assertEqual(payload["ampel"], {"stable": "GRUEN", "candidate": "GRUEN", "progress": 1.0})
        self.assertEqual(payload["controls"], {"mode": "walk", "enabled": True})
        self.assertEqual(payload["text"]["lines"], ["Gleis 3"])
        self.assertEqual((payload["text"]["speech_id"], payload["text"]["speech_text"]), (1, "Gleis 3"))
        self.assertEqual((payload["frame_age"], payload["analysis_fps"]), (0.12, 9.9))
        hub = web_server.EngineHub()
        hub.publish(payload, state.frame)  # muss sich als JSON speichern lassen
        self.assertIn('"stable":"GRUEN"', hub.state_json())

    def test_video_frames_are_scaled_down(self):
        jpeg = web_server.encode_jpeg(np.zeros((720, 1280, 3), np.uint8))
        image = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
        self.assertEqual(image.shape[1], web_server.VIDEO_MAX_WIDTH)


class ArgumentTests(unittest.TestCase):
    def test_web_options(self):
        args = web_server.parse_web_arguments(["--model", "x.pt", "--web-port", "8123", "--window"])
        self.assertEqual((args.host, args.web_port, args.window), ("0.0.0.0", 8123, True))
        self.assertIsInstance(args.drive_settings, demo.DriveSettings)
        with patch("sys.stderr"), self.assertRaises(SystemExit):
            web_server.parse_web_arguments(["--web-port", "0"])

    def test_video_fps(self):
        args = web_server.parse_web_arguments(["--model", "x.pt"])
        self.assertEqual(args.video_fps, web_server.DEFAULT_VIDEO_FPS)
        self.assertEqual(web_server.parse_web_arguments(["--video-fps", "25"]).video_fps, 25)
        for value in ("0", "31"):
            with patch("sys.stderr"), self.assertRaises(SystemExit):
                web_server.parse_web_arguments(["--video-fps", value])


class HttpTests(unittest.TestCase):
    def setUp(self):
        from fastapi.testclient import TestClient

        self.hub = web_server.EngineHub("http://192.0.2.5:8000")
        self.client = TestClient(web_server.create_app(self.hub))

    def test_pages_and_files(self):
        for path in ("/", "/entwickler"):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200)
            self.assertIn("Text lesen", response.text)
            self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertIn("javascript", self.client.get("/static/app.js").headers["content-type"])
        self.assertEqual(self.client.get("/static/web_server.py").status_code, 404)
        self.assertIn("<svg", self.client.get("/qr.svg").text)

    def test_websocket_sends_state_and_accepts_commands(self):
        self.hub.publish({"type": "state", "n": 1}, None)
        with self.client.websocket_connect("/ws") as websocket:
            self.assertEqual(websocket.receive_json()["n"], 1)
            websocket.send_text("kein JSON")
            websocket.send_json({"cmd": "quit"})
            websocket.send_json({"cmd": "mode", "value": "drive"})
            commands = []
            deadline = time.monotonic() + 2
            while not commands and time.monotonic() < deadline:
                commands = list(self.hub.pending_commands())
                time.sleep(.02)
        self.assertEqual(commands, [("mode", "drive")])


if __name__ == "__main__":
    unittest.main()
