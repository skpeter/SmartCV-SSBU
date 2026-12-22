import json
import os
import sys

import cv2
import numpy as np
from scipy.ndimage import maximum_filter, minimum_filter

PORTRAIT_CENTRE = (480, 640)
SEARCH_X, SEARCH_Y = 16, 16
VS_LAYOUT = {
    'bayonetta': (
        (130, -140, 1.0), (168, 15, 1.0), (130, -140, 1.0), (168, 15, 1.0),
        (130, -140, 1.0), (168, 15, 1.0), (130, -140, 1.0), (168, 15, 1.0),),
    'brave': (
        (190, -60, 0.96), (30, 15, 0.86), (140, 30, 0.76), (80, -80, 0.9),
        (190, -60, 0.96), (30, 15, 0.86), (140, 30, 0.76), (80, -80, 0.9),),
    'buddy': ((20, 36, 0.74),),
    'captain': ((18, -229, 1.0),),
    'chrom': ((320, -145, 1.0),),
    'cloud': (
        (700, -139, 1.0), (-324, -53, 1.0), (700, -139, 1.0), (-324, -53, 1.0),
        (700, -139, 1.0), (-324, -53, 1.0), (700, -139, 1.0), (-324, -53, 1.0),),
    'daisy': ((162, -144, 1.0),),
    'dedede': ((-94, -45, 1.0),),
    'demon': (
        (0, -360, 0.96), (-210, -440, 0.99), (0, -360, 0.96), (-210, -440, 0.99),
        (0, -360, 0.96), (-210, -440, 0.99), (0, -360, 0.96), (-210, -440, 0.99),),
    'diddy': ((-74, -46, 1.0),),
    'dolly': ((130, -300, 0.75),),
    'donkey': ((-68, -134, 1.0),),
    'duckhunt': ((17, 147, 1.0),),
    'edge': (
        (-124, -124, 0.98), (-124, -124, 0.98), (-124, -124, 0.98), (-124, -124, 0.98),
        (-124, -124, 0.98), (-124, -124, 0.98), (-480, -226, 0.84), (-480, -226, 0.84),),
    'eflame': ((0, -250, 0.74),),
    'falco': ((-164, -189, 1.0),),
    'fox': ((206, -193, 0.99),),
    'gamewatch': ((113, 9, 1.0),),
    'ganon': ((95, -215, 1.0),),
    'gaogaen': ((188, -130, 1.0),),
    'gekkouga': ((132, 14, 1.0),),
    'ice_climber': ((71, 21, 1.0),),
    'ike': ((268, -181, 1.0),),
    'inkling': (
        (66, -150, 1.0), (-194, 0, 1.0), (66, -150, 1.0), (-194, 0, 1.0),
        (66, -150, 1.0), (-194, 0, 1.0), (66, -150, 1.0), (-194, 0, 1.0),),
    'jack': (
        (314, -106, 1.0), (314, -106, 1.0), (314, -106, 1.0), (314, -106, 1.0),
        (314, -106, 1.0), (314, -106, 1.0), (-30, -156, 1.0), (-30, -156, 1.0),),
    'kamui': (
        (-499, -153, 1.0), (-183, -219, 1.0), (-499, -153, 1.0), (-183, -219, 1.0),
        (-499, -153, 1.0), (-183, -219, 1.0), (-499, -153, 1.0), (-183, -219, 1.0),),
    'ken': ((-42, -245, 1.0),),
    'kirby': ((2, 1, 0.98),),
    'koopa': ((-293, 121, 1.0),),
    'koopajr': (
        (48, -144, 0.94), (-74, -30, 1.0), (73, -288, 0.93), (53, -158, 1.0),
        (-44, -46, 1.04), (20, -226, 0.98), (2, -30, 1.04), (-44, -170, 0.99),),
    'krool': ((-75, -279, 1.0),),
    'link': ((-156, 16, 1.0),),
    'littlemac': ((113, -119, 1.0),),
    'lucario': ((109, -140, 1.0),),
    'lucas': ((-125, -54, 0.96),),
    'lucina': ((-40, -277, 1.0),),
    'luigi': ((-199, -110, 0.99),),
    'mario': ((114, 55, 0.96),),
    'mariod': ((79, -173, 1.0),),
    'marth': ((-81, -190, 1.0),),
    'master': (
        (-140, -220, 0.94), (300, -290, 0.92), (-140, -220, 0.94), (300, -290, 0.92),
        (-140, -220, 0.94), (300, -290, 0.92), (-140, -220, 0.94), (300, -290, 0.92),),
    'metaknight': ((-57, 396, 1.0),),
    'mewtwo': ((-229, -186, 1.0),),
    'miifighter': (
        (-64, -186, 0.87), (-64, -186, 0.87), (-64, -186, 0.87), (-64, -186, 0.87),
        (-64, -186, 0.87), (-64, -186, 0.87), (-64, -186, 0.87), (-280, 0, 2.3),),
    'miigunner': (
        (60, -107, 0.86), (60, -107, 0.86), (60, -107, 0.86), (60, -107, 0.86),
        (60, -107, 0.86), (60, -107, 0.86), (60, -107, 0.86), (-80, 30, 2.3),),
    'miiswordsman': (
        (-35, -104, 0.89), (-35, -104, 0.89), (-35, -104, 0.89), (-35, -104, 0.89),
        (-35, -104, 0.89), (-35, -104, 0.89), (-35, -104, 0.89), (25, 10, 2.3),),
    'murabito': (
        (134, 22, 1.0), (134, 22, 0.93), (134, 22, 1.0), (134, 22, 0.93),
        (134, 22, 1.0), (134, 22, 0.93), (134, 22, 1.0), (134, 22, 0.93),),
    'ness': ((-16, -129, 0.98),),
    'packun': ((-95, -100, 0.92),),
    'pacman': ((81, -58, 0.98),),
    'palutena': ((12, -2, 1.0),),
    'peach': ((-129, -130, 1.0),),
    'pichu': ((145, 173, 1.0),),
    'pickel': ((4, -140, 0.63),),
    'pikachu': ((111, 71, 1.0),),
    'pikmin': ((3, 108, 1.0),),
    'pit': ((197, -20, 1.0),),
    'pitb': ((-277, -54, 1.0),),
    'ptrainer': (
        (-63, -173, 1.0), (-64, -187, 1.0), (-63, -173, 1.0), (-64, -187, 1.0),
        (-63, -173, 1.0), (-64, -187, 1.0), (-63, -173, 1.0), (-64, -187, 1.0),),
    'purin': ((-31, 111, 1.0),),
    'reflet': (
        (-102, -109, 1.0), (242, -67, 1.0), (-102, -109, 1.0), (242, -67, 1.0),
        (-102, -109, 1.0), (242, -67, 1.0), (-102, -109, 1.0), (242, -67, 1.0),),
    'richter': ((-105, 47, 1.0),),
    'ridley': ((474, 42, 1.0),),
    'robot': ((-153, -153, 1.0),),
    'rockman': ((184, -106, 1.0),),
    'rosetta': ((331, -285, 1.0),),
    'roy': ((397, -80, 1.0),),
    'ryu': ((-129, -213, 1.0),),
    'samus': ((3, -82, 1.0),),
    'samusd': ((-222, -188, 1.0),),
    'sheik': ((95, -138, 1.0),),
    'shizue': ((-45, 70, 1.0),),
    'shulk': ((488, 15, 1.0),),
    'simon': ((111, -162, 1.0),),
    'snake': ((-566, -148, 1.0),),
    'sonic': ((-51, -96, 1.0),),
    'szerosuit': ((-34, -226, 1.0),),
    'tantan': ((190, 106, 0.92),),
    'toonlink': ((-37, 76, 1.0),),
    'trail': (
        (36, -30, 0.88), (-154, 20, 0.93), (-420, 160, 0.86), (0, -100, 0.94),
        (36, -30, 0.88), (-154, 20, 0.93), (-420, 160, 0.86), (0, -100, 0.94),),
    'wario': ((28, -135, 1.0),),
    'wiifit': (
        (-273, -181, 1.01), (-267, -211, 1.0), (-273, -181, 1.01), (-267, -211, 1.0),
        (-273, -181, 1.01), (-267, -211, 1.0), (-273, -181, 1.01), (-267, -211, 1.0),),
    'wolf': ((-86, -211, 1.0),),
    'yoshi': ((-85, -184, 0.95),),
    'younglink': ((-190, -167, 1.0),),
    'zelda': ((-43, -212, 1.0),),
}
CELL = 8
PANEL_W, PANEL_H = 960, 1080
GW, GH = PANEL_W // CELL, PANEL_H // CELL

