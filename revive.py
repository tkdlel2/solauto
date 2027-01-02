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
    return TS.find(img, "restore_title.png", 0.6) is not None      # open window scores ~0.85 on a quiet background, closed <= 0.47; a busy background lowers it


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
    icon = None
    for _ in range(8):                               # the icon appears a few seconds after the revive: look for ~16 s before concluding there is nothing
        icon = TS.find(shot(win), "restore_icon.png", 0.8)
        if icon is not None:
            break
        time.sleep(2.0)
    if icon is None:
        log("restore: no death penalty icon (nothing to restore)")
        return True
    opened = False
    for k in range(3):                               # a click is sometimes lost: click the icon again (only while the window is clearly not there)
        click_n(win, icon[0], icon[1], 3.0)
        if window_open(shot(win)):
            opened = True
            break
        time.sleep(2.0)
        if window_open(shot(win)):
            opened = True
            break
        log("restore: window did not open (try %d)" % (k + 1))
        ic2 = TS.find(shot(win), "restore_icon.png", 0.8)
        if ic2 is None:
            break                                    # the icon is gone: the window may be open and only not recognised -> carry on below
        icon = ic2
    if not opened:
        if TS.find(shot(win), "restore_icon.png", 0.8) is not None:
            log("restore: window did not open")
            return False
        log("restore: icon gone, trying the tabs anyway")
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
    try:                                             # the HP guard must not click the scroll slot while the revive / restore windows are open
        import auto_collect as _ac
        _ac.GUARD_QUIET_UNTIL[0] = max(_ac.GUARD_QUIET_UNTIL[0], time.time() + 120)     # never shorten a longer quiet window (companion_recover sets 600 s)
    except Exception:
        pass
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


