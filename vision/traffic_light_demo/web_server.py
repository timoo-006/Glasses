"""Webapp fuer Ampel- und Texterkennung.

Der Laptop wertet die Kamera aus. Ein Handy (oder der Laptop selbst) oeffnet
die angezeigte Adresse im Browser. Dort erscheinen Ampelstatus und erkannter
Text, und der Browser spricht die Ansagen. Kamerabilder werden nur im
Arbeitsspeicher verarbeitet und nicht gespeichert.

Start ueber ../start_web.sh bzw. ..\\start_web.bat oder direkt, z. B.:
    python web_server.py --model models/pedestrian_best.pt --model-mode state --esp --ocr
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import queue
import socket
import threading
import time
from collections.abc import Iterator

import cv2
import numpy as np
# Auf Modulebene importiert: FastAPI liest die Typangaben der Routen.
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response, StreamingResponse

import traffic_light_detector as demo
from mode_controls import EspBatteryReader, EspSleepRequest

WEB_DIR = demo.SCRIPT_DIR / "web"
STATIC_FILES = {
    "app.js": "text/javascript; charset=utf-8",
    "style.css": "text/css; charset=utf-8",
}
NO_STORE = {"Cache-Control": "no-store"}
DEFAULT_WEB_PORT = 8000
LOOP_SECONDS = 0.02
STATE_INTERVAL_SECONDS = 0.1
STATE_KEEPALIVE_SECONDS = 1.0
# Livebild der Entwickleransicht; die Hauptansicht am Handy laedt kein Video.
DEFAULT_VIDEO_FPS = 15
MAX_VIDEO_FPS = 30
VIDEO_MAX_WIDTH = 960
VIDEO_JPEG_QUALITY = 70


class BrowserSpeaker:
    """Ersetzt die Sprachausgabe des Laptops: Die Browser lesen den Text vor.

    Jeder Vorlese-Auftrag und jedes Stopp bekommt eine neue Nummer. Die Seite
    vergleicht die Nummern und spricht nur, was neu ist.
    """

    available = True

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._speech_id = 0
        self._text = ""
        self._stop_id = 0

    def speak(self, text: str) -> None:
        if not text.strip():
            return
        with self._lock:
            self._speech_id += 1
            self._text = text

    def stop(self) -> None:
        with self._lock:
            self._stop_id += 1

    def is_speaking(self) -> bool:
        # Ob ein Browser gerade spricht, weiss nur der Browser selbst.
        return False

    def wait(self) -> None:
        pass

    def snapshot(self) -> tuple[int, str, int]:
        with self._lock:
            return self._speech_id, self._text, self._stop_id


class EngineHub:
    """Uebergabe zwischen Erkennungsschleife und Webserver (verschiedene Threads)."""

    def __init__(self, url: str = "") -> None:
        self.url = url
        self.closed = threading.Event()
        self._lock = threading.Lock()
        self._state_json: str | None = None
        self._frame: np.ndarray | None = None
        self._tick = 0
        self._commands: queue.SimpleQueue = queue.SimpleQueue()

    def publish(self, payload: dict, frame: np.ndarray | None) -> None:
        text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        with self._lock:
            self._state_json = text
            self._frame = frame
            self._tick += 1

    def state_json(self) -> str | None:
        with self._lock:
            return self._state_json

    def frame(self) -> tuple[int, np.ndarray | None]:
        with self._lock:
            return self._tick, self._frame

    def command(self, message: object) -> bool:
        """Nimmt nur bekannte Befehle aus dem Browser an."""
        if not isinstance(message, dict):
            return False
        cmd, value = message.get("cmd"), message.get("value")
        if cmd in ("text_read", "text_repeat", "text_stop", "glasses_sleep"):
            value = None
        elif cmd == "mode":
            if value not in ("walk", "drive"):
                return False
        elif cmd == "pause":
            if not isinstance(value, bool):
                return False
        else:
            return False
        self._commands.put((cmd, value))
        return True

    def pending_commands(self) -> Iterator[tuple[str, object]]:
        while True:
            try:
                yield self._commands.get_nowait()
            except queue.Empty:
                return


def apply_command(engine: demo.RecognitionEngine, cmd: str, value: object,
                  sleeper: EspSleepRequest | None = None) -> None:
    if cmd == "glasses_sleep":
        if sleeper is not None:
            sleeper.request()
    elif cmd == "text_read":
        engine.request_text()
    elif cmd == "text_repeat":
        engine.repeat_text()
    elif cmd == "text_stop":
        engine.stop_text()
    elif cmd == "mode":
        engine.set_mode(value)
    elif cmd == "pause":
        engine.set_enabled(not value)


def _rounded(value: float | None, digits: int) -> float | None:
    return None if value is None else round(value, digits)


def state_payload(engine: demo.RecognitionEngine, state: demo.EngineState,
                  speaker: BrowserSpeaker, url: str = "", battery: dict | None = None,
                  sleep: dict | None = None) -> dict:
    """Zustand fuer die Seite; enthaelt keine Bilder."""
    controls = state.controls
    text_reader = engine.text_reader
    text: dict = {"available": text_reader is not None}
    if text_reader is not None:
        speech_id, speech_text, stop_id = speaker.snapshot()
        text.update(
            ready=text_reader.ready,
            busy=text_reader.busy,
            status=text_reader.status,
            lines=[line.text for line in text_reader.last_lines],
            speech_id=speech_id,
            speech_text=speech_text,
            stop_id=stop_id,
        )
    return {
        "type": "state",
        "ampel": {
            "stable": state.stable_color,
            "candidate": state.candidate_color,
            "progress": round(state.confirmation_progress, 2),
        },
        "status": state.status,
        "camera_ok": state.camera_ok,
        "conflict": state.conflict,
        "frame_age": _rounded(state.frame_age, 2),
        "analysis_fps": _rounded(state.analysis_fps, 1),
        "controls": None if controls is None else {"mode": controls.mode, "enabled": controls.enabled},
        "modes_available": engine.modes_available,
        "touch": engine.touch_reader is not None,
        "touch_connected": engine.touch_connected,
        "text": text,
        "battery": battery,
        # Schlaf-Knopf nur mit Brille (ESP-Modus): {"status": Rueckmeldung oder ""}
        "sleep": sleep,
        "url": url,
    }


def encode_jpeg(frame: np.ndarray) -> bytes | None:
    height, width = frame.shape[:2]
    if width > VIDEO_MAX_WIDTH:
        size = (VIDEO_MAX_WIDTH, round(height * VIDEO_MAX_WIDTH / width))
        frame = cv2.resize(frame, size, interpolation=cv2.INTER_AREA)
    success, data = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, VIDEO_JPEG_QUALITY])
    return data.tobytes() if success else None


def create_app(hub: EngineHub, video_fps: float = DEFAULT_VIDEO_FPS) -> FastAPI:
    app = FastAPI(title="Ampel- und Texterkennung", docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/")
    @app.get("/entwickler")
    async def index():
        return FileResponse(WEB_DIR / "index.html", media_type="text/html; charset=utf-8",
                            headers=NO_STORE)

    @app.get("/static/{name}")
    async def static(name: str):
        if name not in STATIC_FILES:
            raise HTTPException(status_code=404)
        return FileResponse(WEB_DIR / name, media_type=STATIC_FILES[name], headers=NO_STORE)

    @app.get("/qr.svg")
    async def qr_code():
        import segno

        svg = segno.make(hub.url or "http://localhost", error="m").svg_inline(
            scale=6, border=2, dark="#000", light="#fff")
        return Response(svg, media_type="image/svg+xml", headers=NO_STORE)

    @app.get("/video.mjpg")
    async def video():
        async def frames():
            interval = 1 / video_fps
            last_tick = -1
            next_send = time.monotonic()
            while not hub.closed.is_set():
                tick, frame = hub.frame()
                if frame is not None and tick != last_tick:
                    last_tick = tick
                    jpeg = await asyncio.to_thread(encode_jpeg, frame)
                    if jpeg is not None:
                        yield (b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                               + str(len(jpeg)).encode() + b"\r\n\r\n" + jpeg + b"\r\n")
                # Fester Takt: Die Zeit fuers Kodieren geht nicht von der Bildrate ab.
                next_send += interval
                delay = next_send - time.monotonic()
                if delay < 0:  # Zu langsam: nicht nachholen, sondern neu ansetzen.
                    next_send, delay = time.monotonic(), 0
                await asyncio.sleep(delay)

        return StreamingResponse(frames(), headers=NO_STORE,
                                 media_type="multipart/x-mixed-replace; boundary=frame")

    @app.websocket("/ws")
    async def websocket_endpoint(websocket: WebSocket):
        await websocket.accept()

        async def send_states():
            last_text, last_sent = None, 0.0
            try:
                while not hub.closed.is_set():
                    text = hub.state_json()
                    now = time.monotonic()
                    if text is not None and (text != last_text or now - last_sent >= STATE_KEEPALIVE_SECONDS):
                        await websocket.send_text(text)
                        last_text, last_sent = text, now
                    await asyncio.sleep(STATE_INTERVAL_SECONDS)
                await websocket.close(code=1001)
            except Exception:
                return  # Verbindung weg; der Empfangsteil beendet sich ebenfalls.

        sender = asyncio.create_task(send_states())
        try:
            while True:
                message = await websocket.receive_text()
                try:
                    hub.command(json.loads(message))
                except ValueError:
                    pass  # Kein JSON: ignorieren.
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            sender.cancel()

    return app


def lan_address() -> str:
    """IPv4-Adresse, unter der das Handy den Laptop im WLAN/Hotspot erreicht."""
    try:
        # Es wird nichts gesendet; das System waehlt nur die passende Schnittstelle.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("10.255.255.255", 1))
            address = probe.getsockname()[0]
            if not address.startswith("127."):
                return address
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            address = info[4][0]
            if not address.startswith("127."):
                return address
    except OSError:
        pass
    return "127.0.0.1"


def print_connect_info(url: str, port: int, window: bool) -> None:
    print()
    print("Webapp bereit. Handy mit demselben WLAN bzw. Hotspot verbinden und oeffnen:")
    print(f"  {url}")
    try:
        import segno

        if os.name == "nt":
            os.system("")  # Farben/Unicode im Windows-Terminal einschalten
        segno.make(url, error="m").terminal(compact=True)
    except Exception:
        print("(Der QR-Code steht auch in der Entwickleransicht.)")
    print(f"Am Laptop: http://localhost:{port}/entwickler  (Livebild und QR-Code)")
    print("Beenden mit Strg+C" + (" oder Q im Kamerafenster." if window else "."))
    print()


def start_server(app, host: str, port: int):
    import uvicorn

    config = uvicorn.Config(app, host=host, port=port, log_level="warning",
                            access_log=False, timeout_graceful_shutdown=2)
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True, name="web-server")
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        if not thread.is_alive() or time.monotonic() > deadline:
            raise SystemExit(f"Webserver konnte Port {port} nicht oeffnen (schon belegt?). "
                             "Anderen Port mit --web-port waehlen.")
        time.sleep(0.05)
    return server, thread


def parse_web_arguments(argv: list[str] | None = None) -> argparse.Namespace:
    parser = demo.build_parser()
    parser.description = "Webapp fuer Ampel- und Texterkennung"
    web = parser.add_argument_group("Webapp")
    web.add_argument("--host", default="0.0.0.0",
                     help="Adresse des Webservers (Standard: 0.0.0.0 = im ganzen WLAN erreichbar)")
    web.add_argument("--web-port", type=int, default=DEFAULT_WEB_PORT,
                     help=f"Port der Webapp (Standard: {DEFAULT_WEB_PORT})")
    web.add_argument("--window", action="store_true",
                     help="Zusaetzlich das OpenCV-Kamerafenster oeffnen")
    web.add_argument("--video-fps", type=float, default=DEFAULT_VIDEO_FPS,
                     help=f"Bildrate des Livebilds in der Entwickleransicht "
                          f"(Standard: {DEFAULT_VIDEO_FPS}, hoechstens {MAX_VIDEO_FPS}). "
                          "Weniger schont ein schwaches WLAN.")
    args = parser.parse_args(argv)
    if not 1 <= args.web_port <= 65535:
        parser.error("--web-port muss zwischen 1 und 65535 liegen")
    if not 1 <= args.video_fps <= MAX_VIDEO_FPS:
        parser.error(f"--video-fps muss zwischen 1 und {MAX_VIDEO_FPS} liegen")
    return demo.validate_arguments(parser, args)


def main() -> None:
    args = parse_web_arguments()
    speaker = BrowserSpeaker()
    # Webapp und Touchpads duerfen beide umschalten; die letzte Aktion gilt.
    engine = demo.RecognitionEngine(args, speaker=speaker, touch_required=False)
    # Ohne Text im Livebild: die Seite zeigt Zustand und Messwerte selbst an.
    engine.show_overlay_text = False
    # Akkustand der Brille; die ESP-Adresse kennt die Engine nach der Suche.
    battery_reader = EspBatteryReader(args.stream) if args.esp is not None and args.stream else None
    sleeper = EspSleepRequest(args.stream) if battery_reader is not None else None
    hub = EngineHub(f"http://{lan_address()}:{args.web_port}")
    server = thread = None
    try:
        server, thread = start_server(create_app(hub, args.video_fps), args.host, args.web_port)
        print_connect_info(hub.url, args.web_port, args.window)
        engine.start()
        if args.window:
            cv2.namedWindow(demo.WINDOW_TITLE, cv2.WINDOW_NORMAL)
        while True:
            for cmd, value in hub.pending_commands():
                apply_command(engine, cmd, value, sleeper)
            state = engine.step()
            now = time.monotonic()
            battery = battery_reader.snapshot(now) if battery_reader else None
            sleep = {"status": sleeper.status(now)} if sleeper else None
            hub.publish(state_payload(engine, state, speaker, hub.url, battery, sleep), state.frame)
            if args.window:
                cv2.imshow(demo.WINDOW_TITLE, state.frame)
                key = cv2.waitKey(20) & 0xFF
                if key in (ord("q"), ord("Q"), 27) or \
                        cv2.getWindowProperty(demo.WINDOW_TITLE, cv2.WND_PROP_VISIBLE) < 1:
                    break
                engine.handle_key(key)
            else:
                time.sleep(LOOP_SECONDS)
    except KeyboardInterrupt:
        pass
    finally:
        engine.release_output()
        hub.closed.set()
        if server is not None:
            server.should_exit = True
        if args.window:
            cv2.destroyAllWindows()
        engine.close()
        if battery_reader is not None:
            battery_reader.close()
        if thread is not None:
            thread.join(timeout=3)
        print("Programm beendet.")


if __name__ == "__main__":
    main()