CAP = 60
TARGET = 150
GOAL = 480
MAX_PROBES = 16
FLAT_RANGE = 48
CLOSE_MARGIN = 240
CLOSE_MAX_PROBES = 32
CLOSE_FLAT_RANGES = (48, 96, 160)
LOW_FOG = 0.5
LOW_FOG_ROWS = (840, 1072)
CLEAR_COST = 40
PANEL_COLORS = (
    ((225, 85, 95), (45, 0, 5)),
    ((85, 150, 160), (15, 30, 55)),
    ((140, 170, 160), (10, 10, 10)),
    ((165, 145, 170), (50, 60, 45)),
    ((240, 190, 70), (60, 40, 0)),
    ((110, 190, 120), (5, 45, 20)),
)


def allowed_cells(wide=False):
    m = np.zeros((PANEL_H, PANEL_W), bool)
    m[230:840, 24:936] = True
    if wide:
        m[230:840, 936:952] = True
        m[840:984, 24:856] = True
    m[470:690, :180] = False
    m[470:690, 780:] = False
    return m.reshape(GH, CELL, GW, CELL).all(axis=(1, 3))


def placement(code, costume):
    rows = VS_LAYOUT[code]
    return rows[costume % len(rows)]


def project(rgba, place, shift=(0, 0)):
    x, y, scale = place
    s = scale / CELL
    h, w = rgba.shape[:2]
    small = cv2.resize(rgba, None, fx=s, fy=s, interpolation=cv2.INTER_AREA).astype(np.float32)
    ox = int(round((PORTRAIT_CENTRE[0] + x + shift[0]) / CELL - w * s / 2))
    oy = int(round((PORTRAIT_CENTRE[1] - y + shift[1]) / CELL - h * s / 2))
    out = np.zeros((GH, GW, 4), np.float32)
    y0, x0 = max(0, oy), max(0, ox)
    y1, x1 = min(GH, oy + small.shape[0]), min(GW, ox + small.shape[1])
    if y1 > y0 and x1 > x0:
        out[y0:y1, x0:x1] = small[y0 - oy:y1 - oy, x0 - ox:x1 - ox]
    return out[:, :, 2::-1].copy(), out[:, :, 3] / 255.0