def switch_button(img):
    """The switch button of the character panel -> (x, y, score) or None. The panel is half transparent, so the colour match depends on the
    scenery behind it: when that fails, look at the button's FIXED place in grayscale (position + shape together are reliable enough)."""
    f = _crop_find(img, "comp_switch.png", 0.62)
    if f is not None:
        return f
    try:
        t = cv2.cvtColor(TS._tpl("comp_switch.png"), cv2.COLOR_BGR2GRAY)
        g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        X0, Y0 = 330, 170
        w = g[Y0:Y0 + 60, X0:X0 + 80]
        best = None
        for s in (0.92, 1.0, 1.08):
            tt = cv2.resize(t, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s != 1.0 else t
            if tt.shape[0] >= w.shape[0] or tt.shape[1] >= w.shape[1]:
                continue
            _, mx, _, loc = cv2.minMaxLoc(cv2.matchTemplate(w, tt, cv2.TM_CCOEFF_NORMED))
            if best is None or mx > best[2]:
                best = (X0 + loc[0] + tt.shape[1] // 2, Y0 + loc[1] + tt.shape[0] // 2, float(mx))
        if best is not None and best[2] >= 0.36:
            return best
    except Exception:
        pass
    return None


SWITCH_AT = 0.0                       # when the character was switched last (quest mode clicks the quest again after a switch)


def switch_character(win, log):
    f = switch_button(shot(win))
    if f is None:
        log("switch: the switch button was not found")
        return False
    click_n(win, f[0], f[1], 4.0)
    log("switched character")
    global SWITCH_AT
    SWITCH_AT = time.time()
    return True


# ---- which character is the MAIN one?  The companion panel under the HUD shows the NAME of the OTHER character:
#      main in front -> it shows the sub's name, sub in front -> it shows the main's name. (Not the level: it changes.)
_DIAG_AT = 0.0
MAIN_FILE = "main_front.png"         # the panel name as it looks while the MAIN character is in front
OTHER_FILE = "sub_front.png"         # the panel name as it looks while the SUB character is in front
MAIN_BOX = (170, 190, 158, 206)      # y0, y1, x0, x1 in the normalized picture (the name text only, not "Lv.xx")


def _main_crop(img):
    y0, y1, x0, x1 = MAIN_BOX
    return cv2.cvtColor(img[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)


def _score(c, path):
    t = cv2.imread(path, cv2.IMREAD_GRAYSCALE) if os.path.exists(path) else None
    if t is None or c.shape != t.shape or float(c.std()) < 3.0 or float(t.std()) < 3.0:
        return None
    return float(cv2.matchTemplate(c, t, cv2.TM_CCOEFF_NORMED).max())


def learn_main(win, log, force=False):
    """The character in front NOW is the main one: remember what the panel name looks like (button on the hunt tab)."""
    if os.path.exists(MAIN_FILE) and not force:
        return False
    img = shot(win)
    c = _main_crop(img)
    if float(c.std()) < 3.0:
        log("main character: the companion panel text was not visible -> not learned")
        return False
    cv2.imwrite(MAIN_FILE, c)
    if force and os.path.exists(OTHER_FILE):
        os.remove(OTHER_FILE)                         # the sub's picture must be learned again
    log("main character learned (%s)" % MAIN_FILE)
    return True


def learn_other(win, log):
    """Call while the SUB character is in front (after a switch): remember its panel name picture too."""
    if os.path.exists(OTHER_FILE):
        return False
    c = _main_crop(shot(win))
    m = _score(c, MAIN_FILE)
    if float(c.std()) < 3.0 or m is None or m >= 0.6:
        return False                                  # not a different name -> do not learn
    cv2.imwrite(OTHER_FILE, c)
    log("the other (sub) character learned (%s)" % OTHER_FILE)
    return True


def is_main(img):
    """True = main in front, False = sub in front, None = cannot be told (do not switch anything)."""
    c = _main_crop(img)
    m = _score(c, MAIN_FILE)
    o = _score(c, OTHER_FILE)
    if m is None:
        return None
    if o is None:
        return True if m >= 0.6 else None
    # both pictures known: the clearly closer one wins (the live panel text changes a little, so the scores float around 0.4-0.6)
    if m >= 0.45 and m - o >= 0.10:
        return True
    if o >= 0.45 and o - m >= 0.10:
        return False
    return None


def ensure_main(win, log, hud_ok):
    """The MAIN character must be the one in front: switch back (up to 3 tries) when the sub is."""
    img = shot(win)
    if not hud_ok(img):
        return True
    if False and not os.path.exists(OTHER_FILE) and is_main(img) is True:      # (disabled) the learning switch dance sometimes ended on the wrong character; the sub is learned when it is revived anyway
        # learn what the sub looks like once: switch over, take its picture, switch back
        if switch_character(win, log):
            time.sleep(2.5)
            learn_other(win, log)
            for _ in range(2):
                if is_main(shot(win)) is True:
                    break
                if switch_character(win, log):
                    time.sleep(2.5)
        img = shot(win)
    m = is_main(img)
    try:                                                   # diagnostics: what the check sees (rate limited)
        c = _main_crop(img)
        sm, so = _score(c, MAIN_FILE), _score(c, OTHER_FILE)
        global _DIAG_AT
        if time.time() - _DIAG_AT > (300 if m is None else 900):
            _DIAG_AT = time.time()
            log("main check: %s | main-picture score %s, sub-picture score %s | files: main=%s sub=%s" % (
                {True: "MAIN in front", False: "SUB in front", None: "cannot tell"}[m],
                "-" if sm is None else "%.2f" % sm, "-" if so is None else "%.2f" % so,
                os.path.exists(MAIN_FILE), os.path.exists(OTHER_FILE)))
    except Exception:
        pass
    if m is None or m:
        return True
    switched = False
    for k in range(3):
        log("the other character is in front -> switching back to the main character (try %d)" % (k + 1))
        if not switch_character(win, log):
            time.sleep(3.0)
            continue                                       # the button was not found: nothing switched, a retry is safe
        switched = True
        time.sleep(2.5)
        m = is_main(shot(win))
        if m is True:
            log("main character is in front again")
            return True
        break                                              # switched once: never toggle again (an even number of toggles ends where it began)
    log("could not get the main character back in front%s" % (" (switched once, result unclear -> left as it is)" if switched else ""))
    return False
