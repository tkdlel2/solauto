import os
import time
import cv2
import numpy as np
import pyautogui
from fav_cleanup import shot, click_n
import town_shop as TS

# revive.py - the character died: revive (Space), then restore the death penalty (experience tab, item tab) with the free
# restores / restore scrolls the game gives, then close the window.  Pictures in shop_tpl/.


def dead_screen(img):
    return TS.find(img, "death_loss.png", 0.8) is not None


def revive(win, log, limit=90):
    """Press Space until the death screen is gone (the game also revives by itself after a while)."""
    t0 = time.time()
    while time.time() - t0 < limit:
        if not dead_screen(shot(win)):
            time.sleep(5.0)                                   # slow and sure: let the field load completely
            return True
        pyautogui.press("space")
        time.sleep(2.0)
    log("revive: death screen did not go away")
    return False


def window_open(img):
    return TS.find(img, "restore_title.png", 0.8) is not None


def do_one(win, log):
    """Restore the first entry of the open tab. False when nothing could be restored."""
    img = shot(win)
    row = TS.find(img, "row_del.png", 0.7)
    if row is None:
        return False
    click_n(win, row[0], row[1], 1.5)
    pyautogui.press("space")
    time.sleep(2.0)
    ok = None
    for _ in range(3):                               # look for the confirm window several times (it can be slow)
        ok = TS.find(shot(win), "confirm_ok.png", 0.75)
        if ok is not None:
            break
        time.sleep(1.0)
    if ok is None:                                   # the Space key did not press the restore button: click it
        b = TS.find(shot(win), "restore_btn.png", 0.75)
        if b is None:
            return False
        click_n(win, b[0], b[1], 2.0)
        for _ in range(3):
            ok = TS.find(shot(win), "confirm_ok.png", 0.75)
            if ok is not None:
                break
            time.sleep(1.0)
        if ok is None:
            return False
    click_n(win, ok[0], ok[1], 3.0)                  # wait until the list has refreshed
    return True


def restore_penalty(win, log):
    img = shot(win)
    icon = TS.find(img, "restore_icon.png", 0.8)
    if icon is None:
        log("restore: no death penalty icon (nothing to restore)")
        return True
    click_n(win, icon[0], icon[1], 3.0)
    if not window_open(shot(win)):
        time.sleep(2.0)
        if not window_open(shot(win)):
            log("restore: window did not open")
            return False
    for tab, label in (("tab_exp.png", "experience"), ("tab_item.png", "items")):
        t = TS.find(shot(win), tab, 0.7)
        if t is not None:
            click_n(win, t[0], t[1], 2.0)
        n = 0
        for _ in range(60):
            if not do_one(win, log):
                time.sleep(2.5)                       # the list may still be refreshing: look again (twice) before giving up
                if not do_one(win, log):
                    time.sleep(2.5)
                    if not do_one(win, log):
                        break
            n += 1
        log("restore: %s tab -> %d restored" % (label, n))
    x = TS.find(shot(win), "restore_x.png", 0.8)
    if x is not None and window_open(shot(win)):
        click_n(win, x[0], x[1], 1.5)
    return True


def recover(win, log):
    log("the character died -> reviving")
    if not revive(win, log):
        return False
    try:
        restore_penalty(win, log)
    except Exception as e:
        log("restore failed: %s" % e)
    # revived somewhere that may not be a town: always press the return scroll (F5) several times, then wait for the cast
    time.sleep(3.0)
    for _ in range(3):
        pyautogui.press("f5")
        time.sleep(0.8)
    log("return scroll (F5) pressed after the restore")
    time.sleep(25.0)
    return True


# ---- the second character of the account (the small panel under the HUD: "Lv.58 name / 자동 사냥 중 / [전환]")
REGION = (100, 260, 0, 520)          # y0, y1, x0, x1 of the HUD corner in the normalized picture


def _crop_find(img, name, thr):
    y0, y1, x0, x1 = REGION
    f = TS.find(img[y0:y1, x0:x1], name, thr)
    return None if f is None else (f[0] + x0, f[1] + y0, f[2])


def companion_dead(img):
    """The panel shows the red word '사망' (dead) for the other character."""
    # red '사망' (dead) or '대기 중' (waiting / not responding) instead of '자동 사냥 중'
    return _crop_find(img, "comp_dead.png", 0.75) is not None or _crop_find(img, "comp_wait.png", 0.75) is not None


def switch_character(win, log):
    f = _crop_find(shot(win), "comp_switch.png", 0.62)
    if f is None:
        log("switch: the switch button was not found")
        return False
    click_n(win, f[0], f[1], 4.0)
    log("switched character")
    return True


# ---- which character is the MAIN one? (the picture of the class emblem + level circle in the HUD corner)
MAIN_FILE = "main_id.png"
MAIN_BOX = (12, 72, 20, 94)          # y0, y1, x0, x1 in the normalized picture


def _main_crop(img):
    y0, y1, x0, x1 = MAIN_BOX
    return cv2.cvtColor(img[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)


def learn_main(win, log, force=False):
    """Remember how the main character looks (done once; the hunt tab has a button to do it again)."""
    if os.path.exists(MAIN_FILE) and not force:
        return False
    img = shot(win)
    cv2.imwrite(MAIN_FILE, _main_crop(img))
    log("main character picture saved (%s)" % MAIN_FILE)
    return True


def is_main(img):
    """True / False, or None when it cannot be told (not learned yet)."""
    t = cv2.imread(MAIN_FILE, cv2.IMREAD_GRAYSCALE) if os.path.exists(MAIN_FILE) else None
    if t is None:
        return None
    c = _main_crop(img)
    if c.shape != t.shape:
        return None
    res = cv2.matchTemplate(c, t, cv2.TM_CCOEFF_NORMED)
    return float(res.max()) >= 0.7


def ensure_main(win, log, hud_ok):
    """The MAIN character must be the one that is in front: switch back (up to 3 tries) when the other one is."""
    img = shot(win)
    if not hud_ok(img):
        return True
    m = is_main(img)
    if m is None or m:
        return True
    for k in range(3):
        log("the other character is in front -> switching back to the main character (try %d)" % (k + 1))
        if not switch_character(win, log):
            time.sleep(3.0)
            continue
        time.sleep(2.0)
        m = is_main(shot(win))
        if m is None or m:
            log("main character is in front again")
            return True
    log("could not get the main character back in front")
    return False
