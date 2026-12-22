from __future__ import annotations

import base64
import configparser
import importlib
import io
import json
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import cv2  # noqa: F401
import numpy  # noqa: F401
import obsws_python  # noqa: F401
from obsws_python.error import OBSSDKRequestError
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE_CONFIG = ROOT / "core" / "config.ini.example"

LAUNCH = """
import json, runpy, sys, types
from unittest.mock import MagicMock

sys.path[:0] = [{work!r}, {root!r}]
readers = []

class Reader:
    def __init__(self, **kwargs):
        readers.append(1)

class Server:
    async def __aenter__(self):
        return self
    async def __aexit__(self, *args):
        return False

import websockets
websockets.serve = lambda *args, **kwargs: Server()
sys.modules["paddleocr"] = types.SimpleNamespace(PaddleOCR=Reader)
import core
for name in ("paddle_bootstrap", "broadcast", "dialog"):
    stub = MagicMock()
    sys.modules["core." + name] = stub
    setattr(core, name, stub)
import obsws_python
obsws_python.ReqClient = lambda **kwargs: types.SimpleNamespace(
    get_source_screenshot=lambda **kw: types.SimpleNamespace(image_data={image!r}),
    disconnect=lambda: None)
try:
    runpy.run_module("core.core", run_name="__main__", alter_sys=True)
finally:
    print("RESULT " + json.dumps(dict(readers=len(readers))), flush=True)
"""

ROUTINES = """
import core.core as core
client_name = "stub"
payload = {"state": None}
polls = 0

def probe(payload, img, scale_x, scale_y):
    global polls
    polls += 1
    core.print_with_time("DETECTION_LINE", polls)
    if polls == 3:
        raise SystemExit(0)

states_to_functions = {None: [probe]}
"""


class StillLooping(BaseException):
    pass


def _image_data():
    buf = io.BytesIO()
    Image.new("RGB", (16, 9)).save(buf, "webp")
    return "data:image/webp;base64," + base64.b64encode(buf.getvalue()).decode()


class LaunchTests(unittest.TestCase):
    def test_launch_uses_one_core_module(self):
        with tempfile.TemporaryDirectory() as work:
            (Path(work) / "routines.py").write_text(ROUTINES, encoding="utf-8")
            (Path(work) / "config.ini").write_text(textwrap.dedent("""\
                [settings]
                server_port = 6565
                capture_mode = obs
                refresh_rate = 0.01
                [obs]
                source_title = stub
                """), encoding="utf-8")
            code = LAUNCH.format(work=work, root=str(ROOT), image=_image_data())
            done = subprocess.run(
                [sys.executable, "-B", "-c", code], cwd=work,
                capture_output=True, text=True, timeout=40)
            output = done.stdout + done.stderr
            results = [ln for ln in done.stdout.splitlines() if ln.startswith("RESULT ")]
            self.assertTrue(results, output)
            self.assertEqual(json.loads(results[0][7:])["readers"], 1, output)
            logs = "".join(
                p.read_text(encoding="utf-8") for p in Path(work).glob("logs/*.log"))
            self.assertEqual(logs.count("DETECTION_LINE"), 3, output)


class CaptureTests(unittest.TestCase):
    def setUp(self):
        real_read = configparser.ConfigParser.read
        modules = patch.dict(sys.modules)
        modules.start()
        self.addCleanup(modules.stop)
        for name in list(sys.modules):
            if name in ("core", "routines") or name.startswith("core."):
                del sys.modules[name]
        sys.modules["paddleocr"] = MagicMock()
        sys.modules["core.paddle_bootstrap"] = MagicMock()
        sys.modules["routines"] = MagicMock()
        with patch.object(configparser.ConfigParser, "read",
                          lambda cfg, *a, **k: real_read(cfg, EXAMPLE_CONFIG, encoding="utf-8")):
            self.core = importlib.import_module("core.core")
        self.core.capture_mode = "obs"
        self.core.print_with_time = MagicMock()
        self.clock = 100.0
        clock = patch.object(self.core.time, "monotonic", lambda: self.clock)
        clock.start()
        self.addCleanup(clock.stop)
        self.good = SimpleNamespace(image_data=_image_data())

    def _client(self, *responses):
        client = MagicMock()
        client.get_source_screenshot.side_effect = [*responses, StillLooping]
        return client

    def _connect(self, *clients):
        patcher = patch.object(self.core.obsws, "ReqClient", side_effect=list(clients))
        self.addCleanup(patcher.stop)
        return patcher.start()

    def test_dropout_reconnects_on_next_poll(self):
        dead, fresh = self._client(OSError("dropped")), self._client(self.good)
        connect = self._connect(dead, fresh)
        payload = {"state": "in_game"}
        self.assertIsNone(self.core.capture_screen(payload)[0])
        dead.disconnect.assert_called_once()
        self.clock += 0.5
        self.assertEqual(self.core.capture_screen(payload)[0].size, (16, 9))
        self.assertEqual(connect.call_count, 2)
        self.assertEqual(payload["state"], "in_game")

    def test_long_outage_clears_state_and_logs_once(self):
        self._connect(*[OSError("refused")] * 30)
        payload = {"state": "in_game"}
        for _ in range(30):
            self.core.capture_screen(payload)
            self.clock += 0.5
        self.assertIsNone(payload["state"])
        self.assertEqual(self.core.print_with_time.call_count, 1)

    def test_changed_failure_reason_is_logged_once_each(self):
        missing = OBSSDKRequestError("GetSourceScreenshot", 600, "no source")
        client = self._client(missing, missing, self.good, missing)
        self._connect(OSError("wrong password"), OSError("wrong password"), client)
        for _ in range(6):
            self.core.capture_screen({"state": None})
        lines = [call.args[0] for call in self.core.print_with_time.call_args_list]
        self.assertEqual(len(lines), 4, lines)
        self.assertIn("wrong password", lines[0])
        self.assertIn("no source", lines[1])
        self.assertIn("working again", lines[2])
        self.assertIn("no source", lines[3])

    def test_request_error_keeps_connection(self):
        client = self._client(OBSSDKRequestError("GetSourceScreenshot", 600, "missing"), self.good)
        connect = self._connect(client)
        payload = {"state": "in_game"}
        self.assertIsNone(self.core.capture_screen(payload)[0])
        self.assertIsNotNone(self.core.capture_screen(payload)[0])
        self.assertEqual(connect.call_count, 1)

    def test_missing_game_window_returns(self):
        self.core.capture_mode = "game"
        payload = {"state": "in_game"}
        with patch.object(self.core.gw, "getWindowsWithTitle", side_effect=[[], [], StillLooping]):
            for _ in range(2):
                self.assertIsNone(self.core.capture_screen(payload)[0])
        self.assertIsNone(payload["state"])
        self.assertEqual(self.core.print_with_time.call_count, 1)

    def test_loop_skips_detectors_without_a_frame(self):
        detector = MagicMock()
        frames = [(None, 1.0, 1.0), (self.good, 1.0, 1.0), StillLooping]
        with patch.object(self.core, "capture_screen", side_effect=frames), \
                patch.object(self.core.time, "sleep"), \
                self.assertRaises(StillLooping):
            self.core.run_detection_loop({None: [detector]}, {"state": None})
        detector.assert_called_once()


if __name__ == "__main__":
    unittest.main()
