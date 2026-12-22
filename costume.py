from itertools import combinations

import cv2
import numpy as np

from costume_probes import PROBES

MIN_MARGIN = 40
MAX_PROBE_ERROR = 24
HAZE = np.array((0.06, 0.035, 0.045), dtype=np.float32)
FOG = np.array((0.085, 0.055, 0.04), dtype=np.float32)
FOG_ROWS = (640, 832)
LOW_FOG = 0.5
MIN_UPPER_PROBES = 6
LOW_FOG_ROWS = (840, 1072)
LOW_FOG_LEVELS = (1.0, 0.5, 0.0)
KOOPALING_ROY = "Roy*"

_ALIASES = {
    "Larry": "koopajr", "Wendy": "koopajr", "Lemmy": "koopajr",
    "Iggy": "koopajr", "Morton": "koopajr", "Ludwig": "koopajr",
    "Alex": "pickel", "Enderman": "pickel", "Zombie": "pickel",
    "Alph": "pikmin", KOOPALING_ROY: "koopajr",
}

_NAME_COSTUMES = {
    "bowser jr.": (0,), "larry": (1,), "roy*": (2,), "wendy": (3,), "iggy": (4,),
    "morton": (5,), "lemmy": (6,), "ludwig": (7,),
    "steve": (0, 2, 4), "alex": (1, 3, 5), "zombie": (6,), "enderman": (7,),
    "olimar": (0, 1, 2, 3), "alph": (4, 5, 6, 7),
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


def default_costume(character: str) -> int:
    return _NAME_COSTUMES.get((character or "").lower(), (0,))[0]


def _probe_colors(entry, cell, low_fog=1.0):
    colors = np.array([[color or (np.nan,) * 3 for color in row] for row in entry["colors"]],
                      dtype=np.float32)
    rows = np.array(entry["probes"])[:, 1] * cell
    fog = np.clip((rows - FOG_ROWS[0]) / (FOG_ROWS[1] - FOG_ROWS[0]), 0, 1)
    low = np.clip((rows - LOW_FOG_ROWS[0]) / (LOW_FOG_ROWS[1] - LOW_FOG_ROWS[0]), 0, 1)
    return colors + (255 - colors) * (HAZE + FOG * fog[:, None] + LOW_FOG * low_fog * low[:, None])


def _color_cost(colors, seen, meta):
    dist = np.minimum(np.abs(colors - seen).max(-1), meta["cap"])
    return np.where(np.isnan(dist), meta["clear_cost"], dist).sum(-1)


def _weak_pair_unclear(entry, colors, scores, index, meta):
    for pair in entry["weak_pairs"]:
        if index not in pair:
            continue
        other = pair[0] if pair[1] == index else pair[1]
        both_clear = np.isnan(colors[[index, other]]).any(-1).all(0).sum()
        separation = _color_cost(colors[index], colors[other], meta) - both_clear * meta["clear_cost"]
        if scores[other] - scores[index] < separation / 2:
            return True
    return False


def _panel_grid(img, player_index, scale_x, scale_y, meta):
    cell = meta["cell"]
    ref_w, ref_h = meta["reference_resolution"]
    panel_w = ref_w // 2
    x0 = int(meta["panel_x"][player_index] * scale_x)
    x1 = int((meta["panel_x"][player_index] + panel_w) * scale_x)
    crop = np.asarray(img.convert("RGB").crop((x0, 0, x1, int(ref_h * scale_y))), dtype=np.uint8)
    grid = cv2.resize(crop, (panel_w // cell, ref_h // cell), interpolation=cv2.INTER_AREA)
    return grid.astype(np.float32)


def _without_low_probes(entry, meta):
    keep = [i for i, (_, y) in enumerate(entry["probes"]) if y * meta["cell"] < LOW_FOG_ROWS[0]]
    if len(keep) == len(entry["probes"]) or len(keep) < MIN_UPPER_PROBES:
        return None
    return {
        "probes": [entry["probes"][i] for i in keep],
        "colors": [[row[i] for i in keep] for row in entry["colors"]],
        "weak_pairs": list(combinations(range(len(entry["colors"])), 2)),
    }


def _score(grid, entry):
    meta = PROBES["meta"]
    gh, gw = grid.shape[:2]
    sx = meta["search"][0] // meta["cell"]
    sy = meta["search"][1] // meta["cell"]

    probes = np.array(entry["probes"])
    foggy = (probes[:, 1] * meta["cell"] >= LOW_FOG_ROWS[0]).any()
    levels = LOW_FOG_LEVELS if foggy else LOW_FOG_LEVELS[:1]
    shades = np.stack([_probe_colors(entry, meta["cell"], level) for level in levels])
    colors = shades[0]
    best = np.full(len(colors), np.inf)
    for dy in range(-sy, sy + 1):
        ys = np.clip(probes[:, 1] + dy, 0, gh - 1)
        for dx in range(-sx, sx + 1):
            xs = np.clip(probes[:, 0] + dx, 0, gw - 1)
            best = np.minimum(best, _color_cost(shades, grid[ys, xs], meta).min(0))
    clear = np.isnan(colors).any(-1).sum(-1)
    errors = (best - clear * meta["clear_cost"]) / np.maximum(len(probes) - clear, 1)
    return best, errors, colors


def resolve_character(img, player_index: int, character: str, scale_x: float, scale_y: float):
    if character != "Roy":
        return character
    grid = _panel_grid(img, player_index, scale_x, scale_y, PROBES["meta"])
    _, fighter, _ = _score(grid, PROBES["characters"]["roy"])
    _, koopaling, _ = _score(grid, PROBES["characters"]["koopajr"])
    if koopaling[2] <= MAX_PROBE_ERROR and koopaling[2] < fighter.min():
        return KOOPALING_ROY
    return character


def _read(grid, entry, allowed):
    best, errors, colors = _score(grid, entry)
    best[[i for i in range(len(best)) if i not in allowed]] = np.inf
    order = np.argsort(best)
    index, margin = int(order[0]), float(best[order[1]] - best[order[0]])
    if (errors[index] > MAX_PROBE_ERROR
            or _weak_pair_unclear(entry, colors, best, index, PROBES["meta"])):
        margin = min(margin, MIN_MARGIN - 1)
    return index, margin, errors[index]


def detect_costume(img, player_index: int, character: str, scale_x: float, scale_y: float):
    if not is_supported(character):
        return None, 0
    code = _name_to_code[character.lower()]
    entry = PROBES["characters"][code]
    allowed = _NAME_COSTUMES.get(character.lower(), range(len(entry["colors"])))
    if len(allowed) == 1:
        return allowed[0], float("inf")

    grid = _panel_grid(img, player_index, scale_x, scale_y, PROBES["meta"])
    index, margin, error = _read(grid, entry, allowed)
    upper = _without_low_probes(entry, PROBES["meta"])
    if error > MAX_PROBE_ERROR and upper:
        index, margin, _ = _read(grid, upper, allowed)
    return index, margin
