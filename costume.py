"""Costume (colour slot) detection on the VS screen.

Probe points per character are generated offline by
tools/build_costume_probes.py from the StreamHelperAssets VS renders and stored
in costume_probes.py. At runtime each player's panel is downscaled to the
same coarse grid the builder used, and the probes are compared against the 8
costume colours, trying a small range of render offsets shared by all probes.
That's about 300 numpy lookups per player.
"""
import cv2
import numpy as np

from costume_probes import PROBES

# Below this margin the runner-up costume is too close to call. Tuned on
# synthetic VS screens: >=40 gave 99.9% correct while rejecting ~4% of reads,
# mostly characters whose costumes differ only in small details.
MIN_MARGIN = 40

# Names the OCR can return that share another fighter's renders.
_ALIASES = {
    "Larry": "koopajr", "Wendy": "koopajr", "Lemmy": "koopajr",
    "Iggy": "koopajr", "Morton": "koopajr", "Ludwig": "koopajr",
    "Alex": "pickel", "Enderman": "pickel", "Zombie": "pickel",
    "Alph": "pikmin",
}

_name_to_code = {}
for _code, _entry in PROBES["characters"].items():
    for _name in _entry["names"]:
        _name_to_code[_name.lower()] = _code
for _name, _code in _ALIASES.items():
    _name_to_code.setdefault(_name.lower(), _code)


def is_supported(character: str) -> bool:
    code = _name_to_code.get((character or "").lower())
    return bool(code and PROBES["characters"][code]["probes"])


def _panel_grid(img, player_index, scale_x, scale_y, meta):
    """Downscale one player's panel to the builder's cell grid (RGB float)."""
    cell = meta["cell"]
    ref_w, ref_h = meta["reference_resolution"]
    panel_w = ref_w // 2
    x0 = int(meta["panel_x"][player_index] * scale_x)
    x1 = int((meta["panel_x"][player_index] + panel_w) * scale_x)
    crop = np.asarray(img.convert("RGB").crop((x0, 0, x1, int(ref_h * scale_y))), dtype=np.uint8)
    grid = cv2.resize(crop, (panel_w // cell, ref_h // cell), interpolation=cv2.INTER_AREA)
    return grid.astype(np.float32)


def detect_costume(img, player_index: int, character: str, scale_x: float, scale_y: float):
    """Return (costume_index 0-7, margin) for a player on the VS screen, or (None, 0).

    costume_index matches StreamHelperAssets' file suffix (_00 .. _07), i.e.
    the in-game colour slot minus one. margin is how much worse the runner-up
    costume scored; below MIN_MARGIN the read should not be trusted.
    """
    if not character:
        return None, 0
    code = _name_to_code.get(character.lower())
    entry = PROBES["characters"].get(code) if code else None
    if not entry or not entry["probes"]:
        return None, 0

    meta = PROBES["meta"]
    cap = meta["cap"]
    grid = _panel_grid(img, player_index, scale_x, scale_y, meta)
    gh, gw = grid.shape[:2]
    search = entry.get("search", meta["search"])   # tighter for fighters with a measured position
    sx = search[0] // meta["cell"]
    sy = search[1] // meta["cell"]

    probes = np.array(entry["probes"])                     # (P, 2) as x, y
    colors = np.array(entry["colors"], dtype=np.float32)   # (8, P, 3)

    best = np.full(len(colors), np.inf)
    for dy in range(-sy, sy + 1):
        ys = np.clip(probes[:, 1] + dy, 0, gh - 1)
        for dx in range(-sx, sx + 1):
            xs = np.clip(probes[:, 0] + dx, 0, gw - 1)
            obs = grid[ys, xs]                                       # (P, 3)
            dist = np.minimum(np.abs(colors - obs).max(-1), cap).sum(-1)  # (8,)
            best = np.minimum(best, dist)

    order = np.argsort(best)
    index, margin = int(order[0]), float(best[order[1]] - best[order[0]])
    # The builder lists costume pairs its probes can't reliably tell apart for
    # this fighter; never report a confident read for a costume in one of them.
    if any(index in pair for pair in entry["weak_pairs"]):
        margin = min(margin, MIN_MARGIN - 1)
    return index, margin
