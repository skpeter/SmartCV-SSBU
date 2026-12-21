"""Offline builder for costume_probes.json (VS screen costume detection).

Each StreamHelperAssets VS render is projected into 1080p VS-screen panel
space on a coarse grid (one cell = CELL x CELL px). For every character, a
handful of probe cells is chosen greedily so that, when the runtime compares
the probes against all 8 costumes with every allowed render offset, the wrong
costumes always score clearly worse than the right one.

Usage:
    python tools/build_costume_probes.py <StreamHelperAssets>/games/ssbu [costume_probes.py]

Needs opencv-python, numpy and scipy (scipy is only needed for this offline step).
Takes a few minutes. Characters whose costumes can't be fully separated are
listed with their weak pairs; the runtime reports those through a low margin.
"""
import json
import os
import sys

import cv2
import numpy as np
from scipy.ndimage import maximum_filter, minimum_filter

# --- Placement model (1080p, coordinates local to one player's 960px panel) ---
# Renders are drawn at native size * rescaling_factor, with their eyesight point
# near EYE_ANCHOR plus a fixed per-fighter offset. VS_OFFSETS holds the offsets
# measured on real VS screens (same in every frame of a fighter); those fighters
# get a tight search. Unmeasured fighters use the wide search instead.
EYE_ANCHOR = (457, 419)
SEARCH_X, SEARCH_Y = 40, 16           # unmeasured fighters
TIGHT_SEARCH = 16                     # measured fighters, both axes
VS_OFFSETS = {
    'captain': (8, -4), 'dolly': (2, 38), 'donkey': (62, -16), 'edge': (-82, 1),
    'falco': (40, 40), 'gaogaen': (17, 1), 'gekkouga': (-22, 36), 'ike': (38, 11),
    'jack': (10, 41), 'kamui': (-2, -7), 'kirby': (108, 16), 'koopa': (64, -8),
    'link': (-1, -12), 'lucina': (30, -7), 'luigi': (100, -12), 'mewtwo': (9, 1),
    'ness': (37, 27), 'pickel': (75, -23), 'reflet': (-30, 12), 'richter': (-5, -21),
    'robot': (86, -27), 'roy': (-43, 4), 'samus': (-15, -1), 'snake': (136, 5),
    'toonlink': (-51, 55), 'zelda': (-31, 6),
}
CELL = 8                      # grid cell size in 1080p px (runtime uses the same)
PANEL_W, PANEL_H = 960, 1080
GW, GH = PANEL_W // CELL, PANEL_H // CELL

# --- Selection settings ---
CAP = 60                      # per-probe colour distance is capped (robust to embers/compression)
TARGET = 150                  # summed capped distance the wrong costume must reach
MAX_PROBES = 8
FLAT_RANGE = 48               # max colour spread within a probe's 3x3-cell neighbourhood


def allowed_cells():
    """Panel areas free of HUD: header, nameplate, VS logo, bottom fog."""
    m = np.zeros((PANEL_H, PANEL_W), bool)
    m[230:840, 24:936] = True    # below ~840 an animated white fog brightens the render
    m[470:690, :180] = False   # VS logo over the P2 panel's left edge
    m[470:690, 780:] = False   # VS logo over the P1 panel's right edge
    return m.reshape(GH, CELL, GW, CELL).all(axis=(1, 3))


def project(rgba, eye, rf, offset=(0, 0)):
    """Render -> panel grid. Returns rgb (GH,GW,3) float32 and alpha (GH,GW)."""
    s = rf / CELL
    small = cv2.resize(rgba, None, fx=s, fy=s, interpolation=cv2.INTER_AREA).astype(np.float32)
    ox = int(round((EYE_ANCHOR[0] + offset[0]) / CELL - eye[0] * s))
    oy = int(round((EYE_ANCHOR[1] + offset[1]) / CELL - eye[1] * s))
    out = np.zeros((GH, GW, 4), np.float32)
    y0, x0 = max(0, oy), max(0, ox)
    y1, x1 = min(GH, oy + small.shape[0]), min(GW, ox + small.shape[1])
    if y1 > y0 and x1 > x0:
        out[y0:y1, x0:x1] = small[y0 - oy:y1 - oy, x0 - ox:x1 - ox]
    return out[:, :, 2::-1].copy(), out[:, :, 3] / 255.0


def shifted(arr, dx, dy, fill):
    """out[y, x] = arr[y + dy, x + dx] (what a probe at (x,y) sees if the render moved by (-dx,-dy))."""
    out = np.full_like(arr, fill)
    h, w = arr.shape[:2]
    ys, yd = (slice(dy, h), slice(0, h - dy)) if dy >= 0 else (slice(0, h + dy), slice(-dy, h))
    xs, xd = (slice(dx, w), slice(0, w - dx)) if dx >= 0 else (slice(0, w + dx), slice(-dx, w))
    out[yd, xd] = arr[ys, xs]
    return out


