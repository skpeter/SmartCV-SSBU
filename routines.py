import configparser
import time
import numpy as np
from PIL import Image
import ssbu
import costume
import core.core as core
from core.matching import findBestMatch
from core.ocr_parse import apply_stock_pair, parse_stock_ocr_result
client_name = "smartcv-ssbu"
config = configparser.ConfigParser(interpolation=None)
config.read('config.ini', encoding='utf-8')
# Get the feed path from the config file
base_width = 1920
base_height = 1080
previous_states = [None]
resultDetectRetries = 0
game_end_latched = False
pending_stock_ocr = None
stock_event_armed = True
versus_ocr_attempts = 0
VERSUS_OCR_MAX_TRIES = 5
NAME_WHITE_RANGE = (120, 200)
costume_attempts = 0
COSTUME_MAX_TRIES = 10
costume_pending = set()
in_game_since = None
stage_select_streak = 0
STAGE_SELECT_LEAVE_MATCH_POLLS = 2
GAME_END_MUTE_S = 10.0  # skip GAME!/TIME! outline; covers GO! after versus
# GAME!/TIME! share a thick white bottom outline with a black band above it.
_END_OUTLINE_X = (360, 1560)
_END_OUTLINE_Y = (510, 590)
_END_WHITE_MIN = 200  # capture/OBS often lands ~200-235, not 255
_END_BLACK_MAX = 80   # compressed black often 45-80, not 0
_END_MIN_RUN = 400
_END_BLACK_ABOVE = (15, 25)

payload = {
    "state": None,
    "stage": None,
    "players": [
        {
            "name": None,
            "character": None,
            "costume": None,
            "stocks": None,
            "damage": None
        },
        {
            "name": None,
            "character": None,
            "costume": None,
            "stocks": None,
            "damage": None
        }
    ]
}


def detect_stage_select_screen(payload: dict, img, scale_x: float, scale_y: float):
    global stage_select_streak
    pixel1 = img.getpixel((int(596 * scale_x), int(698 * scale_y)))
    pixel2 = img.getpixel((int(1842 * scale_x), int(54 * scale_y)))

    # Define the target colors and deviation
    target_color1 = (85, 98, 107)  # #55626b in RGB
    target_color2 = (180, 5, 5)   # # a50215 in RGB
    deviation = 0.125
    core.print_with_time("Got 1st color code ", pixel1,
                         " at function detect_stage_select_screen", debug_only=True)
    core.print_with_time("Got 2nd color code ", pixel2,
                         " at function detect_stage_select_screen -", end=' ', debug_only=True)
    if core.is_within_deviation(pixel1, target_color1, deviation) and core.is_within_deviation(pixel2, target_color2, deviation):
        stage_select_streak += 1
        if payload['state'] == "in_game" and stage_select_streak < STAGE_SELECT_LEAVE_MATCH_POLLS:
            core.print_with_time("Possible stage select, checking next poll", with_time=False, debug_only=True)
            return
        core.print_with_time("Stage select screen detected")
        payload['state'] = "stage_select"
        payload['stage'] = None
        _reset_in_game_detection_state()
        if payload['state'] != previous_states[-1]:
            previous_states.append(payload['state'])
    else:
        stage_select_streak = 0
        if config.getboolean('settings', 'debug_mode', fallback=False):
            core.print_with_time("No match", with_time=False)


def detect_selected_stage(payload: dict, img, scale_x: float, scale_y: float):
    if payload['stage']:
        return
    pixel = img.getpixel((int(1842 * scale_x), int(54 * scale_y)))

    # Define the target color and deviation
    target_color = (75, 5, 7)  # #4b0507 in RGB
    deviation = 0.125

    core.print_with_time("Got color code ", pixel,
                         " at function detect_selected_stage -", end=' ', debug_only=True)
    if core.is_within_deviation(pixel, target_color, deviation):
        stage = core.read_text(img, (int(
            110 * scale_x), int(700 * scale_y), int(500 * scale_x), int(100 * scale_y)), colored=True)
        if stage:
            payload['stage'], _ = findBestMatch(' '.join(stage), ssbu.stages)
        core.print_with_time("Selected stage:", payload['stage'])
        time.sleep(1)
    else:
        if config.getboolean('settings', 'debug_mode', fallback=False):
            core.print_with_time("No match", with_time=False)


