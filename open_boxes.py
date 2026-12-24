import os
import time
import cv2
import numpy as np
import pyautogui
from bot import find_game_window
from fav_cleanup import shot, click_n

# open_boxes.py - opens the unidentified equipment items ("미확인 일반 장비" white, "미확인 고급 장비" green) in the bag.
#   Flow in the game: click the tile (selects it) -> click it again (a "구성품 획득" dialog opens, count already = all)
#   -> press "사용 (N)" -> reward screen ("화면을 터치 시 창을 닫습니다") -> click anywhere.
#   Tiles are found by the big white "?" on the item picture (box_tpl/q_glyph.png). The dialog is checked with its own
#   picture (box_tpl/dlg_icon.png) and its colour: a blue (rare) or other-coloured picture is cancelled, not used.
#   Nothing here deletes or dismantles anything.

TPL_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "box_tpl")
DEBUG_DIR = "box_debug"
GRID = (915, 150, 1195, 545)           # bag item grid on the 1267x722 picture (x0, y0, x1, y1)
ALL_TAB = (1220, 185)
CLOSE_X = (1218, 62)
BAG_ICON = (1162, 66)
DLG_BOX = (330, 240, 600, 420)
DLG_USE = (699, 581)
DLG_CANCEL = (537, 581)
REWARD_TAP = (640, 500)
TILE_SCORE = 0.74
MAX_USES = 40
LEFT_OVER = False        # True when an unidentified item was found but could not be opened (bag full?)


def log(t):
    print(t)


def _gray(img):
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)


def _tpl(name):
    return cv2.imread(os.path.join(TPL_DIR, name), cv2.IMREAD_GRAYSCALE)


def find_tiles(img, thr=TILE_SCORE):
    """Centres (x, y) and scores of tiles that show the '?' picture, inside the bag grid."""
    t = _tpl("q_glyph.png")
    if t is None:
        return []
    x0, y0, x1, y1 = GRID
    sub = _gray(img)[y0:y1, x0:x1]
    r = cv2.matchTemplate(sub, t, cv2.TM_CCOEFF_NORMED)
    out = []
    r2 = r.copy()
    for _ in range(12):
        m = np.unravel_index(r2.argmax(), r2.shape)
        sc = float(r2[m])
        if sc < 0.6:
            break
        cx = x0 + int(m[1]) + t.shape[1] // 2
        cy = y0 + int(m[0]) + t.shape[0] // 2
        r2[max(0, m[0] - 25):m[0] + 25, max(0, m[1] - 25):m[1] + 25] = 0
        if sc >= thr:
            out.append((cx, cy, sc))
        else:
            _debug(img, cx, cy, sc)
    out.sort(key=lambda a: (a[1], a[0]))
    return out


def _debug(img, cx, cy, sc):
    try:
        os.makedirs(DEBUG_DIR, exist_ok=True)
        cv2.imwrite(os.path.join(DEBUG_DIR, "cand_%s_%d.png" % (time.strftime("%H%M%S"), int(sc * 100))),
                    img[max(0, cy - 40):cy + 40, max(0, cx - 40):cx + 40])
    except Exception:
        pass


def dialog_state(img):
    """None (no dialog), 'ok' (a white/green unidentified item dialog) or 'other' (another picture / colour)."""
    t = _tpl("dlg_icon.png")
    if t is None:
        return None
    x0, y0, x1, y1 = DLG_BOX
    reg = img[y0:y1, x0:x1]
    r = cv2.matchTemplate(_gray(reg), t, cv2.TM_CCOEFF_NORMED)
    m = np.unravel_index(r.argmax(), r.shape)
    if float(r.max()) < 0.6:
        return None
    ic = reg[m[0]:m[0] + t.shape[0], m[1]:m[1] + t.shape[1]]
    b, g, rr = ic[:, :, 0].mean(), ic[:, :, 1].mean(), ic[:, :, 2].mean()
    if b - rr > 12 and b > g:                  # bluish = rare or better: never open
        return "other"
    return "ok"


