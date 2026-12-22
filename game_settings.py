import json
import os
import time
import cv2
import numpy as np
from bot import find_game_window
from fav_cleanup import shot, click_n

# game_settings.py - reads and changes the game settings the collection work depends on
#   (Environment settings -> Battle -> Acquisition).  All positions are measured on a 1267x722 picture of the game window.
#   Nothing is changed unless a function with "set" / "restore" in its name is called.

BACKUP = "game_settings_backup.json"

HAMBURGER = (1216, 61)            # main menu button (top right of the field screen)
MENU_SETTINGS = (1137, 651)       # "Environment settings" in the main menu
CLOSE_X = (1218, 61)              # the big X of a full screen window
TAB_BATTLE = (96, 110)
NAV = {"hunt": (51, 171), "acq": (53, 267), "conv": (51, 316)}

# one entry per setting row: y of the row and the x of every choice button
ROWS = {
    "equip_pickup": {"page": "acq", "label": "장비 자동 획득", "y": 486,
                     "opts": {"ALL": 827, "고급 이상": 939, "희귀 이상": 1054, "OFF": 1167}, "want": "ALL"},
    "weight_limit": {"page": "acq", "label": "자동 획득 무게 제한", "y": 407,
                     "opts": {"50% 미만": 939, "85% 미만": 1054, "OFF": 1167}, "want": "85% 미만"},
    "potion_auto": {"page": "conv", "label": "물약 자동 사용", "y": 226,
                    "opts": {"ON": 1053, "OFF": 1166}, "want": "ON"},
}


def log(text):
    print(text)


def read_choice(img, row):
    """Which button of a row is lit (the chosen one is filled with gold). Returns (name or None, scores)."""
    scores = {}
    for name, x in row["opts"].items():
        reg = img[row["y"] - 12: row["y"] + 12, x - 40: x + 40].astype(np.float32)
        scores[name] = float(reg[..., 2].mean() - reg[..., 0].mean())      # red minus blue: gold > grey
    best = max(scores, key=scores.get)
    others = [v for k, v in scores.items() if k != best]
    if scores[best] < 18 or (others and scores[best] - max(others) < 12):
        return None, scores
    return best, scores


def settings_open(img):
    """The settings window has the four tab names on top; the Battle tab is lit. Cheap check: the page is dark
    and the top-right X exists. We rely on the choices being readable instead."""
    return True


def open_settings(win, page):
    click_n(win, HAMBURGER[0], HAMBURGER[1], pause=1.2)
    click_n(win, MENU_SETTINGS[0], MENU_SETTINGS[1], pause=1.8)
    click_n(win, TAB_BATTLE[0], TAB_BATTLE[1], pause=1.0)
    click_n(win, NAV[page][0], NAV[page][1], pause=1.0)


def close_settings(win):
    click_n(win, CLOSE_X[0], CLOSE_X[1], pause=1.0)


def read_all(win, keys=None):
    """Opens the settings pages and reads the chosen button of every known row. Returns {key: name or None}."""
    keys = keys or list(ROWS)
    result = {}
    pages = []
    for k in keys:
        if ROWS[k]["page"] not in pages:
            pages.append(ROWS[k]["page"])
    for page in pages:
        open_settings(win, page)
        img = shot(win)
        for k in keys:
            if ROWS[k]["page"] == page:
                name, sc = read_choice(img, ROWS[k])
                result[k] = name
        close_settings(win)
        time.sleep(0.4)
    return result


def check(win):
    """Prints a report. Returns True when every setting already has the wanted value."""
    cur = read_all(win)
    good = True
    for k, row in ROWS.items():
        v = cur.get(k)
        if v is None:
            log("? %s: 읽지 못했어요" % row["label"])
            good = False
        elif v == row["want"]:
            log("OK %s: %s" % (row["label"], v))
        else:
            log("X  %s: 지금 %s  (권장: %s)" % (row["label"], v, row["want"]))
            good = False
    return good, cur


def _save_backup(cur):
    if os.path.exists(BACKUP):
        return
    with open(BACKUP, "w", encoding="utf-8") as f:
        json.dump(cur, f, ensure_ascii=False, indent=1)


def _set(win, wanted):
    """wanted = {key: option name}. Clicks the buttons and reads them again to be sure."""
    pages = []
    for k in wanted:
        if ROWS[k]["page"] not in pages:
            pages.append(ROWS[k]["page"])
    done = {}
    for page in pages:
        open_settings(win, page)
        for k, opt in wanted.items():
            row = ROWS[k]
            if row["page"] != page:
                continue
            for attempt in range(3):
                img = shot(win)
                now, _ = read_choice(img, row)
                if now == opt:
                    done[k] = True
                    break
                click_n(win, row["opts"][opt], row["y"], pause=0.9)
            else:
                done[k] = False
        close_settings(win)
        time.sleep(0.4)
    return done


def set_recommended(win):
    """Changes every setting that is not at the wanted value. The old values are written to game_settings_backup.json
    (only the first time, so the very first state can always be restored)."""
    good, cur = check(win)
    if good:
        log("모든 설정이 이미 권장값이에요. 바꿀 것이 없어요.")
        return True
    readable = {k: v for k, v in cur.items() if v is not None}
    _save_backup(readable)
    wanted = {k: ROWS[k]["want"] for k, v in cur.items() if v != ROWS[k]["want"] and v is not None}
    done = _set(win, wanted)
    for k, ok in done.items():
        log(("바꿨어요: " if ok else "못 바꿨어요: ") + "%s → %s" % (ROWS[k]["label"], wanted[k]))
    return all(done.values())


def restore(win):
    if not os.path.exists(BACKUP):
        log("저장된 원래 값이 없어요 (아직 바꾼 적이 없어요).")
        return False
    with open(BACKUP, encoding="utf-8") as f:
        old = json.load(f)
    wanted = {k: v for k, v in old.items() if k in ROWS and v in ROWS[k]["opts"]}
    done = _set(win, wanted)
    for k, ok in done.items():
        log(("되돌렸어요: " if ok else "못 되돌렸어요: ") + "%s → %s" % (ROWS[k]["label"], wanted[k]))
    return all(done.values())


def main(mode="check"):
    win = find_game_window()
    if win is None:
        log("게임 창을 찾지 못했어요.")
        return
    try:
        win.activate()
    except Exception:
        pass
    time.sleep(0.5)
    if mode == "set":
        set_recommended(win)
    elif mode == "restore":
        restore(win)
    else:
        check(win)


if __name__ == "__main__":
    import sys
    main(sys.argv[1] if len(sys.argv) > 1 else "check")