def shifted(arr, dx, dy, fill):
    out = np.full_like(arr, fill)
    h, w = arr.shape[:2]
    ys, yd = (slice(dy, h), slice(0, h - dy)) if dy >= 0 else (slice(0, h + dy), slice(-dy, h))
    xs, xd = (slice(dx, w), slice(0, w - dx)) if dx >= 0 else (slice(0, w + dx), slice(-dx, w))
    out[yd, xd] = arr[ys, xs]
    return out


def build_character(files, places, allowed, search, flat_range=FLAT_RANGE, max_probes=MAX_PROBES):
    sx, sy = search[0] // CELL, search[1] // CELL
    rgb, alpha = [], []
    for k, f in enumerate(files):
        c, a = project(cv2.imread(f, cv2.IMREAD_UNCHANGED), places[k])
        rgb.append(c)
        alpha.append(a)
    rgb, alpha = np.stack(rgb), np.stack(alpha)

    spread = np.zeros(alpha.shape, np.float32)
    for k in range(8):
        for c in range(3):
            ch = rgb[k, :, :, c]
            spread[k] = np.maximum(spread[k], maximum_filter(ch, size=3) - minimum_filter(ch, size=3))
    solid = (alpha > 0.99) & (spread <= flat_range)
    clear = np.stack([maximum_filter(a, size=3) < 0.01 for a in alpha])
    edge = np.stack([minimum_filter(a, size=3) < 0.99 for a in alpha])
    mixed = clear.any(0)
    solid &= ~(edge & mixed)
    cand = np.argwhere((solid | clear).all(0) & solid.any(0) & allowed)
    if len(cand) == 0:
        return None
    cy, cx = cand[:, 0], cand[:, 1]
    expected = rgb[:, cy, cx]
    hidden = clear[:, cy, cx]
    panels = np.array([np.linspace(a, b, 8) for a, b in PANEL_COLORS], np.float32).reshape(-1, 3)
    panel_dist = np.minimum(np.abs(expected[:, :, None] - panels).max(-1).min(-1), CAP)

    shifts = [(dx, dy) for dy in range(-2 * sy, 2 * sy + 1) for dx in range(-2 * sx, 2 * sx + 1)]
    obs = np.empty((8, len(shifts), len(cand), 3), np.float32)
    empty = np.empty((8, len(shifts), len(cand)), bool)
    for si, (dx, dy) in enumerate(shifts):
        for k in range(8):
            c = shifted(rgb[k], dx, dy, np.nan)
            a = shifted(alpha[k], dx, dy, 0.0)
            v = c[cy, cx]
            v[a[cy, cx] < 0.99] = np.nan
            obs[k, si] = v
            empty[k, si] = a[cy, cx] < 0.01

    pairs = [(k, j) for k in range(8) for j in range(8) if k != j]
    dist = np.empty((len(pairs), len(shifts), len(cand)), np.float32)
    for pi, (k, j) in enumerate(pairs):
        d = np.abs(obs[k] - expected[j][None]).max(-1)
        d = np.nan_to_num(np.minimum(d, CAP), nan=0.0)
        d = np.where(empty[k], panel_dist[j], d)
        dist[pi] = np.where(hidden[j], CLEAR_COST, d) - np.where(hidden[k], CLEAR_COST, 0)
    low = (cy * CELL - LOW_FOG_ROWS[0]) / (LOW_FOG_ROWS[1] - LOW_FOG_ROWS[0])
    dist *= 1 - LOW_FOG * np.clip(low, 0, 1).astype(np.float32)

    acc = np.zeros((len(pairs), len(shifts)), np.float32)
    chosen = []
    for _ in range(max_probes):
        if acc.min() >= GOAL:
            break
        gain = np.minimum(acc[:, :, None] + dist, GOAL).sum((0, 1))
        gain[chosen] = -1
        n = int(np.argmax(gain))
        chosen.append(n)
        acc += dist[:, :, n]

    worst = acc.min(1)
    weak = sorted({tuple(sorted(pairs[p])) for p in np.where(worst < TARGET)[0]})
    return {
        'probes': [[int(cx[n]), int(cy[n])] for n in chosen],
        'colors': [[None if hidden[k, n] else [int(round(v)) for v in expected[k, n]] for n in chosen]
                   for k in range(8)],
        'margin': int(worst.min()),
        'weak_pairs': weak,
    }


