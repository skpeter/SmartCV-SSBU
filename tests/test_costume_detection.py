from __future__ import annotations

import time
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

import costume

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _detect(fixture, player_index, character):
    img = Image.open(FIXTURES / fixture).convert("RGB")
    return costume.detect_costume(img, player_index, character, img.width / 1920, img.height / 1080)


def _painted(entry, index, noise=0):
    grid = np.full((135, 120, 3), 128.0)
    colors = costume._probe_colors(entry, costume.PROBES["meta"]["cell"])[index]
    for (x, y), color in zip(entry["probes"], colors):
        if not np.isnan(color).any():
            grid[y, x] = color
    grid += np.random.default_rng(index).uniform(-noise, noise, grid.shape)
    panel = np.clip(grid, 0, 255).astype(np.uint8).repeat(8, 0).repeat(8, 1)
    return Image.fromarray(np.concatenate([panel, panel], axis=1))


class CostumeDetectionTest(unittest.TestCase):
    def test_painted_costumes_are_never_confidently_wrong(self):
        confident = {}
        for entry in costume.PROBES["characters"].values():
            name = entry["names"][0]
            allowed = costume._NAME_COSTUMES.get(name.lower(), range(8))
            for index in allowed:
                for noise in (0, 12):
                    found, margin = costume.detect_costume(
                        _painted(entry, index, noise), 0, name, 1.0, 1.0)
                    if margin >= costume.MIN_MARGIN:
                        self.assertEqual(found, index, (name, noise))
                        confident.setdefault(name, set()).add(index)
        self.assertEqual(confident["Cloud"], set(range(8)))
        self.assertEqual(confident["Jigglypuff"], set(range(8)))
        self.assertEqual(confident["Mario"], set(range(8)))

    def test_real_versus_screens(self):
        for fixture, player_index, character, expected in (
                ("vs_sora_pichu.webp", 1, "Pichu", 4),
                ("vs_cloud_jigglypuff.webp", 0, "Cloud", 1),
                ("vs_alex_alph.webp", 0, "Alex", 1),
                ("vs_alex_alph.webp", 1, "Alph", 4),
                ("vs_roy_roy.webp", 0, "Roy", 0),
                ("vs_terry_wolf.webp", 0, "Terry", 0),
                ("vs_terry_wolf.webp", 1, "Wolf", 4),
                ("vs_bowser_byleth.webp", 0, "Bowser", 0),
                ("vs_bowser_byleth.webp", 1, "Byleth", 4),
                ("vs_bowser_sephiroth.webp", 1, "Sephiroth", 2),
                ("vs_sephiroth_sheik.webp", 0, "Sephiroth", 7),
                ("vs_mewtwo_samus.webp", 0, "Mewtwo", 6),
                ("vs_lucina_mewtwo.webp", 1, "Mewtwo", 2),
                ("vs_sora_sheik.webp", 0, "Sora", 2),
                ("vs_pichu_banjo.webp", 0, "Pichu", 7)):
            with self.subTest(character=character):
                index, margin = _detect(fixture, player_index, character)
                self.assertEqual(index, expected)
                self.assertGreaterEqual(margin, costume.MIN_MARGIN)

    def test_close_costumes_are_the_best_guess(self):
        self.assertEqual(_detect("vs_cloud_jigglypuff.webp", 1, "Jigglypuff")[0], 7)
        self.assertEqual(_detect("vs_sora_pichu.webp", 0, "Sora")[0], 7)
        self.assertEqual(_detect("vs_lucina_mewtwo.webp", 1, "Mewtwo")[0], 2)

    def test_koopaling_roy_is_told_apart_from_the_fighter(self):
        img = Image.open(FIXTURES / "vs_roy_roy.webp").convert("RGB")
        scale = img.width / 1920, img.height / 1080
        self.assertEqual(costume.resolve_character(img, 0, "Roy", *scale), "Roy")
        self.assertEqual(costume.resolve_character(img, 1, "Roy", *scale), "Roy*")
        self.assertEqual(costume.resolve_character(img, 1, "Wendy", *scale), "Wendy")
        self.assertEqual(costume.detect_costume(img, 1, "Roy*", *scale)[0], 2)
        blank = Image.new("RGB", (1920, 1080))
        self.assertEqual(costume.resolve_character(blank, 0, "Roy", 1.0, 1.0), "Roy")

    def test_a_fighter_that_does_not_match_is_never_confident(self):
        for fixture in ("vs_roy_roy.webp", "vs_alex_alph.webp"):
            for character in ("Zelda", "Mario", "Pikachu", "Cloud"):
                self.assertLess(_detect(fixture, 1, character)[1], costume.MIN_MARGIN)

    def test_names_that_are_costumes(self):
        blank = Image.new("RGB", (1920, 1080))
        for name, index in {
                "Bowser Jr.": 0, "Larry": 1, "Wendy": 3, "Iggy": 4, "Morton": 5,
                "Lemmy": 6, "Ludwig": 7, "Zombie": 6, "Enderman": 7}.items():
            with self.subTest(name=name):
                found, margin = costume.detect_costume(blank, 0, name, 1.0, 1.0)
                self.assertEqual(found, index)
                self.assertGreaterEqual(margin, costume.MIN_MARGIN)

    def test_shared_fighters_only_report_their_own_costumes(self):
        for code, names in {"pickel": ("Steve", "Alex"), "pikmin": ("Olimar", "Alph")}.items():
            entry = costume.PROBES["characters"][code]
            for name in names:
                allowed = costume._NAME_COSTUMES[name.lower()]
                for index in range(8):
                    found, _ = costume.detect_costume(_painted(entry, index), 0, name, 1.0, 1.0)
                    self.assertIn(found, allowed)
                    if index in allowed:
                        self.assertEqual(found, index)

    def test_default_costumes(self):
        self.assertEqual(costume.default_costume("Alex"), 1)
        self.assertEqual(costume.default_costume("Alph"), 4)
        self.assertEqual(costume.default_costume("Roy"), 0)
        self.assertEqual(costume.default_costume(None), 0)

    def test_zelda_mirror_match(self):
        self.assertEqual(_detect("vs_zelda_zelda.webp", 0, "Zelda")[0], 0)
        self.assertEqual(_detect("vs_zelda_zelda.webp", 1, "Zelda")[0], 1)

    def test_lucina_confident(self):
        index, margin = _detect("vs_lucina_mewtwo.webp", 0, "Lucina")
        self.assertEqual(index, 6)
        self.assertGreaterEqual(margin, costume.MIN_MARGIN)

    def test_mewtwo_wrong_guess_is_low_confidence(self):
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