def detect_character_select_screen(payload: dict, img, scale_x: float, scale_y: float):
    global versus_ocr_attempts
    pixel = img.getpixel((int(433 * scale_x), int(36 * scale_y)))

    # Define the target color and deviation
    target_color = (230, 208, 24)  # # e6d018 in RGB
    deviation = 0.125
    core.print_with_time("Got color code ", pixel,
                         " at function detect_character_select_screen -", end=' ', debug_only=True)
    if core.is_within_deviation(pixel, target_color, deviation):
        payload['state'] = "character_select"
        core.print_with_time("Character select screen detected")
        if payload['state'] != previous_states[-1]:
            previous_states.append(payload['state'])
            _reset_in_game_detection_state()
            # clean up some more player information
            for player in payload['players']:
                player['stocks'] = None
                player['damage'] = None
                player['character'] = None
                player['costume'] = None
                player['name'] = None
            versus_ocr_attempts = 0
            costume_pending.clear()
    else:
        if config.getboolean('settings', 'debug_mode', fallback=False):
            core.print_with_time("No match", with_time=False)
    return


def _now():
    """Wall clock. validate_vod replaces this with video time each frame."""
    return time.monotonic()


def _enter_in_game(payload: dict):
    global in_game_since
    if payload['state'] == "in_game":
        return
    payload['state'] = "in_game"
    for player in payload['players']:
        if player['stocks'] is None:
            player['stocks'] = 3
    if previous_states[-1] != "in_game":
        previous_states.append(payload['state'])
        _reset_in_game_detection_state()
    in_game_since = _now()


def _name_text_only(img, x: int, y: int, w: int, h: int):
    crop = np.asarray(img.crop((x, y, x + w, y + h)).convert("RGB"))
    level = crop.min(axis=2).astype(np.float32)
    low, high = NAME_WHITE_RANGE
    level = np.clip((level - low) * 255 / (high - low), 0, 255).astype(np.uint8)
    return Image.fromarray(level).convert("RGB")


def _read_character_name(img, x: int, scale_x: float, scale_y: float):
    name = _name_text_only(img, int(x * scale_x), int(10 * scale_y), int(870 * scale_x), int(120 * scale_y))
    return core.read_text(name, colored=True)


def read_characters_and_names(payload: dict, img, scale_x: float, scale_y: float):
    c1 = _read_character_name(img, 110, scale_x, scale_y)
    if c1:
        c1, score = findBestMatch(' '.join(c1), ssbu.characters)
        if score and score < 0.75:
            c1 = do_mii_recognition(img, 1, scale_x, scale_y)
    c2 = _read_character_name(img, 1070, scale_x, scale_y)
    if c2:
        c2, score = findBestMatch(' '.join(c2), ssbu.characters)
        if score and score < 0.75:
            c2 = do_mii_recognition(img, 2, scale_x, scale_y)
    if not c1 or not c2:
        return False
    core.print_with_time("Player 1 character:", c1)
    core.print_with_time("Player 2 character:", c2)
    t1 = ' '.join(core.read_text(
        img, (int(5 * scale_x), int(155 * scale_y), int(240 * scale_x), int(50 * scale_y)), colored=True) or [])
    core.print_with_time("Player 1 tag:", t1)
    t2 = ' '.join(core.read_text(img, (int(
        965 * scale_x), int(155 * scale_y), int(240 * scale_x), int(50 * scale_y)), colored=True) or [])
    core.print_with_time("Player 2 tag:", t2)
    payload['players'][0]['character'], payload['players'][1]['character'], payload[
        'players'][0]['name'], payload['players'][1]['name'] = c1, c2, t1, t2
    global costume_attempts
    costume_attempts = 0
    costume_pending.clear()
    costume_pending.update(range(len(payload['players'])))
    read_costumes(payload, img, scale_x, scale_y)
    return True


