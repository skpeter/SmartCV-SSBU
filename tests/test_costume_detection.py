"""VS screen costume detection (costume.py) on real 720p VS screens."""
from __future__ import annotations

import time
import unittest
from pathlib import Path

from PIL import Image

import costume

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _detect(fixture, player_index, character):
    img = Image.open(FIXTURES / fixture).convert("RGB")
    return costume.detect_costume(img, player_index, character, img.width / 1920, img.height / 1080)


class CostumeDetectionTest(unittest.TestCase):
    def test_zelda_mirror_match(self):
        self.assertEqual(_detect("vs_zelda_zelda.webp", 0, "Zelda")[0], 0)
        self.assertEqual(_detect("vs_zelda_zelda.webp", 1, "Zelda")[0], 1)

    def test_lucina_confident(self):
        index, margin = _detect("vs_lucina_mewtwo.webp", 0, "Lucina")
        self.assertEqual(index, 6)
        self.assertGreaterEqual(margin, costume.MIN_MARGIN)

    def test_mewtwo_wrong_guess_is_low_confidence(self):
        # Mewtwo's costumes differ mostly in the tail/belly, which sit in the
        # bottom fog; the detector must not be confident about a wrong answer.
        index, margin = _detect("vs_lucina_mewtwo.webp", 1, "Mewtwo")
        if index != 2:
            self.assertLess(margin, costume.MIN_MARGIN)

    def test_unknown_and_mii_characters(self):
        self.assertEqual(_detect("vs_zelda_zelda.webp", 0, "Mii Brawler"), (None, 0))
        self.assertEqual(_detect("vs_zelda_zelda.webp", 0, None), (None, 0))
        self.assertFalse(costume.is_supported("Mii Gunner"))
        self.assertTrue(costume.is_supported("Pokémon Trainer"))
        self.assertTrue(costume.is_supported("Alex"))

    def test_is_cheap(self):
        img = Image.open(FIXTURES / "vs_zelda_zelda.webp").convert("RGB")
        start = time.perf_counter()
        for _ in range(20):
            costume.detect_costume(img, 0, "Zelda", img.width / 1920, img.height / 1080)
        self.assertLess((time.perf_counter() - start) / 20, 0.05)


if __name__ == "__main__":
    unittest.main()