def build_best(files, places):
    search = (SEARCH_X, SEARCH_Y)
    best = build_character(files, places, allowed_cells(), search)
    if best is None or best['margin'] >= CLOSE_MARGIN:
        return best
    for flat_range in CLOSE_FLAT_RANGES:
        res = build_character(files, places, allowed_cells(True), search, flat_range, CLOSE_MAX_PROBES)
        if (-len(res['weak_pairs']), res['margin']) > (-len(best['weak_pairs']), best['margin']):
            best = res
        if best['margin'] >= CLOSE_MARGIN:
            break
    return best


def load_probes(path):
    scope = {}
    with open(path, encoding='utf-8') as fh:
        exec(fh.read(), scope)
    return scope['PROBES']


def main(asset_dir, out_path='costume_probes.py', *only):
    vs = os.path.join(asset_dir, 'vs_renders')
    cfg = json.load(open(os.path.join(vs, 'config.json')))
    base = json.load(open(os.path.join(asset_dir, 'base_files', 'config.json')))
    code_to_names = {}
    for name, info in base['character_to_codename'].items():
        code_to_names.setdefault(info['codename'], []).append(name)

    chars = load_probes(out_path)['characters'] if only else {}
    for code in sorted(only or cfg['image_sizes']):
        files = [os.path.join(vs, f'chara_3_{code}_{k:02d}.png') for k in range(8)]
        if not all(os.path.exists(f) for f in files):
            print(f'{code:14s} skipped (fewer than 8 renders)')
            continue
        if code not in VS_LAYOUT:
            print(f'{code:14s} skipped (no VS position)')
            continue
        res = build_best(files, [placement(code, k) for k in range(8)])
        if res is None:
            print(f'{code:14s} no usable probe area')
            continue
        res['names'] = code_to_names.get(code, [code])
        chars[code] = res
        print(f"{code:14s} probes={len(res['probes'])} margin={res['margin']:3d} weak={res['weak_pairs']}")

    data = {
        'meta': {
            'reference_resolution': [1920, 1080],
            'panel_x': [0, 960],
            'cell': CELL,
            'search': [SEARCH_X, SEARCH_Y],
            'cap': CAP,
            'clear_cost': CLEAR_COST,
            'target_margin': TARGET,
            'assets_version': cfg.get('version'),
        },
        'characters': dict(sorted(chars.items())),
    }
    with open(out_path, 'w', encoding='utf-8') as fh:
        fh.write('# fmt: off\n')
        fh.write('PROBES = ' + json.dumps(data, separators=(',', ':')).replace('null', 'None') + '\n')


if __name__ == '__main__':
    main(*sys.argv[1:])