def read_costumes(payload: dict, img, scale_x: float, scale_y: float):
    global costume_attempts
    costume_attempts += 1
    for i in sorted(costume_pending):
        player = payload['players'][i]
        player['character'] = costume.resolve_character(
            img, i, player['character'], scale_x, scale_y)
        if not costume.is_supported(player['character']):
            player['costume'] = 0
            costume_pending.discard(i)
            continue
        index, margin = costume.detect_costume(
            img, i, player['character'], scale_x, scale_y)
        if index is not None and margin >= costume.MIN_MARGIN:
            player['costume'] = index
            costume_pending.discard(i)
            core.print_with_time(f"Player {i + 1} costume: {index + 1}")
        else:
            player['costume'] = costume.default_costume(player['character'])
            core.print_with_time(
                f"Player {i + 1} costume unsure (best {index}, margin {margin:.0f})", debug_only=True)


def versus_screen_visible(img, scale_x: float, scale_y: float):
    pixel = img.getpixel((int(30 * scale_x), int(69 * scale_y)))
    pixel2 = img.getpixel((int(1040 * scale_x), int(55 * scale_y)))

    target_color = (251, 53, 51)  # # FB3533 in RGB
    target_color2 = (33, 140, 254)  # #218CFE in RGB
    target_color3 = (255, 194, 33)  # # FFC221 in RGB
    target_color4 = (41, 176, 80)  # #29B050 in RGB

    deviation = 0.2

    core.print_with_time("Got color code ", pixel,
                         " at function detect_versus_screen -", end=' ', debug_only=True)
    return (
        core.is_within_deviation(pixel, target_color, deviation)
        or core.is_within_deviation(pixel, target_color2, deviation)
        or core.is_within_deviation(pixel, target_color3, deviation)
    ) and (
        core.is_within_deviation(pixel2, target_color2, deviation)
        or core.is_within_deviation(pixel2, target_color3, deviation)
        or core.is_within_deviation(pixel2, target_color4, deviation)
    )


def detect_versus_screen(payload: dict, img, scale_x: float, scale_y: float):
    global versus_ocr_attempts
    if payload['players'][0]['character'] and payload['players'][1]['character']:
        if costume_pending:
            if (costume_attempts < COSTUME_MAX_TRIES
                    and versus_screen_visible(img, scale_x, scale_y)):
                read_costumes(payload, img, scale_x, scale_y)
            else:
                costume_pending.clear()
        return

    versus_visible = versus_screen_visible(img, scale_x, scale_y)

    if versus_ocr_attempts >= VERSUS_OCR_MAX_TRIES:
        if not versus_visible:
            versus_ocr_attempts = 0
        return

    if versus_visible:
        versus_ocr_attempts += 1
        if versus_ocr_attempts == 1:
            core.print_with_time("Versus screen detected")
        else:
            core.print_with_time(
                f"Versus OCR retry {versus_ocr_attempts}/{VERSUS_OCR_MAX_TRIES}")
        if read_characters_and_names(payload, img, scale_x, scale_y):
            versus_ocr_attempts = VERSUS_OCR_MAX_TRIES
            _enter_in_game(payload)
            return
        if versus_ocr_attempts >= VERSUS_OCR_MAX_TRIES:
            core.print_with_time(
                f"Versus OCR failed after {VERSUS_OCR_MAX_TRIES} tries, not entering in_game")
        return

    if versus_ocr_attempts > 0:
        versus_ocr_attempts = 0
    elif config.getboolean('settings', 'debug_mode', fallback=False):
        core.print_with_time("No match", with_time=False)
    return img