def bag_is_open(img):
    import weight as WT
    return WT.bag_is_open(img)


def open_bag(win):
    import weight as WT
    return WT.open_bag(win)


def close_bag(win):
    import weight as WT
    WT.close_bag(win)


def _wheel(win, n, up):
    """Only scrolls while the bag is really open: a mouse wheel on the field screen zooms the game camera."""
    if not bag_is_open(shot(win)):
        log("bag is not open -> not scrolling (it would zoom the camera)")
        return False
    x = win.left + int(1060 * win.width / 1267)
    y = win.top + int(350 * win.height / 722)
    pyautogui.moveTo(x, y)
    pyautogui.scroll(120 * n if up else -120 * n)
    time.sleep(0.6)
    return True


def use_one(win, cx, cy):
    """Select the tile, click it again, check the dialog, use it. Returns 'used', 'skipped' or 'nodialog'."""
    click_n(win, cx, cy, 0.9)
    click_n(win, cx, cy, 1.2)
    img = shot(win)
    st = dialog_state(img)
    if st is None:
        log("  no dialog after the second click (not an openable item?) -> left alone")
        return "nodialog"
    if st != "ok":
        log("  dialog of another colour (rare or better) -> cancelled")
        click_n(win, DLG_CANCEL[0], DLG_CANCEL[1], 0.8)
        return "skipped"
    click_n(win, DLG_USE[0], DLG_USE[1], 2.5)
    click_n(win, REWARD_TAP[0], REWARD_TAP[1], 1.0)
    return "used"


def run(win):
    """Opens every unidentified white/green equipment item in the bag. Returns the number of stacks used."""
    img = open_bag(win)
    if not bag_is_open(img):
        log("bag did not open")
        return 0
    click_n(win, ALL_TAB[0], ALL_TAB[1], 0.8)
    global LEFT_OVER
    LEFT_OVER = False
    used = 0
    skipped = set()
    tries = {}
    for _ in range(MAX_USES):
        _wheel(win, 30, True)
        found = None
        prev = None
        for page in range(24):                       # scroll down in small steps until the bottom of the bag
            img = shot(win)
            tiles = [t for t in find_tiles(img) if (t[0] // 20, t[1] // 20) not in skipped]
            if tiles:
                found = tiles[0]
                break
            gx0, gy0, gx1, gy1 = GRID
            cur = cv2.cvtColor(img[gy0:gy1, gx0:gx1], cv2.COLOR_BGR2GRAY).astype(np.int16)
            if prev is not None and float(np.mean(np.abs(cur - prev))) < 1.0:
                break                                 # the picture did not move: bottom reached
            prev = cur
            _wheel(win, 3, False)
        if found is None:
            break
        cx, cy, sc = found
        key = (cx // 20, cy // 20)
        tries[key] = tries.get(key, 0) + 1
        if tries[key] > 2:
            log("unidentified item at (%d,%d) is still there after using it: the bag is probably full -> later" % (cx, cy))
            skipped.add(key)
            LEFT_OVER = True
            continue
        log("unidentified item at (%d,%d) score %.2f" % (cx, cy, sc))
        res = use_one(win, cx, cy)
        if res == "used":
            used += 1
        else:
            skipped.add((cx // 20, cy // 20))
        if not bag_is_open(shot(win)):
            click_n(win, BAG_ICON[0], BAG_ICON[1], 1.2)
    # close whatever is still open
    for _ in range(3):
        if bag_is_open(shot(win)):
            close_bag(win)
    log("unidentified items opened: %d" % used)
    return used


def main(mode="run"):
    win = find_game_window()
    if win is None:
        log("game window not found")
        return
    if mode == "scan":
        open_bag(win)
        img = shot(win)
        click_n(win, ALL_TAB[0], ALL_TAB[1], 0.8)
        log("tiles: %s" % find_tiles(shot(win), 0.6))
        close_bag(win)
    else:
        run(win)
