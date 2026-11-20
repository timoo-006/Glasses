"""Lokale Schrifterkennung mit anschliessender Sprachausgabe.

Das Modul erkennt Text in einem einzelnen Kamerabild mit PaddleOCR (Standard)
oder EasyOCR und liest ihn ueber die Sprachausgabe des Betriebssystems vor.
Bilder werden nur im Arbeitsspeicher verarbeitet und nicht gespeichert.

Einmalige Einrichtung der OCR-Modelle (braucht einmal Internet):

    python text_reader.py --download-models
    python text_reader.py --engine easyocr --download-models

Danach laeuft alles offline, auch innerhalb von traffic_light_detector.py.
PaddleOCR laeuft in der eigenen Umgebung .venv-paddle (siehe
paddle_ocr_worker.py), die normale .venv bleibt unveraendert. Fehlt
.venv-paddle, weicht das Kamerafenster auf EasyOCR aus.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import warnings
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np


SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_OCR_MODEL_DIR = SCRIPT_DIR / "models" / "easyocr"
PADDLE_MODEL_DIR = SCRIPT_DIR / "models" / "paddleocr"
PADDLE_WORKER = SCRIPT_DIR / "paddle_ocr_worker.py"
DEFAULT_LANGUAGES = ("de", "en")
OCR_ENGINES = ("easyocr", "paddle")
DEFAULT_ENGINE = "paddle"

# Kleine Bilder wie die 320x240-Aufnahmen des ESP werden vor der Erkennung
# vergroessert, damit auch kleine Buchstaben genug Pixel haben.
MINIMUM_LONG_SIDE = 1000

# Anteil der Bildgroesse, der um den Leserahmen zusaetzlich ausgeschnitten wird.
READING_REGION_PADDING = 0.04

# Nach Druck auf T wird so lange gesammelt und das schaerfste Bild gelesen.
# Das gleicht Verwackeln beim Tastendruck aus.
CAPTURE_SECONDS = 0.8

# PyTorch meldet bei EasyOCR auf der CPU harmlose Hinweise (Quantisierung,
# pin_memory), die sonst die Konsolenausgabe ueberdecken.
warnings.filterwarnings("ignore", category=UserWarning, module="torch")

DISPLAY_REPLACEMENTS = {
    "ä": "ae", "ö": "oe", "ü": "ue", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue", "ß": "ss",
}


@dataclass
class TextLine:
    text: str
    confidence: int
    bounds: tuple[int, int, int, int]


def paddle_python() -> Path:
    """Python der Umgebung .venv-paddle, ueberschreibbar mit PADDLE_OCR_PYTHON."""
    if os.environ.get("PADDLE_OCR_PYTHON"):
        return Path(os.environ["PADDLE_OCR_PYTHON"])
    if sys.platform == "win32":
        return SCRIPT_DIR / ".venv-paddle" / "Scripts" / "python.exe"
    return SCRIPT_DIR / ".venv-paddle" / "bin" / "python"


class PaddleOcrClient:
    """Spricht mit paddle_ocr_worker.py, das PaddleOCR in .venv-paddle ausfuehrt.

    Bietet dieselbe readtext()-Schnittstelle wie easyocr.Reader:
    eine Liste aus (Ecken, Text, Sicherheit).
    """

    def __init__(self, language: str, model_dir: Path, allow_download: bool) -> None:
        python = paddle_python()
        if not python.exists():
            raise FileNotFoundError(
                f"PaddleOCR-Umgebung fehlt: {python}\n"
                "Einrichtung siehe README, Abschnitt PaddleOCR."
            )
        command = [str(python), str(PADDLE_WORKER), "--model-dir", str(model_dir), "--lang", language]
        if allow_download:
            command.append("--allow-download")
        # stderr bleibt die Konsole, damit Meldungen von Paddle sichtbar sind.
        self._process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self._lock = threading.Lock()
        if self._receive() != {"ready": True}:
            raise RuntimeError("PaddleOCR-Hilfsprozess meldet sich nicht bereit.")

    def _receive(self) -> object:
        assert self._process.stdout is not None
        line = self._process.stdout.readline()
        if not line:
            self._process.wait()
            raise RuntimeError(
                f"PaddleOCR-Hilfsprozess beendet (Code {self._process.returncode}), "
                "Details stehen oben in der Konsole."
            )
        return json.loads(line)

    def readtext(self, image: np.ndarray) -> list[tuple[list[list[float]], str, float]]:
        image = np.ascontiguousarray(image, dtype=np.uint8)
        height, width = image.shape[:2]
        with self._lock:
            assert self._process.stdin is not None
            header = json.dumps({"height": height, "width": width}).encode("utf-8")
            self._process.stdin.write(header + b"\n" + image.tobytes())
            self._process.stdin.flush()
            return [(corners, text, score) for corners, text, score in self._receive()]

    def close(self) -> None:
        if self._process.poll() is None:
            assert self._process.stdin is not None
            self._process.stdin.close()
            try:
                self._process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._process.kill()


class TextRecognizer:
    """Erkennt Text mit lokal gespeicherten EasyOCR- oder PaddleOCR-Modellen."""

    def __init__(
        self,
        languages: tuple[str, ...] = DEFAULT_LANGUAGES,
        model_dir: Path | None = None,
        min_confidence: float = 0.25,
        allow_download: bool = False,
        engine: str = DEFAULT_ENGINE,
    ) -> None:
        if engine == "paddle":
            model_dir = model_dir or PADDLE_MODEL_DIR
            model_dir.mkdir(parents=True, exist_ok=True)
            # PaddleOCR nutzt genau ein Sprachmodell; das deutsche (lateinische
            # Schrift) liest auch englischen Text.
            self._reader = PaddleOcrClient(languages[0], model_dir, allow_download)
            self._min_confidence = min_confidence
            return

        import easyocr

        model_dir = model_dir or DEFAULT_OCR_MODEL_DIR
        model_dir.mkdir(parents=True, exist_ok=True)
        try:
            self._reader = easyocr.Reader(
                list(languages),
                gpu=False,
                model_storage_directory=str(model_dir),
                user_network_directory=str(model_dir / "user_network"),
                download_enabled=allow_download,
                verbose=False,
            )
        except FileNotFoundError as error:
            raise FileNotFoundError(
                f"OCR-Modelle fehlen in {model_dir}\n"
                "Einmalig mit Internet ausfuehren: python text_reader.py --download-models"
            ) from error
        self._min_confidence = min_confidence

    def close(self) -> None:
        if isinstance(self._reader, PaddleOcrClient):
            self._reader.close()

    def read_lines(
        self,
        frame: np.ndarray,
        region: tuple[int, int, int, int] | None = None,
    ) -> list[TextLine]:
        """Gibt erkannte Textzeilen in Lesereihenfolge zurueck.

        Mit region wird nur Text gelesen, dessen Mitte in diesem Rahmen liegt.
        Schilder oder Werbung am Bildrand werden so nicht mitgelesen.
        """
        height, width = frame.shape[:2]
        if region is None:
            region = (0, 0, width, height)
        # Etwas Rand mitnehmen, damit Woerter am Rahmen nicht abgeschnitten
        # werden. Behalten werden spaeter nur Woerter mit Mitte im Rahmen.
        region_x1, region_y1, region_x2, region_y2 = region
        padding_x = int(width * READING_REGION_PADDING)
        padding_y = int(height * READING_REGION_PADDING)
        crop_x1, crop_y1 = max(0, region_x1 - padding_x), max(0, region_y1 - padding_y)
        crop_x2 = min(width, region_x2 + padding_x)
        crop_y2 = min(height, region_y2 + padding_y)
        crop = frame[crop_y1:crop_y2, crop_x1:crop_x2]

        scale = max(1.0, MINIMUM_LONG_SIDE / max(crop.shape[:2]))
        if scale > 1.0:
            crop = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)

        words: list[TextLine] = []
        for corners, text, confidence in self._reader.readtext(crop):
            text = text.strip()
            if confidence < self._min_confidence or not any(char.isalnum() for char in text):
                continue
            points = np.array(corners, dtype=np.float32) / scale + (crop_x1, crop_y1)
            x1, y1 = points.min(axis=0)
            x2, y2 = points.max(axis=0)
            center_x, center_y = (x1 + x2) / 2, (y1 + y2) / 2
            if not (region_x1 <= center_x <= region_x2 and region_y1 <= center_y <= region_y2):
                continue
            words.append(
                TextLine(
                    text=text,
                    confidence=int(round(confidence * 100)),
                    bounds=(int(x1), int(y1), int(x2), int(y2)),
                )
            )
        return group_into_lines(words)

    def read_text(
        self,
        frame: np.ndarray,
        region: tuple[int, int, int, int] | None = None,
    ) -> str:
        return "\n".join(line.text for line in self.read_lines(frame, region))


def sharpness(frame: np.ndarray) -> float:
    """Schaerfemass (Varianz des Laplace-Filters) fuer den Bildvergleich.

    Der Wert haengt stark von Rauschen und Bildinhalt ab. Er taugt deshalb nur
    zum Vergleich mehrerer Bilder derselben Szene, nicht als fester Grenzwert.
    """
    grey = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    scale = 640 / max(grey.shape)
    grey = cv2.resize(grey, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    return float(cv2.Laplacian(grey, cv2.CV_64F).var())


def group_into_lines(words: list[TextLine]) -> list[TextLine]:
    """Fasst Woerter auf gleicher Hoehe zu Zeilen zusammen, links nach rechts."""
    lines: list[list[TextLine]] = []
    for word in sorted(words, key=lambda item: (item.bounds[1] + item.bounds[3]) / 2):
        center_y = (word.bounds[1] + word.bounds[3]) / 2
        word_height = word.bounds[3] - word.bounds[1]
        if lines:
            line = lines[-1]
            line_y1 = min(item.bounds[1] for item in line)
            line_y2 = max(item.bounds[3] for item in line)
            line_center_y = (line_y1 + line_y2) / 2
            if abs(center_y - line_center_y) <= 0.5 * max(word_height, line_y2 - line_y1):
                line.append(word)
                continue
        lines.append([word])

    merged: list[TextLine] = []
    for line in lines:
        line.sort(key=lambda item: item.bounds[0])
        merged.append(
            TextLine(
                text=" ".join(item.text for item in line),
                confidence=min(item.confidence for item in line),
                bounds=(
                    min(item.bounds[0] for item in line),
                    min(item.bounds[1] for item in line),
                    max(item.bounds[2] for item in line),
                    max(item.bounds[3] for item in line),
                ),
            )
        )
    return merged


def ascii_for_display(text: str) -> str:
    """OpenCV-Schriften kennen keine Umlaute; fuer die Anzeige umschreiben."""
    for umlaut, replacement in DISPLAY_REPLACEMENTS.items():
        text = text.replace(umlaut, replacement)
    return text.encode("ascii", errors="replace").decode("ascii")


class TextSpeaker:
    """Liest Text ueber die eingebaute Sprachausgabe des Betriebssystems vor.

    Windows: System.Speech (SAPI), macOS: say, Linux: espeak-ng oder espeak.
    Alles laeuft lokal und ohne Netzwerk. Die Ausgabe laeuft in einem eigenen
    Prozess und blockiert das Kamerabild nicht.
    """

    WINDOWS_SCRIPT = (
        "[Console]::InputEncoding = [Text.Encoding]::UTF8;"
        "Add-Type -AssemblyName System.Speech;"
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer;"
        "$v = $s.GetInstalledVoices() | Where-Object {{ $_.Enabled -and {filter} }}"
        " | Select-Object -First 1;"
        "if ($v) {{ $s.SelectVoice($v.VoiceInfo.Name) }};"
        "$s.Speak([Console]::In.ReadToEnd())"
    )

    def __init__(self, voice: str | None = None) -> None:
        self._command = self._build_command(voice)
        self._process: subprocess.Popen | None = None

    @classmethod
    def _build_command(cls, voice: str | None) -> list[str] | None:
        if sys.platform == "win32":
            if voice:
                safe_voice = voice.replace("'", "''")
                voice_filter = f"$_.VoiceInfo.Name -like '*{safe_voice}*'"
            else:
                voice_filter = "$_.VoiceInfo.Culture.Name -like 'de*'"
            script = cls.WINDOWS_SCRIPT.format(filter=voice_filter)
            return ["powershell", "-NoProfile", "-NonInteractive", "-Command", script]

        if sys.platform == "darwin":
            installed = subprocess.run(
                ["say", "-v", "?"], capture_output=True, text=True, check=False
            ).stdout
            # Zeilen sehen aus wie "Anna   de_DE  # ..." oder
            # "Eddy (German (Germany)) de_DE  # ...".
            wanted = voice or "Anna"
            for line in installed.splitlines():
                name = line.split("#")[0].rsplit(None, 1)[0].strip()
                if name == wanted or name.startswith(f"{wanted} ("):
                    return ["say", "-v", name]
            return ["say"]

        for program in ("espeak-ng", "espeak"):
            if shutil.which(program):
                return [program, "-v", voice or "de", "--stdin"]
        return None

    @property
    def available(self) -> bool:
        return self._command is not None

    def speak(self, text: str) -> None:
        """Startet das Vorlesen; ein laufender Text wird vorher abgebrochen."""
        self.stop()
        if not text.strip():
            return
        if self._command is None:
            print("Keine Sprachausgabe gefunden (unter Linux espeak-ng installieren).")
            return
        self._process = subprocess.Popen(
            self._command,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        assert self._process.stdin is not None
        self._process.stdin.write(text.encode("utf-8"))
        self._process.stdin.close()

    def is_speaking(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def wait(self) -> None:
        if self._process is not None:
            self._process.wait()

    def stop(self) -> None:
        if self.is_speaking():
            assert self._process is not None
            self._process.terminate()
            self._process.wait(timeout=2)
        self._process = None


class TextReadAloud:
    """Erkennt Text im Hintergrund und liest das Ergebnis danach vor.

    Nach request() wird, falls photo angegeben ist, ein hochaufgeloestes
    Einzelfoto geholt und gelesen. Sonst werden kurz alle Kamerabilder
    gesammelt (offer_frame) und das schaerfste davon gelesen. Die
    Texterkennung dauert auf der CPU einige Sekunden. Sie laeuft deshalb in
    einem eigenen Thread, damit das Livebild weiterlaeuft.
    """

    NO_TEXT_HINT = "Kein Text erkannt. Bitte näher herangehen und ruhig halten."

    def __init__(
        self,
        languages: tuple[str, ...] = DEFAULT_LANGUAGES,
        model_dir: Path | None = None,
        voice: str | None = None,
        region: Callable[[np.ndarray], tuple[int, int, int, int]] | None = None,
        engine: str = DEFAULT_ENGINE,
        photo: Callable[[], np.ndarray] | None = None,
        speaker: TextSpeaker | None = None,
    ) -> None:
        self._languages = languages
        self._model_dir = model_dir
        self._engine = engine
        self._region = region
        self._photo = photo
        # Die Webapp ersetzt die Sprachausgabe des Laptops durch den Browser.
        self._speaker = speaker if speaker is not None else TextSpeaker(voice)
        self._recognizer: TextRecognizer | None = None
        self._lock = threading.Lock()
        self._busy = True
        self._status = "Texterkennung wird geladen ..."
        self._capture_until: float | None = None
        self._best_frame: np.ndarray | None = None
        self._best_sharpness = -1.0
        self.last_lines: list[TextLine] = []
        threading.Thread(target=self._load, daemon=True).start()

    def _load(self) -> None:
        try:
            recognizer = TextRecognizer(self._languages, self._model_dir, engine=self._engine)
        except Exception as error:  # Ampelerkennung soll trotzdem weiterlaufen.
            print(f"Texterkennung ({self._engine}) nicht verfuegbar: {error}")
            if self._engine != "paddle" or self._model_dir is not None:
                print("Fehlende Pakete? setup.sh / setup.bat ausfuehren "
                      "(installiert requirements-ocr.txt und EasyOCR).")
                self._set_state(False, "Texterkennung nicht verfuegbar (siehe Konsole)")
                return
            # Z. B. auf einem Rechner ohne .venv-paddle: dann eben EasyOCR.
            print("Weiche auf EasyOCR aus.")
            self._engine = "easyocr"
            self._load()
            return
        self._recognizer = recognizer
        self._set_state(False, "T: Text erkennen und vorlesen")

    def _set_state(self, busy: bool, status: str) -> None:
        with self._lock:
            self._busy = busy
            self._status = status

    @property
    def status(self) -> str:
        with self._lock:
            if not self._busy and self._speaker.is_speaking():
                return "Lese vor ... S: Stopp"
            return self._status

    @property
    def ready(self) -> bool:
        """Modelle geladen; False auch, wenn die Texterkennung nicht verfuegbar ist."""
        return self._recognizer is not None

    @property
    def busy(self) -> bool:
        """Laedt gerade Modelle oder erkennt gerade Text."""
        with self._lock:
            return self._busy

    def request(self) -> bool:
        """Startet Foto oder Bildserie, sofern gerade nichts laeuft."""
        with self._lock:
            if self._busy or self._recognizer is None:
                return False
            self._busy = True
            self._status = "Bitte ruhig halten ..."
        self._speaker.stop()
        if self._photo is not None:
            threading.Thread(target=self._read_photo, daemon=True).start()
        else:
            self._start_frame_series()
        return True

    def _start_frame_series(self) -> None:
        self._best_frame = None
        self._best_sharpness = -1.0
        self._capture_until = time.monotonic() + CAPTURE_SECONDS

    def _read_photo(self) -> None:
        """Liest Text aus einem hochaufgeloesten Einzelfoto der Kamera.

        Klappt das nicht, etwa mit aelterer ESP-Firmware ohne /capture, wird
        wie ohne Foto das schaerfste Bild aus dem Stream gelesen.
        """
        assert self._photo is not None
        try:
            photo = self._photo()
        except Exception as error:
            print(f"Hochaufgeloestes Foto nicht moeglich ({error}), lese aus dem Stream.")
            self._start_frame_series()
            return
        height, width = photo.shape[:2]
        region = self._region(photo) if self._region else (0, 0, width, height)
        self._set_state(True, "Erkenne Text ...")
        self._recognize(photo, region)

    def offer_frame(self, frame: np.ndarray) -> None:
        """Mit jedem Kamerabild aufrufen; merkt sich waehrend der Serie das schaerfste."""
        if self._capture_until is None:
            return
        height, width = frame.shape[:2]
        region = self._region(frame) if self._region else (0, 0, width, height)
        x1, y1, x2, y2 = region
        value = sharpness(frame[y1:y2, x1:x2])
        if value > self._best_sharpness:
            self._best_sharpness = value
            self._best_frame = frame.copy()
        if time.monotonic() < self._capture_until:
            return

        self._capture_until = None
        best_frame, self._best_frame = self._best_frame, None
        self._set_state(True, "Erkenne Text ...")
        threading.Thread(
            target=self._recognize, args=(best_frame, region), daemon=True
        ).start()

    def _recognize(self, frame: np.ndarray, region: tuple[int, int, int, int]) -> None:
        assert self._recognizer is not None
        try:
            lines = self._recognizer.read_lines(frame, region)
        except Exception as error:
            print(f"Fehler bei der Texterkennung: {error}")
            self._set_state(False, "Fehler bei der Texterkennung")
            return

        self.last_lines = lines
        if not lines:
            print("TEXT: (kein Text erkannt)")
            self._speaker.speak(self.NO_TEXT_HINT)
            self._set_state(False, "Kein Text im Rahmen - naeher heran, ruhig halten")
            return

        text = "\n".join(line.text for line in lines)
        print("TEXT:\n" + text)
        self._speaker.speak(text)
        self._set_state(False, f"{len(lines)} Zeile(n) erkannt")

    def repeat(self) -> None:
        if self.last_lines:
            self._speaker.speak("\n".join(line.text for line in self.last_lines))

    def stop_speaking(self) -> None:
        self._speaker.stop()

    def close(self) -> None:
        self._speaker.stop()
        if self._recognizer is not None:
            self._recognizer.close()


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Lokale Schrifterkennung mit Vorlesen")
    parser.add_argument("--image", type=Path, help="Bilddatei, deren Text vorgelesen wird")
    parser.add_argument(
        "--download-models",
        action="store_true",
        help="OCR-Modelle einmalig herunterladen (braucht Internet)",
    )
    parser.add_argument(
        "--languages",
        default=",".join(DEFAULT_LANGUAGES),
        help="OCR-Sprachen, kommagetrennt (Standard: de,en; PaddleOCR nutzt nur die erste)",
    )
    parser.add_argument(
        "--engine",
        choices=OCR_ENGINES,
        default=DEFAULT_ENGINE,
        help="Texterkennung: paddle oder easyocr (Standard: paddle)",
    )
    parser.add_argument("--voice", help="Name einer installierten Stimme, z. B. Anna oder Hedda")
    parser.add_argument("--no-speak", action="store_true", help="Text nur ausgeben, nicht vorlesen")
    return parser.parse_args()


def main() -> None:
    args = parse_arguments()
    languages = tuple(language.strip() for language in args.languages.split(",") if language.strip())

    if args.download_models:
        TextRecognizer(languages, allow_download=True, engine=args.engine).close()
        model_dir = PADDLE_MODEL_DIR if args.engine == "paddle" else DEFAULT_OCR_MODEL_DIR
        print(f"OCR-Modelle bereit in {model_dir}")
        if args.image is None:
            return

    if args.image is None:
        raise SystemExit("Bitte --image angeben oder --download-models ausfuehren.")

    frame = cv2.imread(str(args.image), cv2.IMREAD_COLOR)
    if frame is None:
        raise SystemExit(f"Bild konnte nicht gelesen werden: {args.image}")

    recognizer = TextRecognizer(languages, engine=args.engine)
    try:
        text = recognizer.read_text(frame)
    finally:
        recognizer.close()
    print(text or "(kein Text erkannt)")
    if text and not args.no_speak:
        speaker = TextSpeaker(args.voice)
        speaker.speak(text)
        try:
            speaker.wait()
        except KeyboardInterrupt:
            speaker.stop()


if __name__ == "__main__":
    main()
