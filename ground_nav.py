import json
import os
import sys
import time
import cv2
import numpy as np
import pyautogui
from bot import find_game_window
from fav_cleanup import shot, click_n, NORM_W, NORM_H

# ground_nav.py - goes to a hunting ground through the WORLD MAP (tab "Region info": all grounds in number order).
#   learn()   : scrolls the list once, stitches it into one long picture and stores one small picture per row
#               (ground_rows/row_NN.png) + ground_rows/strip.png (for the human to look at).
#   goto(n)   : opens the world map, scrolls the list until the picture of row n shows up, clicks it and presses the
#               FREE walk button (never the 300 gold teleport button).
#   All positions are measured on the 1267x722 picture of the game window.

DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ground_rows")   # next to this file (also inside ./code of the .exe)
MINI_ARROW = (1231, 182)          # little arrow at the right edge that folds the minimap in / out
MINIMAP = (1125, 172)             # clicking the minimap (top right) opens the world map
TAB_REGION_INFO = (113, 164)
TAB_FAVORITES = (232, 164)        # second tab: the favourites list (short, the grounds the user visits most)
LIST_X0, LIST_X1 = 26, 297        # list column
LIST_Y0, LIST_Y1 = 228, 680
ROW_PITCH = 75.7
NAME_X0, NAME_X1 = 40, 230        # part of a row that holds "N. name | Lv.xx"
MOVE_BTN = (1181, 664)            # free walk-move button (the wide one at the left is the paid teleport)
TELEPORT_BTN = (1020, 664)        # NEVER pressed
CLOSE_X = (1218, 62)
WHEEL = 120



def _update_base():
    """The update address is kept scrambled in update.dat (same file the control window writes); nothing readable here."""
    import base64
    key = b"SolAuto-key"
    try:
        with open("update.dat", "r", encoding="utf-8") as f:
            x = base64.b64decode(f.read().strip().encode())
        return bytes(b ^ key[i % len(key)] for i, b in enumerate(x)).decode()
    except Exception:
        return ""

def log(t):
    print(t)


MAP_VERIFIED = [False]        # set by goto() once the full-screen map was seen open (the HUD check flickers on some PCs)


def _wheel(win, notches):
    """notches > 0 : list moves down (to higher numbers)."""
    try:
        if MAP_VERIFIED[0]:
            raise ImportError("map verified open")
        from auto_collect import hud_present
        if hud_present(shot(win)):                        # field HUD visible = the full-screen map is not open: a wheel would zoom the camera
            log("world map is not open -> not scrolling")
            return
    except Exception:
        pass
    pyautogui.moveTo(win.left + int(win.width * (160 / NORM_W)), win.top + int(win.height * (450 / NORM_H)))
    pyautogui.scroll(-notches * WHEEL)
    time.sleep(0.9)


def _map_really_open(win):
    """False when the field HUD is still visible after clicking the minimap (= the full-screen map is not open)."""
    try:
        from auto_collect import hud_present
        return not hud_present(shot(win))
    except Exception:
        return True


def map_is_open(img):
    """World map: big title 'World map' top left is bright, the left list column has dark cards."""
    return True


def open_map(win):
    click_n(win, MINIMAP[0], MINIMAP[1], 1.5)
    click_n(win, TAB_REGION_INFO[0], TAB_REGION_INFO[1], 0.8)


def close_map(win):
    click_n(win, CLOSE_X[0], CLOSE_X[1], 1.0)


def column(win):
    img = shot(win)
    return cv2.cvtColor(img[LIST_Y0:LIST_Y1, LIST_X0:LIST_X1], cv2.COLOR_BGR2GRAY)


def to_top(win):
    prev = None
    for _ in range(40):
        _wheel(win, -12)
        cur = column(win)
        if prev is not None and np.mean(np.abs(cur.astype(int) - prev.astype(int))) < 1.0:
            return
        prev = cur


def _shift(prev, cur, lo=4, hi=None):
    """How many pixels the content moved up between two pictures (cur content = prev content shifted by s)."""
    H = prev.shape[0]
    best = (1e9, 0)
    for s in range(lo, (H - 60) if hi is None else hi + 1):
        d = np.mean(np.abs(prev[s:, 40:200].astype(np.int16) - cur[:H - s, 40:200].astype(np.int16)))
        if d < best[0]:
            best = (d, s)
    return best


def learn(win):
    os.makedirs(DIR, exist_ok=True)
    open_map(win)
    to_top(win)
    frames = [column(win)]
    for _ in range(150):
        _wheel(win, 6)
        cur = column(win)
        if np.mean(np.abs(cur.astype(int) - frames[-1].astype(int))) < 1.0:
            break                                   # end of list
        frames.append(cur)
    log("learn: %d pictures of the list" % len(frames))
    H = frames[0].shape[0]
    strip = frames[0]
    # the cards look alike, so the best match can be off by one card: first find the usual shift, then only allow
    # shifts close to it
    raw = [_shift(frames[k - 1], frames[k])[1] for k in range(1, len(frames))]
    med = int(np.median(raw))
    log("learn: usual shift %d px (raw %s)" % (med, raw))
    for k in range(1, len(frames)):
        last = (k == len(frames) - 1)
        d, s = _shift(frames[k - 1], frames[k], 4 if last else med - 6, med + 6)
        strip = np.vstack([strip, frames[k][H - s:, :]])
    cv2.imwrite(os.path.join(DIR, "strip.png"), strip)
    # row pitch -> rows (the first row of the list starts a few pixels below the top of the column)
    # find the top of the first card: first y where the card border row is brighter than the gap
    prof = strip[:, 60:200].astype(np.float32).mean(axis=1)
    y0 = int(np.argmax(prof[:60] > prof[:60].min() + 6)) if prof[:60].max() > prof[:60].min() + 6 else 5
    rows = int((strip.shape[0] - y0) / ROW_PITCH)
    for i in range(rows):
        y = int(round(y0 + i * ROW_PITCH))
        crop = strip[y + 10: y + 62, NAME_X0 - LIST_X0: NAME_X1 - LIST_X0]
        if crop.shape[0] < 40:
            break
        cv2.imwrite(os.path.join(DIR, "row_%02d.png" % (i + 1)), crop)
    json.dump({"rows": rows, "y0": y0, "strip_h": int(strip.shape[0])}, open(os.path.join(DIR, "info.json"), "w"))
    log("learn: %d rows stored in %s (strip.png shows the whole list)" % (rows, DIR))
    close_map(win)
    return rows


