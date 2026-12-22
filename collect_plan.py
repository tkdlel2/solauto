import json
import os
import time
import cv2
import numpy as np
import pyautogui
from bot import find_game_window
from fav_cleanup import (shot, click_n, tile_xs, has_monster_link, popup_is_open, close_popup, popup_classes,
                         LINK_CLICK, POPUP_ROW_YS, NORM_W, NORM_H)
import ground_nav as GN

# collect_plan.py - builds the hunting plan from the COLLECTION screen:
#   tab "incomplete" + the filter the player chose in the game -> every item slot of every listed collection ->
#   the FIRST hunting ground of its "monster kill" source list (only grounds 1..MAX_MAP, no tower / sky island)
#   -> the number of that ground (read through the world map: the selected row of the region list is compared with
#   the stored row pictures of ground_nav.learn).
#   Result: hunt_plan.json = {"grounds": {"39": 4, ...}, "built": "time"}  (ground -> number of item slots found there)

PLAN_FILE = "hunt_plan.json"
MAX_MAP = 39
TAB_INCOMPLETE = (178, 664)            # "incomplete" tab at the bottom left of the collection screen
LIST_X = (95, 330)                     # name text of a row
LIST_Y0, LIST_Y1 = 150, 600            # visible part of the list (1267x722 picture)
ARROW_X = 945                          # move arrow of the first row in the source pop-up
WHEEL = 120


def log(t):
    print(t)


