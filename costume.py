import cv2
import numpy as np

from costume_probes import PROBES

MIN_MARGIN = 40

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
    cell = meta["cell"]
    ref_w, ref_h = meta["reference_resolution"]
    panel_w = ref_w // 2
    x0 = int(meta["panel_x"][player_index] * scale_x)
    x1 = int((meta["panel_x"][player_index] + panel_w) * scale_x)
    crop = np.asarray(img.convert("RGB").crop((x0, 0, x1, int(ref_h * scale_y))), dtype=np.uint8)
    grid = cv2.resize(crop, (panel_w // cell, ref_h // cell), interpolation=cv2.INTER_AREA)
    return grid.astype(np.float32)


def detect_costume(img, player_index: int, character: str, scale_x: float, scale_y: float):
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
    sx = meta["search"][0] // meta["cell"]
    sy = meta["search"][1] // meta["cell"]

    probes = np.array(entry["probes"])
    colors = np.array(entry["colors"], dtype=np.float32)

    best = np.full(len(colors), np.inf)
    for dy in range(-sy, sy + 1):
        ys = np.clip(probes[:, 1] + dy, 0, gh - 1)
        for dx in range(-sx, sx + 1):
            xs = np.clip(probes[:, 0] + dx, 0, gw - 1)
            obs = grid[ys, xs]
            dist = np.minimum(np.abs(colors - obs).max(-1), cap).sum(-1)
            best = np.minimum(best, dist)

    order = np.argsort(best)
    index, margin = int(order[0]), float(best[order[1]] - best[order[0]])
    if any(index in pair for pair in entry["weak_pairs"]):
        margin = min(margin, MIN_MARGIN - 1)
    return index, margin