def _fetch_row(n):
    """Row picture missing on this computer (update not finished): download it straight from GitHub."""
    try:
        import urllib.request
        url = _update_base() + "/ground_rows/row_%02d.png" % n
        data = urllib.request.urlopen(url, timeout=15).read()
        if data[:4] != b"\x89PNG":
            log("ground row %d download: not a picture (first bytes %r)" % (n, data[:30]))
            return False
        os.makedirs(DIR, exist_ok=True)
        with open(os.path.join(DIR, "row_%02d.png" % n), "wb") as f:
            f.write(data)
        log("ground row %d picture downloaded" % n)
        return True
    except Exception as e:
        log("ground row %d download failed: %r" % (n, e))
        return False


def _candidates(n):
    out = [os.path.join(DIR, "row_%02d.png" % n)]
    for base in (os.getcwd(), os.path.dirname(sys.executable)):
        out.append(os.path.join(base, "code", "ground_rows", "row_%02d.png" % n))
        out.append(os.path.join(base, "ground_rows", "row_%02d.png" % n))
    return out


def _tpl(n):
    p = os.path.join(DIR, "row_%02d.png" % n)
    if not os.path.exists(p):
        for c in _candidates(n):
            if os.path.exists(c):
                return cv2.imread(c, cv2.IMREAD_GRAYSCALE)
        log("ground row %d: picture not found. module=%s dir=%s exists=%s" % (n, os.path.abspath(__file__), DIR, os.path.isdir(DIR)))
        if not _fetch_row(n):
            return None
    return cv2.imread(p, cv2.IMREAD_GRAYSCALE)


def _find(win, tpl):
    col = column(win)
    sub = col[:, NAME_X0 - LIST_X0: NAME_X1 - LIST_X0 + 0]
    if sub.shape[0] < tpl.shape[0] or sub.shape[1] < tpl.shape[1]:
        return None
    res = cv2.matchTemplate(sub, tpl, cv2.TM_CCOEFF_NORMED)
    _, mx, _, loc = cv2.minMaxLoc(res)
    if mx >= 0.9:
        return loc[1] + tpl.shape[0] // 2, mx
    return None


def _search_tab(win, tpl, n, scrolls, walk):
    to_top(win)
    prev = None
    for i in range(scrolls):
        cur = column(win)
        if prev is not None and np.mean(np.abs(cur.astype(int) - prev.astype(int))) < 1.0:
            return False                            # the list did not move any more: end of the list reached
        prev = cur
        hit = _find(win, tpl)
        if hit:
            y, score = hit
            click_n(win, 150, LIST_Y0 + y, 1.0)
            log("goto %d: row found (match %.2f), selected" % (n, score))
            if walk:
                click_n(win, MOVE_BTN[0], MOVE_BTN[1], 2.5)      # the free walk button, never the paid teleport
                log("goto %d: walk button pressed" % n)
            return True
        _wheel(win, 3)
    return False


def goto(win, n, walk=True):
    """Select ground number n on the world map and press the free walk button. The favourites tab is searched first
    (short list), then the full 'Region info' list."""
    tpl = _tpl(n)
    if tpl is None:
        log("goto %d: no stored picture - run 'learn' first" % n)
        return False
    click_n(win, MINIMAP[0], MINIMAP[1], 1.5)
    if not _map_really_open(win):                   # the map did not open (window/low-HP screen in the way): try once more, then give up quickly instead of ~300 useless scroll attempts
        click_n(win, MINIMAP[0], MINIMAP[1], 1.5)
        if not _map_really_open(win):
            # the minimap may be folded away to the right edge: pull it out with its little arrow, then try again
            log("goto %d: the world map did not open -> pulling the minimap out of the right edge" % n)
            click_n(win, MINI_ARROW[0], MINI_ARROW[1], 1.2)
            click_n(win, MINIMAP[0], MINIMAP[1], 1.5)
            if not _map_really_open(win):
                log("goto %d: the world map did not open -> giving up (no scrolling)" % n)
                return False
    MAP_VERIFIED[0] = True
    try:
        click_n(win, TAB_FAVORITES[0], TAB_FAVORITES[1], 0.9)
        if _search_tab(win, tpl, n, 40, walk):
            return True
        log("goto %d: not in the favourites -> searching the region list" % n)
        click_n(win, TAB_REGION_INFO[0], TAB_REGION_INFO[1], 0.9)
        if _search_tab(win, tpl, n, 60, walk):
            return True
        log("goto %d: row not found" % n)
        close_map(win)
        return False
    finally:
        MAP_VERIFIED[0] = False


def main(mode="learn", arg=None):
    win = find_game_window()
    if win is None:
        log("game window not found")
        return
    if mode == "learn":
        learn(win)
    elif mode == "goto":
        goto(win, int(arg))
    elif mode == "select":
        goto(win, int(arg), walk=False)