def do_mii_recognition(img, player: int, scale_x, scale_y):
    result = None
    offset_x = 0 if player == 1 else int(960 * scale_x)
    brawler_pixel = img.getpixel(
        (int(190 * scale_x + offset_x), int(550 * scale_y)))  # his left gauntlet
    gunner_pixel = img.getpixel(
        # the corner of her vest
        (int(840 * scale_x + offset_x), int(770 * scale_y)))
    swordfighter_pixel = img.getpixel(
        (int(334 * scale_x + offset_x), int(789 * scale_y)))  # above his belt

    # Define the target colors and deviation
    brawler_color = (253, 46, 45)  # #55626b in RGB
    gunner_color = (240, 175, 58)  # # f0af3a in RGB
    swordfighter_color = (22, 63, 148)  # #163f94 in RGB
    deviation = 0.125
    core.print_with_time("Got color code ", brawler_color,
                         " at function do_mii_recognition", debug_only=True)
    core.print_with_time("Got color code ", gunner_color,
                         " at function do_mii_recognition", debug_only=True)
    core.print_with_time(
        "Got color code ", swordfighter_color, " at function do_mii_recognition", debug_only=True)
    if core.is_within_deviation(brawler_pixel, brawler_color, deviation):
        result = "Mii Brawler"
    elif core.is_within_deviation(gunner_pixel, gunner_color, deviation):
        result = "Mii Gunner"
    elif core.is_within_deviation(swordfighter_pixel, swordfighter_color, deviation):
        result = "Mii Swordfighter"

    return result


def _reset_in_game_detection_state():
    global resultDetectRetries, game_end_latched, pending_stock_ocr, stock_event_armed
    global stage_select_streak
    stage_select_streak = 0
    resultDetectRetries = 0
    game_end_latched = False
    pending_stock_ocr = None
    stock_event_armed = True


def _longest_run(mask):
    padded = np.concatenate(([False], mask, [False]))
    diffs = np.diff(padded.astype(np.int8))
    starts = np.where(diffs == 1)[0]
    ends = np.where(diffs == -1)[0]
    if starts.size == 0:
        return 0
    return int((ends - starts).max())


def end_outline_scan(img, scale_x, scale_y):
    """GAME!/TIME! outline: long white run with a long black run 15-25px above it."""
    x0 = int(_END_OUTLINE_X[0] * scale_x)
    x1 = int(_END_OUTLINE_X[1] * scale_x)
    y0 = int(_END_OUTLINE_Y[0] * scale_y)
    y1 = int(_END_OUTLINE_Y[1] * scale_y)
    min_run = int(_END_MIN_RUN * scale_x)
    dy0 = max(1, int(_END_BLACK_ABOVE[0] * scale_y))
    dy1 = max(dy0, int(_END_BLACK_ABOVE[1] * scale_y))
    stats = {
        "hit": False,
        "roi": (x0, y0, x1, y1),
        "white_min": _END_WHITE_MIN,
        "black_max": _END_BLACK_MAX,
        "min_run": min_run,
        "dy": (dy0, dy1),
        "white_max_run": 0,
        "black_pair_run": 0,
        "white_row": None,
        "black_row": None,
    }
    arr = np.array(img)
    crop = arr[y0:y1, x0:x1]
    if crop.size == 0:
        return stats
    white = np.all(crop >= _END_WHITE_MIN, axis=2)
    black = np.all(crop <= _END_BLACK_MAX, axis=2)
    for i in range(white.shape[0]):
        wrun = _longest_run(white[i])
        if wrun > stats["white_max_run"]:
            stats["white_max_run"] = wrun
        if wrun < min_run:
            continue
        for dy in range(dy0, dy1 + 1):
            yb = i - dy
            if yb < 0:
                continue
            brun = _longest_run(black[yb])
            if brun > stats["black_pair_run"]:
                stats["black_pair_run"] = brun
                stats["white_row"] = y0 + i
                stats["black_row"] = y0 + yb
            if brun >= min_run:
                stats["hit"] = True
                stats["white_max_run"] = max(stats["white_max_run"], wrun)
                stats["black_pair_run"] = brun
                stats["white_row"] = y0 + i
                stats["black_row"] = y0 + yb
                return stats
    return stats


def end_outline_visible(img, scale_x, scale_y):
    """True if a long white row has a long black row 15-25px above it (GAME!/TIME! outline)."""
    return end_outline_scan(img, scale_x, scale_y)["hit"]