def build_character(files, eyes, rfs, allowed, offset, search):
    sx, sy = search[0] // CELL, search[1] // CELL
    rgb, alpha = [], []
    for k, f in enumerate(files):
        eye = eyes.get(str(k), eyes['0'])
        c, a = project(cv2.imread(f, cv2.IMREAD_UNCHANGED), (eye['x'], eye['y']), rfs.get(str(k), rfs['0']), offset)
        rgb.append(c)
        alpha.append(a)
    rgb, alpha = np.stack(rgb), np.stack(alpha)            # (8,GH,GW,3), (8,GH,GW)

    # Candidate probes: solid in every costume at the nominal spot, inside the allowed area.
    solid = (alpha > 0.99).all(0)
    # ...and flat in colour around it in every costume, so a few px of misalignment,
    # blur or compression doesn't change the reading (rules out eyes, outlines...).
    spread = np.zeros(solid.shape, np.float32)
    for k in range(8):
        for c in range(3):
            ch = rgb[k, :, :, c]
            spread = np.maximum(spread, maximum_filter(ch, size=3) - minimum_filter(ch, size=3))
    cand = np.argwhere(solid & allowed & (spread <= FLAT_RANGE))   # (N, 2) as (y, x)
    if len(cand) == 0:
        return None
    cy, cx = cand[:, 0], cand[:, 1]
    expected = rgb[:, cy, cx]                              # (8,N,3): what each costume shows at the probe

    # Every (true costume k, render offset u) observation vs every hypothesis j at
    # offset 0 relative to u. Equivalent to the runtime's joint offset search.
    shifts = [(dx, dy) for dy in range(-2 * sy, 2 * sy + 1) for dx in range(-2 * sx, 2 * sx + 1)]
    # obs[k, s, n] = colour costume k shows at probe n if the render is off by shift s
    # (NaN where the render is transparent -> background, unknown, treated as a free match).
    obs = np.empty((8, len(shifts), len(cand), 3), np.float32)
    for si, (dx, dy) in enumerate(shifts):
        for k in range(8):
            c = shifted(rgb[k], dx, dy, np.nan)
            a = shifted(alpha[k], dx, dy, 0.0)
            v = c[cy, cx]
            v[a[cy, cx] < 0.99] = np.nan
            obs[k, si] = v

    pairs = [(k, j) for k in range(8) for j in range(8) if k != j]
    # dist[p, s, n] = capped max-channel distance between obs of k and expectation of j
    dist = np.empty((len(pairs), len(shifts), len(cand)), np.float32)
    for pi, (k, j) in enumerate(pairs):
        d = np.abs(obs[k] - expected[j][None]).max(-1)
        dist[pi] = np.nan_to_num(np.minimum(d, CAP), nan=0.0)

    acc = np.zeros((len(pairs), len(shifts)), np.float32)
    chosen = []
    for _ in range(MAX_PROBES):
        if acc.min() >= TARGET:
            break
        gain = np.minimum(acc[:, :, None] + dist, TARGET).sum((0, 1))
        gain[chosen] = -1
        n = int(np.argmax(gain))
        chosen.append(n)
        acc += dist[:, :, n]

    worst = acc.min(1)
    weak = sorted({tuple(sorted(pairs[p])) for p in np.where(worst < TARGET)[0]})
    return {
        'probes': [[int(cx[n]), int(cy[n])] for n in chosen],      # grid cells
        'colors': [[[int(round(v)) for v in expected[k, n]] for n in chosen] for k in range(8)],
        'margin': int(worst.min()),
        'weak_pairs': weak,
    }


def main(asset_dir, out_path='costume_probes.py'):
    vs = os.path.join(asset_dir, 'vs_renders')
    cfg = json.load(open(os.path.join(vs, 'config.json')))
    base = json.load(open(os.path.join(asset_dir, 'base_files', 'config.json')))
    code_to_names = {}
    for name, info in base['character_to_codename'].items():
        code_to_names.setdefault(info['codename'], []).append(name)

    allowed = allowed_cells()
    chars = {}
    for code in sorted(cfg['image_sizes']):
        files = [os.path.join(vs, f'chara_3_{code}_{k:02d}.png') for k in range(8)]
        if not all(os.path.exists(f) for f in files):
            print(f'{code:14s} skipped (fewer than 8 renders)')
            continue
        if code in VS_OFFSETS:
            offset, search = VS_OFFSETS[code], (TIGHT_SEARCH, TIGHT_SEARCH)
        else:
            offset, search = (0, 0), (SEARCH_X, SEARCH_Y)
        res = build_character(files, cfg['eyesights'][code],
                              cfg['rescaling_factor'].get(code, {'0': 1.0}), allowed, offset, search)
        if res is None:
            print(f'{code:14s} no usable probe area')
            continue
        res['names'] = code_to_names.get(code, [code])
        res['search'] = list(search)
        chars[code] = res
        print(f"{code:14s} probes={len(res['probes'])} margin={res['margin']:3d} weak={res['weak_pairs']}")

    data = {
        'meta': {
            'reference_resolution': [1920, 1080],
            'panel_x': [0, 960],
            'cell': CELL,
            'search': [SEARCH_X, SEARCH_Y],
            'cap': CAP,
            'eye_anchor': list(EYE_ANCHOR),
            'target_margin': TARGET,
            'assets_version': cfg.get('version'),
        },
        'characters': chars,
    }
    with open(out_path, 'w', encoding='utf-8') as fh:
        fh.write('# Generated by tools/build_costume_probes.py from StreamHelperAssets VS renders.\n')
        fh.write('# Do not edit by hand; re-run the builder instead.\n')
        fh.write('# fmt: off\n')
        fh.write('PROBES = ' + json.dumps(data, separators=(',', ':')) + '\n')


if __name__ == '__main__':
    main(*sys.argv[1:])
