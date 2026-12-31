import os
import time
import cv2
import numpy as np
import pyautogui
from fav_cleanup import shot, click_n

# town_shop.py - after the return scroll (F5) the character stands in town: buy new return scrolls.
#   1. open the NPC quick-move list (minimap "NPC" badge) and press the "[잡화 상인]" row
#   2. in the shop press "자동 구매" (auto purchase list) then "구매"
#   3. close the shop with ESC (one press only, and only while the shop is open)
# Everything is found by pictures in shop_tpl/ (so it works wherever the NPC stands); in-game Nine only.

DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shop_tpl")   # next to this file (also inside ./code of the .exe)
SCALES = (1.0, 0.92, 1.08, 0.85, 1.16)


def _tpl(name):
    return cv2.imread(os.path.join(DIR, name))


def find(img, name, thr=0.72):
    """Best match of a template over a few scales -> (cx, cy, score) in the normalized picture, or None."""
    t = _tpl(name)
    if t is None:
        return None
    best = None
    for s in SCALES:
        tt = cv2.resize(t, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s != 1.0 else t
        if tt.shape[0] >= img.shape[0] or tt.shape[1] >= img.shape[1]:
            continue
        r = cv2.matchTemplate(img, tt, cv2.TM_CCOEFF_NORMED)
        _, mx, _, loc = cv2.minMaxLoc(r)
        if best is None or mx > best[2]:
            best = (loc[0] + tt.shape[1] // 2, loc[1] + tt.shape[0] // 2, float(mx))
    if best is not None and best[2] >= thr:
        return best
    # fallback: grayscale (a low-HP red screen tint spoils the colour match; the shapes are still there)
    try:
        g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        gt = cv2.cvtColor(t, cv2.COLOR_BGR2GRAY)
        gbest = None
        for s in SCALES:
            tt = cv2.resize(gt, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s != 1.0 else gt
            if tt.shape[0] >= g.shape[0] or tt.shape[1] >= g.shape[1]:
                continue
            r = cv2.matchTemplate(g, tt, cv2.TM_CCOEFF_NORMED)
            _, mx, _, loc = cv2.minMaxLoc(r)
            if gbest is None or mx > gbest[2]:
                gbest = (loc[0] + tt.shape[1] // 2, loc[1] + tt.shape[0] // 2, float(mx))
        if gbest is not None and gbest[2] >= max(thr, 0.75):
            return gbest
    except Exception:
        pass
    return None


def shop_open(img):
    return find(img, "shop_title.png", 0.7) is not None and find(img, "auto_buy.png", 0.7) is not None


def hud_ok(win):
    try:
        import auto_collect as AC
        return AC.hud_present(shot(win))
    except Exception:
        return True


def open_shop(win, log):
    for attempt in range(3):
        img = shot(win)
        if shop_open(img):
            return True
        row = find(img, "npc_row1.png", 0.7)
        if row is None:
            btn = find(img, "npc_btn.png", 0.7)
            if btn is None:
                log("shop: NPC badge not found (attempt %d) -> using its fixed place" % (attempt + 1))
                btn = (1216, 159, 0.0)             # the badge always sits at the same place of the picture (red low-HP screen can hide it from the template)
            click_n(win, btn[0], btn[1], 1.2)
            img = shot(win)
            row = find(img, "npc_row1.png", 0.6)
            if row is None:
                log("shop: '[잡화 상인]' row not found in the NPC list -> using its fixed place")
                row = (1075, 328, 0.0)             # first row of the list = the general merchant, always at the same place
        click_n(win, row[0], row[1], 1.0)
        for _ in range(20):                       # the character walks to the merchant: wait until the shop opens
            time.sleep(1.0)
            if shop_open(shot(win)):
                return True
        log("shop: did not open after walking (attempt %d)" % (attempt + 1))
    return False


def buy_return_scrolls(win, cfg, log):
    log("shop: buying return scrolls (in-game Nine only)")
    if not open_shop(win, log):
        log("shop: could not open the shop")
        return False
    time.sleep(1.0)
    img = shot(win)
    ab = find(img, "auto_buy.png", 0.7)
    if ab is None:
        log("shop: auto-buy button not found")
        pyautogui.press("esc")
        return False
    b = None
    for k in range(4):                            # a click is sometimes lost: click the auto-buy button again until the buy window shows up
        click_n(win, ab[0], ab[1], 1.5)
        img = shot(win)
        b = find(img, "buy.png", 0.7)
        if b is not None:
            break
        log("shop: auto-buy click %d did not open the buy window -> clicking again" % (k + 1))
        time.sleep(0.8)
        ab2 = find(shot(win), "auto_buy.png", 0.7)
        if ab2 is not None:
            ab = ab2
    if b is None:
        log("shop: buy button not found")
    else:
        for k in range(3):                        # press the buy button again if its window is still there afterwards
            click_n(win, b[0], b[1], 2.0)
            log("shop: purchase pressed")
            b2 = find(shot(win), "buy.png", 0.7)
            if b2 is None:
                break
            b = b2
            log("shop: the buy window is still open -> pressing again")
    time.sleep(1.0)
    for _ in range(3):                            # ESC only while the shop is still open (never twice on the field screen)
        if not shop_open(shot(win)):
            break
        pyautogui.press("esc")
        time.sleep(1.5)
    ok = hud_ok(win)
    log("shop: done, back on the field screen" if ok else "shop: field screen not confirmed")
    return ok