def row_centers(img):
    """Centers of the collection rows: the bold white name line of each row (about 14 px tall), +7 px for the middle of the row."""
    reg = cv2.cvtColor(img[LIST_Y0:LIST_Y1, LIST_X[0]:LIST_X[1]], cv2.COLOR_BGR2GRAY)
    bright = (reg > 200).sum(axis=1)
    ys, run = [], 0
    for i, v in enumerate(bright):
        if v >= 6:
            run += 1
        else:
            if run >= 9:
                ys.append(LIST_Y0 + i - run // 2)
            run = 0
    return [y + 7 for y in ys]


def sig(img, y):
    return cv2.cvtColor(img[y - 20: y + 20, 95:330], cv2.COLOR_BGR2GRAY)


def same(a, b):
    if a.shape != b.shape or a[6:34].std() < 1e-3:
        return False
    return float(cv2.matchTemplate(b, a[6:34], cv2.TM_CCOEFF_NORMED).max()) > 0.97


def selected_ground(win):
    """World map is open: number of the highlighted row of the region list (None when unsure)."""
    col = GN.column(win)
    sub = col[:, GN.NAME_X0 - GN.LIST_X0: GN.NAME_X1 - GN.LIST_X0]
    hits = []
    for n in range(1, 80):
        t = GN._tpl(n)
        if t is None:
            break
        if sub.shape[0] < t.shape[0] or sub.shape[1] < t.shape[1]:
            continue
        r = cv2.matchTemplate(sub, t, cv2.TM_CCOEFF_NORMED)
        _, mx, _, loc = cv2.minMaxLoc(r)
        if mx >= 0.9:
            yc = loc[1] + t.shape[0] // 2
            border = float(col[max(0, yc - 24): yc + 24, 0:4].mean())      # the chosen card has a bright outline
            hits.append((border, n))
    if not hits:
        return None
    hits.sort(reverse=True)
    if len(hits) > 1 and hits[0][0] - hits[1][0] < 15:
        return None
    return hits[0][1]


def ground_of_tile(win, x, y, tag):
    """Click one item slot -> its first monster ground. Returns (number or None, why)."""
    click_n(win, x, y, 0.8)
    img = shot(win)
    if not has_monster_link(img):
        return None, "no monster source"
    click_n(win, LINK_CLICK[0], LINK_CLICK[1], 1.2)
    img = shot(win)
    if not popup_is_open(img):
        return None, "pop-up did not open"
    classes = popup_classes(img)
    if not classes:
        close_popup(win)
        return None, "no rows read"
    if classes[0][0] == "far":
        close_popup(win)
        return None, "far / tower (%s)" % classes[0][1]
    click_n(win, ARROW_X, POPUP_ROW_YS[0], 2.2)                 # move arrow -> world map with that ground selected
    n = None
    for _ in range(3):
        n = selected_ground(win)
        if n is not None:
            break
        time.sleep(0.8)
    click_n(win, GN.CLOSE_X[0], GN.CLOSE_X[1], 1.2)             # back to the collection
    if popup_is_open(shot(win)):
        close_popup(win)
    if n is None:
        return None, "ground not recognised"
    return n, "ok"


def build(win, max_rows=60):
    """Collection screen must be open. Returns {ground: slots}."""
    os.makedirs("plan_debug", exist_ok=True)
    click_n(win, TAB_INCOMPLETE[0], TAB_INCOMPLETE[1], 1.0)
    pyautogui.moveTo(win.left + int(500 * win.width / NORM_W), win.top + int(400 * win.height / NORM_H))
    for _ in range(6):                                          # list to the top
        pyautogui.scroll(15 * WHEEL)
        time.sleep(0.4)
    seen, grounds, skipped = [], {}, {}
    rows_done = 0
    stale = 0
    while rows_done < max_rows and stale < 2:
        img = shot(win)
        cs = row_centers(img)
        cv2.imwrite("plan_debug/page_%02d.png" % (rows_done), img)
        new = 0
        for y in cs:
            if y < LIST_Y0 + 20 or y > LIST_Y1 - 25:
                continue
            s = sig(img, y)
            if any(same(s, o) for o in seen):
                continue
            seen.append(s)
            new += 1
            rows_done += 1
            for k, x in enumerate(tile_xs(img, y)):
                n, why = ground_of_tile(win, x, y, "r%d_t%d" % (rows_done, k))
                log("row %d slot %d -> %s" % (rows_done, k + 1, (str(n) + " ok") if n else why))
                if n is not None:
                    if n <= MAX_MAP:
                        grounds[n] = grounds.get(n, 0) + 1
                    else:
                        skipped[n] = skipped.get(n, 0) + 1
                img = shot(win)                                  # the screen may have shifted a little
            if rows_done >= max_rows:
                break
        stale = stale + 1 if new == 0 else 0
        pyautogui.moveTo(win.left + int(500 * win.width / NORM_W), win.top + int(400 * win.height / NORM_H))
        pyautogui.scroll(-16 * WHEEL)
        time.sleep(0.8)
    plan = {"grounds": {str(k): v for k, v in sorted(grounds.items())}, "too_far": {str(k): v for k, v in skipped.items()},
            "rows": rows_done, "built": time.strftime("%Y-%m-%d %H:%M:%S")}
    json.dump(plan, open(PLAN_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    log("plan: %s" % plan["grounds"])
    return plan


def open_collection(win):
    click_n(win, 1216, 61, 1.0)            # main menu
    click_n(win, 1092, 174, 2.0)           # "Collection" icon of the menu


def close_collection(win):
    click_n(win, GN.CLOSE_X[0], GN.CLOSE_X[1], 1.0)


def load_plan():
    try:
        return json.load(open(PLAN_FILE, "r", encoding="utf-8"))
    except Exception:
        return None


def main(mode="build", arg=None):
    win = find_game_window()
    if win is None:
        log("game window not found")
        return
    if mode == "build":
        open_collection(win)
        try:
            build(win, int(arg or 60))
        finally:
            close_collection(win)
    elif mode == "rows":                         # test: only show what the row finder sees (collection screen must be open)
        img = shot(win)
        cs = row_centers(img)
        log("rows at y = %s" % cs)
        for y in cs:
            log("  y=%d slots at x=%s" % (y, tile_xs(img, y)))