# Stock-take big digits on 1920x1080 (left / right of center dash). No strip merge.
_STOCK_DIGIT_P1 = (420, 360, 450, 200)
_STOCK_DIGIT_P2 = (1050, 360, 450, 200)


def _apply_stock_ocr(payload, img, scale_x, scale_y):
    stocks = [
        _read_stock_digit(img, _STOCK_DIGIT_P1, scale_x, scale_y),
        _read_stock_digit(img, _STOCK_DIGIT_P2, scale_x, scale_y),
    ]
    applied = apply_stock_pair(payload, stocks)
    if applied is not None:
        core.print_with_time("Stock taken. Stocks left:",
              payload['players'][0]['stocks'], " - ", payload['players'][1]['stocks'])
    return applied


def _read_stock_digit(img, region, scale_x, scale_y):
    """OCR one fixed stock-digit region."""
    x, y, w, h = region
    box = (int(x * scale_x), int(y * scale_y), int(w * scale_x), int(h * scale_y))
    result = core.read_text(img, region=box, colored=True, allowlist='123', low_text=0.3)
    return parse_stock_ocr_result(result)


def detect_taken_stock(payload: dict, img, scale_x: float, scale_y: float):
    global pending_stock_ocr, stock_event_armed

    if payload.get('state') != 'in_game' or game_end_latched or resultDetectRetries > 0:
        pending_stock_ocr = None
        return

    if pending_stock_ocr is not None:
        applied = _apply_stock_ocr(payload, *pending_stock_ocr)
        pending_stock_ocr = None
        # Failed OCR must re-arm while the dash may still be up; otherwise one
        # bad read consumes the event until the overlay disappears.
        if applied is None:
            stock_event_armed = True

    region = (
        int(910 * scale_x),
        int(450 * scale_y),
        int(100 * scale_x),
        int(35 * scale_y)
    )
    target_color = (255, 255, 255)  # # ffffff in RGB
    deviation = 0.15
    confidence = core.get_color_match_in_region(
        img, region, target_color, deviation)
    core.print_with_time("Color region confidence: ", confidence,
                         " at function detect_taken_stock -", end=' ', debug_only=True)
    if confidence >= 0.9:
        if stock_event_armed:
            pending_stock_ocr = (img, scale_x, scale_y)
            stock_event_armed = False
    else:
        stock_event_armed = True
        if config.getboolean('settings', 'debug_mode', fallback=False):
            core.print_with_time("No match", with_time=False)


def detect_game_end(payload: dict, img, scale_x: float, scale_y: float):
    global resultDetectRetries, game_end_latched, pending_stock_ocr

    if not game_end_latched:
        muted = (
            in_game_since is not None
            and (_now() - in_game_since) < GAME_END_MUTE_S
        )
        stats = end_outline_scan(img, scale_x, scale_y)
        hit = stats["hit"]
        if muted and hit:
            core.print_with_time("Game end ignored (mute after versus)")
            return
        if muted:
            return
        x0, y0, x1, y1 = stats["roi"]
        core.print_with_time(
            "Expected outline ROI ", (x0, y0, x1 - x0, y1 - y0),
            f" white>={stats['white_min']} black<={stats['black_max']}"
            f" min_run={stats['min_run']} dy={stats['dy'][0]}-{stats['dy'][1]}",
            " at function detect_game_end",
            debug_only=True,
        )
        core.print_with_time(
            "Got outline white_run=", stats["white_max_run"],
            " black_run=", stats["black_pair_run"],
            " white_y=", stats["white_row"],
            " black_y=", stats["black_row"],
            " at function detect_game_end -",
            end=' ',
            debug_only=True,
        )
        if hit:
            game_end_latched = True
            pending_stock_ocr = None
            core.print_with_time("Game end detected")
        elif config.getboolean('settings', 'debug_mode', fallback=False):
            core.print_with_time("No match", with_time=False)
            return
        else:
            return
    process_game_end_data(img, scale_x, scale_y)
    resultDetectRetries += 1
    if any(player['stocks'] == 0 for player in payload['players']) or resultDetectRetries == 5:
        payload['state'] = "game_end"
        if previous_states[-1] != "game_end":
            previous_states.append("game_end")
        _reset_in_game_detection_state()


