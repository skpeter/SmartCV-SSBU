"""In-game GAME! outline + stock-take gates. Stubs Paddle so import stays offline."""
from __future__ import annotations

import configparser
import importlib
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
from PIL import Image

FIXTURES = Path(__file__).resolve().parent / "fixtures"
GAME_END = FIXTURES / "game_end_game.jpg"
STOCK_TAKE = FIXTURES / "stock_take_2_1.jpg"


def _stub_paddle_modules():
    """Install cheap stand-ins before core constructs a real PaddleOCR."""
    stubs = {
        "paddleocr": MagicMock(),
        "paddle": MagicMock(),
        "paddlex": MagicMock(),
    }
    saved = {name: sys.modules.get(name) for name in stubs}
    sys.modules.update(stubs)
    return saved


def _restore_modules(saved):
    for name, mod in saved.items():
        if mod is None:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = mod


class InGameDetectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._saved = _stub_paddle_modules()
        # Drop cached core/routines so stubs apply to a fresh import.
        for name in list(sys.modules):
            if name == "routines" or name == "core" or name.startswith("core."):
                del sys.modules[name]
        with patch("core.paddle_bootstrap.ensure_paddle", lambda: None):
            # ensure_paddle is called inside core before we can patch the
            # attribute on an already-loading module; patch via stubbed import.
            pass
        # Pre-insert a fake paddle_bootstrap that no-ops ensure_paddle.
        fake_pb = MagicMock()
        fake_pb.ensure_paddle = lambda: None
        sys.modules["core.paddle_bootstrap"] = fake_pb
        sys.modules["paddle_bootstrap"] = fake_pb
        example_cfg = Path(__file__).resolve().parent.parent / "core" / "config.ini.example"
        real_read = configparser.ConfigParser.read

        def read_with_example(self, filenames, encoding=None):
            real_read(self, example_cfg, encoding="utf-8")
            return real_read(self, filenames, encoding=encoding)

        with patch.object(configparser.ConfigParser, "read", read_with_example):
            import routines as routines_mod  # noqa: WPS433
            import core.core as core_mod  # noqa: WPS433
        cls.routines = routines_mod
        cls.core = core_mod

    @classmethod
    def tearDownClass(cls):
        for name in list(sys.modules):
            if name == "routines" or name == "core" or name.startswith("core."):
                del sys.modules[name]
        _restore_modules(cls._saved)
        # Reload paddle_bootstrap / ocr_parse for sibling tests if needed.
        importlib.invalidate_caches()

    def setUp(self):
        self.routines._reset_in_game_detection_state()
        self.routines.payload["state"] = "in_game"
        for player in self.routines.payload["players"]:
            player["stocks"] = 3
            player["damage"] = None

    def _scales(self, img: Image.Image):
        w, h = img.size
        return w / self.routines.base_width, h / self.routines.base_height

    def test_game_end_outline_hits_capture_fixture(self):
        img = Image.open(GAME_END).convert("RGB")
        sx, sy = self._scales(img)
        stats = self.routines.end_outline_scan(img, sx, sy)
        self.assertTrue(stats["hit"], msg=stats)

    def test_game_end_outline_survives_darker_whites(self):
        """Regression: outline whites near ~229 fail at the old 220 floor."""
        import numpy as np

        img = Image.open(GAME_END).convert("RGB").resize((1920, 1080))
        arr = np.clip(np.array(img).astype(np.int16) - 20, 0, 255).astype(np.uint8)
        dimmed = Image.fromarray(arr)
        stats = self.routines.end_outline_scan(dimmed, 1.0, 1.0)
        self.assertTrue(stats["hit"], msg=stats)

    def test_stock_dash_region_matches_capture_fixture(self):
        img = Image.open(STOCK_TAKE).convert("RGB")
        sx, sy = self._scales(img)
        region = (
            int(910 * sx),
            int(450 * sy),
            int(100 * sx),
            int(35 * sy),
        )
        conf = self.core.get_color_match_in_region(img, region, (255, 255, 255), 0.15)
        self.assertGreaterEqual(conf, 0.9)

    def test_failed_stock_ocr_rearms_while_dash_stays(self):
        img = Image.open(STOCK_TAKE).convert("RGB")
        sx, sy = self._scales(img)
        payload = self.routines.payload

        with patch.object(self.routines, "_apply_stock_ocr", return_value=None) as apply_ocr:
            # Poll 1: dash queues OCR
            self.routines.detect_taken_stock(payload, img, sx, sy)
            self.assertIsNotNone(self.routines.pending_stock_ocr)
            self.assertFalse(self.routines.stock_event_armed)

            # Poll 2: OCR fails → must re-arm and queue again on same dash
            self.routines.detect_taken_stock(payload, img, sx, sy)
            apply_ocr.assert_called()
            self.assertIsNotNone(
                self.routines.pending_stock_ocr,
                "failed OCR should re-queue while dash is still visible",
            )

        # Successful OCR should leave the event disarmed until dash leaves
        with patch.object(self.routines, "_apply_stock_ocr", return_value=[2, 1]):
            self.routines.detect_taken_stock(payload, img, sx, sy)
            self.assertIsNone(self.routines.pending_stock_ocr)
            self.assertFalse(self.routines.stock_event_armed)

    def test_costume_retries_stop_when_the_versus_screen_leaves(self):
        routines = self.routines
        for player in routines.payload["players"]:
            player["character"] = "Mario"
        self.addCleanup(lambda: [p.update(character=None) for p in routines.payload["players"]])
        routines.costume_pending.clear()
        routines.costume_pending.update({0, 1})
        blank = Image.new("RGB", (1920, 1080))
        with patch.object(routines, "costume_attempts", 0), \
                patch.object(routines, "read_costumes") as read, \
                patch.object(routines, "versus_screen_visible", side_effect=[True, False, True]):
            for calls in (1, 1, 1):
                routines.detect_versus_screen(routines.payload, blank, 1.0, 1.0)
                self.assertEqual(read.call_count, calls)
        self.assertFalse(routines.costume_pending)

    def _stage_select_frame(self):
        img = Image.new("RGB", (1920, 1080))
        img.paste((85, 98, 107), (590, 692, 602, 704))
        img.paste((180, 5, 5), (1836, 48, 1848, 60))
        return img

    def test_one_stage_select_frame_does_not_end_the_match(self):
        payload = self.routines.payload
        payload["stage"] = "Smashville"
        blank = Image.new("RGB", (1920, 1080))
        for img in (self._stage_select_frame(), blank, self._stage_select_frame(), blank):
            self.routines.detect_stage_select_screen(payload, img, 1.0, 1.0)
            self.assertEqual(payload["state"], "in_game")
            self.assertEqual(payload["stage"], "Smashville")

    def test_two_stage_select_polls_leave_the_match(self):
        payload = self.routines.payload
        for _ in range(2):
            self.routines.detect_stage_select_screen(
                payload, self._stage_select_frame(), 1.0, 1.0)
        self.assertEqual(payload["state"], "stage_select")

    def test_stage_select_is_immediate_outside_a_match(self):
        payload = self.routines.payload
        for state in (None, "character_select", "game_end"):
            with self.subTest(state=state):
                payload["state"] = state
                self.routines.detect_stage_select_screen(
                    payload, self._stage_select_frame(), 1.0, 1.0)
                self.assertEqual(payload["state"], "stage_select")

    def _name_area(self, filename, player_index):
        img = Image.open(FIXTURES / filename)
        x = (110, 1070)[player_index]
        return np.asarray(self.routines._name_text_only(img, x, 10, 870, 120)).max(axis=2)

    def test_series_logo_is_removed(self):
        for filename, player_index, logo_x in (
                ("name_yoshi_ken.webp", 1, 690),
                ("name_banjo_isabelle.webp", 0, 710),
                ("name_banjo_isabelle.webp", 1, 640),
                ("name_ganondorf_piranha.webp", 0, 710),
                ("name_ganondorf_piranha.webp", 1, 630)):
            with self.subTest(filename=filename, player=player_index + 1):
                self.assertLess((self._name_area(filename, player_index)[:, logo_x:] > 128).mean(), 0.01)

    def test_name_is_kept_where_it_covers_the_logo(self):
        for filename, columns in (
                ("name_banjo_isabelle.webp", (665, 700)),
                ("name_ganondorf_piranha.webp", (640, 700))):
            with self.subTest(filename=filename):
                self.assertGreater((self._name_area(filename, 0)[:, slice(*columns)] > 200).mean(), 0.15)


if __name__ == "__main__":
    unittest.main()
