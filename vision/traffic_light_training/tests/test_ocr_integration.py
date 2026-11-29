"""Optionale Texterkennung und ESP-Hilfen, ohne Kamera, GUI oder OCR-Pakete."""
from pathlib import Path
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "traffic_light_demo"))
import esp_helpers
import traffic_light_detector as demo
from live_capture import Frame, Prediction


class EspHelperTests(unittest.TestCase):
    def test_photo_url_uses_port_80(self):
        self.assertEqual(esp_helpers.photo_url_for("http://172.20.10.2:81/stream"),
                         "http://172.20.10.2/capture")

    def test_oriented_source_rotates_180(self):
        image = np.arange(12, dtype=np.uint8).reshape(2, 2, 3)
        source = Mock()
        source.read.return_value = (True, image)
        success, frame = esp_helpers.OrientedSource(source, True, True).read()
        self.assertTrue(success)
        np.testing.assert_array_equal(frame, image[::-1, ::-1])

    def test_find_esp_reports_all_tried_hosts(self):
        with patch.object(esp_helpers.socket, "getaddrinfo", side_effect=OSError("nicht da")):
            with self.assertRaises(RuntimeError) as error:
                esp_helpers.find_esp(None)
        for host in esp_helpers.ESP_HOSTS:
            self.assertIn(host, str(error.exception))


class OcrMainTests(unittest.TestCase):
    def run_main(self, ocr, keys):
        image = np.zeros((200, 400, 3), dtype=np.uint8)
        frame = Frame(1, 0, image)
        reader, predictor = Mock(), Mock()
        reader.snapshot.return_value = (frame, "ok")

        def make_predictor(_reader, process, _max_age):
            # process() liefert (Bedienzustand, Analyse) wie im Walk/Drive-Code.
            predictor.snapshot.side_effect = lambda: (Prediction(frame, process(image), .05), None)
            return predictor

        keys = iter(keys)
        args = SimpleNamespace(stream="http://test.invalid", port=None, camera=0, no_mirror=False,
                               state_confidence=.6, model_mode="state", yolo_confidence=.2,
                               model=Path("fake.pt"), device="cpu", imgsz=640, frame_timeout=.5,
                               vehicle_model=None, vehicle_imgsz=640, art_model=None,
                               art_model_v2=None, min_art_px=15, art_confidence=.7, debug_art=False,
                               drive_settings=demo.DriveSettings(), esp_touch=False,
                               esp=None, flip_stream=False, flip_vertical=False, ocr=ocr,
                               photo_url=None, no_photo=True, ocr_languages="de,en",
                               ocr_engine="easyocr", voice=None)
        text_reader = Mock(status="bereit", last_lines=[])
        with patch.object(demo, "parse_arguments", return_value=args), \
             patch.object(demo, "YoloTrafficLightDetector"), \
             patch.object(demo, "analyse_frame",
                          side_effect=lambda frame, *_: demo.FrameAnalysis(frame, None, None)), \
             patch.object(demo, "SerialResultSender"), \
             patch.object(demo, "LatestFrameReader", return_value=reader), \
             patch.object(demo, "LatestPrediction", side_effect=make_predictor), \
             patch.object(demo, "TextReadAloud", return_value=text_reader) as factory, \
             patch.object(demo.time, "monotonic", return_value=.1), \
             patch.object(demo.cv2, "namedWindow"), patch.object(demo.cv2, "imshow"), \
             patch.object(demo.cv2, "destroyAllWindows"), \
             patch.object(demo.cv2, "getWindowProperty", return_value=1), \
             patch.object(demo.cv2, "waitKey", side_effect=lambda _: next(keys)), \
             patch.object(demo, "draw_interface"):
            demo.main()
        return factory, text_reader, image

    def test_without_flag_text_reader_is_never_created(self):
        factory, _, _ = self.run_main(False, [ord("t"), ord("q")])
        factory.assert_not_called()

    def test_with_flag_raw_frame_is_offered_and_keys_work(self):
        factory, text_reader, image = self.run_main(True, [ord("t"), ord("r"), ord("s"), ord("q")])
        factory.assert_called_once()
        self.assertIs(text_reader.offer_frame.call_args.args[0], image)
        text_reader.request.assert_called_once()
        text_reader.repeat.assert_called_once()
        text_reader.stop_speaking.assert_called_once()
        text_reader.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