def _read_damage_region(img, x, y, w, h, pad_px=4):
    """Try reading numeric text from a region with padding and multiple OCR attempts."""
    # Slightly pad region to avoid clipping digit edges (clip to image bounds)
    img_w, img_h = img.size
    x1 = max(0, x - pad_px)
    y1 = max(0, y - pad_px)
    w1 = min(img_w - x1, w + 2 * pad_px)
    h1 = min(img_h - y1, h + 2 * pad_px)
    crop = img.crop((x1, y1, x1 + w1, y1 + h1))
    # Upscale small crops so OCR sees larger glyphs
    if min(w1, h1) < 120:
        crop = crop.resize((w1 * 2, h1 * 2), Image.Resampling.LANCZOS)
    # Try several contrast/low_text combinations; use first non-empty result
    for contrast, low_text in [(1.5, 0.2), (2, 0.1), (2.5, 0.15)]:
        result = core.read_text(
            crop, region=None, colored=True,
            allowlist="0123456789.%", contrast=contrast, low_text=low_text
        )
        if result:
            return result
    return None


def process_game_end_data(img, scale_x, scale_y):
    x, y, w, h = (
        int(510 * scale_x), int(920 * scale_y),
        int(165 * scale_x), int(80 * scale_y)
    )
    x1, y2, w2, h2 = (
        int(1250 * scale_x), int(920 * scale_y),
        int(165 * scale_x), int(80 * scale_y)
    )

    results = []
    results.append(_read_damage_region(img, x, y, w, h))
    results.append(_read_damage_region(img, x1, y2, w2, h2))

    payload['players'][0]['damage'] = ' '.join(
        results[0]) if results[0] else ''
    payload['players'][1]['damage'] = ' '.join(
        results[1]) if results[1] else ''

    # if failed to read damage for both players, skip
    if all(player['damage'] in ['', ' ', None] for player in payload['players']):
        return
    # if damage is read as empty, it means they've lost all of their stocks.
    for player in payload['players']:
        player['damage'] = player['damage'].replace(".%", "")
        if player['stocks'] and player['damage'] in ['', ' ', None]:
            player['stocks'] = 0
            winners = [
                str(p['name']) for p in payload['players']
                if p['damage'] not in ['', ' ', None]
            ]
            if winners:
                core.print_with_time(
                    str(player['name']), "has lost all of their stocks -",
                    " ".join(f"{name} wins!" for name in winners))
            else:
                core.print_with_time(
                    str(player['name']), "has lost all of their stocks")
        time.sleep(core.refresh_rate)
    core.print_with_time(
        f"Damage count - Player 1: '{payload['players'][0]['damage']}' - Player 2: '{payload['players'][1]['damage']}'", debug_only=True)


states_to_functions = {
    None: [
        detect_stage_select_screen
        if not config.getboolean('settings', 'disable_stage_selection', fallback=False)
        else detect_character_select_screen
    ],
    "stage_select": [
        detect_selected_stage if not config.getboolean(
            'settings', 'disable_stage_selection', fallback=False) else None,
        detect_character_select_screen,
    ],
    "character_select": [
        detect_stage_select_screen if not config.getboolean(
            'settings', 'disable_stage_selection', fallback=False) else None,
        detect_versus_screen
    ],
    "in_game": [
        detect_versus_screen,
        detect_game_end, detect_taken_stock,
        detect_stage_select_screen if not config.getboolean(
            'settings', 'disable_stage_selection', fallback=False) else None
    ],
    "game_end": [
        detect_stage_select_screen if not config.getboolean(
            'settings', 'disable_stage_selection', fallback=False) else None,
        detect_selected_stage if not config.getboolean(
            'settings', 'disable_stage_selection', fallback=False) else None,
        detect_character_select_screen
    ]
}
