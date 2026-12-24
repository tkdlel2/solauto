"""round_runner.py - ONE round: register/enhance in the collection, then auto-dismantle the bag.
The launcher reloads this file before every round, so edits take effect without restarting."""
import time

import cv2
import numpy as np
import pyautogui

from bot import capture_window
import helpdesk as H
import register_all as RA
import nav_test as NT
import enhance_once as EO
import enhance_loop as EL
import dismantle_once as D
import importlib


# ------------------------------------------------------------------ helpers

def _bag_found(img):
    return D.find(img, "AUTO", D.BOTTOM) is not None or D.find(img, "MULTI", D.BOTTOM) is not None


def ensure_bag(win):
    """Open the bag. A plain quick key press is ignored by the game, so hold the key; if that fails click the
    bag icon at the top right (90.6% across, 9% down). Returns the screenshot with the bag, or None."""
    img = capture_window(win)
    if _bag_found(img):
        return img
    for method in ("key", "icon", "key"):
        before = capture_window(win)
        D.focus_game(win)
        if method == "key":
            pyautogui.keyDown("i"); time.sleep(0.15); pyautogui.keyUp("i")
        else:
            D.real_click(win, win.left + int(0.906 * win.width), win.top + int(0.090 * win.height))
        for _ in range(3):
            time.sleep(0.8)
            img = capture_window(win)
            if _bag_found(img):
                return img
        changed = float(np.abs(img.astype(int) - before.astype(int)).mean())
        H.log("ensure_bag: %s did not show the bag (screen change %.1f)" % (method, changed))
        if changed > 15:
            # something opened but it is not the bag we know: stop here instead of toggling it away
            cv2.imwrite("dis_0_bag.png", img)
            return None
    cv2.imwrite("dis_0_bag.png", img)
    return None


# ---- stray left-side panel (for example "Nine blessing"): closed by its X button at the top left ----
_LEFT_X_B64 = "iVBORw0KGgoAAAANSUhEUgAAABsAAAAbCAIAAAACtmMCAAAFBElEQVRIDW3B32+VdwHH8ffn+7TnFHrOefpwWi0MNnSbkvgHzG0m7m4mRpRBZDf+WDILGQhMJoN5sZhoiInzQrMYE+PNkjovDL+F1iEUtgnYUha9wAgVAo7I8EIpHk7P83w/nnPaTjZ9vZQNZdHMEx2mQywwYNok3mfAbYABG7AhCUHZ0DJjjOkQH2YDBiSxyAYM2KbLbZCEoIHBTJLbQHRI3MvGNh2SaDNgwIBtuiTmaWAwA4K04r4Va7/w+ddeG709O2s6xALbzJNos+nq769s3rTp9V/98saNG7aLGG00MJgZBNu3b1uzZs2lixdf+fFPHA2mQ2AEpksSboMg7Xlxd63af/bcH369b59tupQOZoCgVquOjIw8uGrVpZmZn/38F7dnb9MhMB9kqFWrO7Ztr1UrZ86eO3DoYLPZZIE0MJgBEjYhhF0vPP/QQw/OzFz74Y9eaTabIDAfVCqVdu54ftmyZScmJg4ePiTuJaX1TEIimrZqpbL1uU1rPvmp6QvvvPrTV1utFveQKJf7tm/9Zv/SpecmJ4+Njzebd7mXpLSeSbSZBX3l8s4dOx5++BNHx44e+c3R2dlZA0aiVqtu27qtVOo9c+bskWNHY1EYBAbRJgWU1geQhG0Wqa9cfmnXtz/+sdUXL/31e3u/H4sIJIn2vLi7Wq2Njx/73cSpWBR0mQ6BJITS+gD/w1Dp73/mq1955JHHjp88PjU5Va1UNm5Y/+9mPv7bsVOnTzfn5gCB6RBSAGNQWh8AJBljbIwxiCQkP9i7N62lV69cGhwcMsnJUxP7D+ynyywQqIMYQSitZ+A2hI2QxDzDZx57/JmvfX1u7u7s7J2p6fNvv/37K1evAAaxSAoiGkybastSSbRJAmMsMGB4/NOPPvvsN27deu/s2TNFjNMXLszMzNBlOgQhhGhjgwCl9QEkDAIj0WWbJAnfffnlvvKSw0cOf+Sjw5VK5W6zMTo6WkRj0yUJsM08SWk9Q2AQ2HRJ1Gq1HVu2NBp3z1+Y/vOly3Nzc0989olaWrt58+9jY2ONRiMaTAiK7hCiTSgbygyYecZAuVTes2v3v/75j5NvvjU5dd4xAiGEjV/euHLlyqtXr+4/uD9v5YDtaAtCCEmShBCUDmZigQG7XC6/8K2dlUr18OGDU9Pn79xpgOnqW7Jk/bqnhoaGrl27dvDQIcfCWApJkgDGbUrrGQKDwK5Wa5tHRsql3qnz0+NvjMci5kUBmAW9vb3r1z21Yvnyd2+8e/TYsWazaSxotXKknp5EaT1DYJCl8J3de5qNO+/88U9vnDhBLFpFxAbMf5VKpac3bHjg/lV/u3Fz9PXRvMiDgnEsYk9PorSeITDVamX7luf6llYmTk2cnJiYa7US0cqjscB0CNEmBtLaurVr71t5//Xr1/cd2NdoNGy3Wnmp1KO0niEwm0dGhoeXnzp9+viJ44BAopUXdAkMksqlEmBb4ktfXDc8PHz58l/GxsYRtvO8UFrPEJjly4dXP7B6cmpyrtXChECMjjEahIwBSeVSydgx5kVRLvV97sknT7/15q33biVJUAdK6xkCmy7TZUIgdphFhqQtBEkxFnle2CDeJ1BbWs8QGDBdBkwIFEW0WWRDqbcXDOR5EW0M4kOU1jMENosMmBDIi4gNmAWl3p6iKEIIeV6Y/09pPUPGtJkOgSRwnkcwXQZJPUlo5UVPEmJ0BwsEZsF/AHAbgyN79SgyAAAAAElFTkSuQmCC"


def _left_x_template():
    import base64
    data = np.frombuffer(base64.b64decode(_LEFT_X_B64), dtype=np.uint8)
    return cv2.cvtColor(cv2.imdecode(data, cv2.IMREAD_COLOR), cv2.COLOR_BGR2GRAY)


def close_left_panel(win):
    """If a full-height panel (Nine blessing, buffs ...) is open on the left, click its X (top left). Returns True
    when nothing is open at the end. Only clicks when the X is recognised with a high score."""
    tpl = _left_x_template()
    base = win.width / 1280.0
    for _ in range(3):
        img = capture_window(win)
        h, w = img.shape[:2]
        x0, y0 = 0, int(h * 0.03)
        region = cv2.cvtColor(img[y0: int(h * 0.20), 0: int(w * 0.14)], cv2.COLOR_BGR2GRAY)
        best = (0.0, 0, 0)
        for k in (0.8, 0.9, 1.0, 1.1, 1.25):
            s = base * k
            t = cv2.resize(tpl, None, fx=s, fy=s, interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)
            if t.shape[0] >= region.shape[0] or t.shape[1] >= region.shape[1]:
                continue
            res = cv2.matchTemplate(region, t, cv2.TM_CCOEFF_NORMED)
            _, score, _, loc = cv2.minMaxLoc(res)
            if score > best[0]:
                best = (float(score), x0 + loc[0] + t.shape[1] // 2, y0 + loc[1] + t.shape[0] // 2)
        if best[0] < 0.80:
            return True
        H.log("a left panel is open -> closing it (X score %.2f)" % best[0])
        D.real_click(win, win.left + best[1], win.top + best[2])
        time.sleep(1.0)
    img = capture_window(win)
    return False


def close_collection(win):
    """ESC only steps back inside the collection (it does NOT close it from the list), so click the X button
    at the top right (found on the real screen: 95.7% across, 9% down)."""
    for _ in range(4):
        if not NT.collection_is_open(win):
            return True
        D.real_click(win, win.left + int(0.957 * win.width), win.top + int(0.090 * win.height))
        time.sleep(1.3)
    return not NT.collection_is_open(win)


_LAST_ROW = [None]


def read_settings(img, use_last_row=False):
    """Reads the checkboxes of the Auto-register settings window. None = window not found.
    use_last_row: right after a click on a box the text row may look different (dimmed) -> use the position found before."""
    row = D.find(img, "ROW", D.DIALOG, 0.70)
    if row is not None:
        _LAST_ROW[0] = row
    elif use_last_row and _LAST_ROW[0] is not None:
        row = _LAST_ROW[0]
    if row is None:
        return None
    s = row["scale"]
    a = img.astype(int)
    out = {}
    for name, (dx, dy, want) in D.BOXES.items():
        cx = int(row["x"] + dx * s)
        cy = int(row["cy"] + dy * s)
        h = max(4, int(7 * s))
        r = a[cy - h: cy + h, cx - h: cx + h]
        gold = int(((r[:, :, 2] > 140) & (r[:, :, 2] - r[:, :, 0] > 45)).sum())   # gold tick; 0 when unchecked
        out[name] = {"checked": gold >= 4, "want": want, "x": cx, "y": cy}
    return out


def wrong_boxes(settings):
    return [n for n, v in settings.items() if v["checked"] != v["want"]]


def leave_multi_mode(win):
    img = capture_window(win)
    if D.find(img, "AUTO", D.BOTTOM) is None:
        return
    dis = D.find(img, "DIS", D.BOTTOM)
    if dis is None:
        return
    x = dis["cx"] + D.X_OFFSET_FROM_DIS * dis["scale"]
    px, py = D.pos(win, x, dis["cy"])
    D.real_click(win, px, py)
    time.sleep(1.0)


def close_bag_if_open(win):
    img = capture_window(win)
    if D.find(img, "MULTI", D.BOTTOM) is not None:
        D.focus_game(win)
        pyautogui.press("i")
        time.sleep(1.0)


# ------------------------------------------------------------------ phases

def _collection_phase_inner(win, cfg):
    EO.win_global = win
    EL.CONFIRM_ENHANCE = bool(cfg.get("confirm_enhance", False))
    EO.MAX_LEVEL = int(cfg.get("max_enhance_level", 5))
    EL.PRIORITY_LEVEL = int(cfg.get("priority_enhance_level", 6))
    EL.ITEMS_PER_TRY = int(cfg.get("bulk_items", 1))
    H.status("collection: opening")
    if not EO.open_collection(win):
        H.log("could not open the collection screen")
        return "fail"
    budget = int(cfg.get("max_actions_per_round", 40))
    outcome = "done"
    tabs = ((4, "Favorites tab"),) if cfg.get("favorites_only", True) else ((1, "Unengraved tab"), (2, "Engraved tab"))
    for idx, name in tabs:
        H.status("collection: " + name)
        result, budget = EL.work_tab(win, idx, name, budget)
        H.log("%s -> %s" % (name, result))
        if result in ("fail", "need_scrolls", "limit"):
            outcome = result
            break
    close_collection(win)
    return outcome


class _Tee:
    def __init__(self, real):
        self.real = real
    def write(self, t):
        self.real.write(t)
        t = t.strip()
        if t:
            try:
                with open("bot_log.txt", "a", encoding="utf-8") as f:
                    f.write("    | " + t + "\n")
            except Exception:
                pass
    def flush(self):
        self.real.flush()


def collection_phase(win, cfg):
    import sys
    import os
    real = sys.stdout
    if real is None:                       # windowed .exe has no console: write to nowhere (log file still works)
        real = open(os.devnull, "w")
    sys.stdout = _Tee(real)
    try:
        return _collection_phase_inner(win, cfg)
    finally:
        sys.stdout = real


def dismantle_phase(win, cfg, include_collectable=False):
    """Fully automatic multi-dismantle of Normal+Advanced items (never touches collection-registrable items)."""
    H.status("dismantle: opening the bag")
    img = ensure_bag(win)
    if img is None:
        H.log("dismantle: the bag could not be opened")
        return "fail"

    if D.find(img, "AUTO", D.BOTTOM) is None:
        multi = D.find(img, "MULTI", D.BOTTOM)
        if multi is None:
            return "fail"
        D.real_click(win, *D.pos(win, multi["cx"], multi["cy"]))
        time.sleep(1.2)
        img = capture_window(win)
    auto = D.find(img, "AUTO", D.BOTTOM)
    if auto is None:
        H.log("dismantle: multi mode did not open")
        cv2.imwrite(H.p("debug_multi.png"), img)
        return "fail"

    D.real_click(win, *D.pos(win, auto["cx"], auto["cy"]))
    time.sleep(1.2)
    img = capture_window(win)
    settings = read_settings(img)
    if settings is None:
        H.log("dismantle: settings window not found")
        cv2.imwrite(H.p("debug_settings.png"), img)
        leave_multi_mode(win)
        return "fail"

    # sanity: if neither Normal nor Advanced looks checked the reading itself is unreliable -> touch nothing
    if not settings["Normal"]["checked"] and not settings["Advanced"]["checked"]:
        H.log("dismantle: cannot read the checkboxes reliably -> NOT dismantling")
        cv2.imwrite(H.p("debug_settings.png"), img)
        leave_multi_mode(win)
        return "fail"
    # only the 'collection-registrable' box is fixed automatically; grade boxes are never clicked by the program.
    # include_collectable=True (collection pass finished): the items left over only fit slots needing +6 or more
    # (or slots below the first page), so they are dismantled too -> the box must be CHECKED.
    want_box = True      # the user wants collection-registrable items dismantled too (otherwise the bag fills up)
    settings["Collection-registrable"]["want"] = want_box
    for _ in range(2):
        if settings["Collection-registrable"]["checked"] == want_box:
            break
        H.log("dismantle: %s 'collection-registrable items'" % ("checking" if want_box else "unchecking"))
        v = settings["Collection-registrable"]
        D.real_click(win, win.left + v["x"], win.top + v["y"])
        settings = None
        for _read in range(4):                                   # the window needs a moment after the click
            time.sleep(1.0)
            img = capture_window(win)
            settings = read_settings(img, use_last_row=True)
            if settings is not None:
                break
        if settings is None:
            H.log("dismantle: settings window not readable after the click -> leaving the dismantle mode WITHOUT dismantling")
            cv2.imwrite(H.p("debug_settings.png"), img)
            leave_multi_mode(win)
            close_bag_if_open(win)
            return "fail"
        settings["Collection-registrable"]["want"] = want_box
    if wrong_boxes(settings):
        bad = wrong_boxes(settings)
        H.log("dismantle: settings are wrong (%s) -> NOT dismantling" % ", ".join(bad))
        cv2.imwrite(H.p("debug_settings.png"), img)
        H.ask("dismantle_grades_wrong",
              "Auto-register settings are wrong (%s). Only Normal+Advanced may be checked. Please fix them in the game." % ", ".join(bad),
              {"A": "skip dismantling this round", "B": "stop the program"}, "A", img=img,
              timeout=int(cfg.get("question_timeout_sec", 120)))
        leave_multi_mode(win)
        return "fail"

    dis = D.find(img, "DIS", D.BOTTOM)
    if dis is None:
        H.log("dismantle: Dismantle button not found")
        leave_multi_mode(win)
        close_bag_if_open(win)
        return "fail"
    before = img
    H.status("dismantle: pressing Dismantle")
    D.real_click(win, *D.pos(win, dis["cx"], dis["cy"]))
    time.sleep(1.2)
    after = capture_window(win)
    if D.dimmed(before, after):
        D.focus_game(win)
        pyautogui.press("space")
        time.sleep(2.2)
        D.real_click(win, win.left + win.width // 2, win.top + win.height // 2)   # closes the reward screen
        time.sleep(1.2)
        result = "dismantled"
        H.log("dismantle: done")
    else:
        result = "nothing"
        H.log("dismantle: nothing to dismantle")
    leave_multi_mode(win)
    close_bag_if_open(win)
    return result


POOR = False   # set when scrolls could not be bought (not enough Nine)


def leave_shop(win):
    """Closes the purchase window / the shop with Esc, ONE press at a time, and stops as soon as the field screen
    shows (one more Esc on the field opens the 'quit game' dialog)."""
    import collect_plan as CP
    for _ in range(3):
        try:
            if CP.on_field(CP.shot(win)):
                return True
        except Exception:
            pass
        pyautogui.press("esc")
        time.sleep(1.0)
    try:
        return CP.on_field(CP.shot(win))
    except Exception:
        return False


def buy_scrolls(win, cfg):
    """Shop (N) -> 나인 tab -> 장비 강화 주문서 (각인) -> +10 clicks -> Space. Positions are fractions of the window,
    measured on the real shop screens (1280x720)."""
    import pyautogui
    n10 = max(1, min(2, int(cfg.get("buy_amount", 10)) // 10))
    W, Hh = win.width, win.height
    def at(fx, fy):
        return win.left + int(fx * W), win.top + int(fy * Hh)
    try:
        D.focus_game(win)
        pyautogui.press("n")
        time.sleep(1.5)
        D.real_click(win, *at(0.418, 0.156)); time.sleep(1.2)   # 나인 tab
        D.real_click(win, *at(0.270, 0.408)); time.sleep(1.2)   # scroll tile
        for _ in range(n10):
            D.real_click(win, *at(0.3125, 0.675)); time.sleep(0.5)  # +10
        img = capture_window(win)
        try:
            cv2.imwrite("buy_before.png", img)
        except Exception:
            pass
        H.log("buy_scrolls: purchase window open, buying %d" % (n10 * 10))
        D.focus_game(win)
        pyautogui.press("space")
        time.sleep(1.5)
        img2 = capture_window(win)
        try:
            cv2.imwrite("buy_after.png", img2)
        except Exception:
            pass
        try:
            diff = float(np.abs(img.astype(np.int16) - img2.astype(np.int16)).mean())
        except Exception:
            diff = 99.0
        if diff < 4.0:
            # the screen did not change: the purchase window is still open -> press the buy button itself
            H.log("buy_scrolls: Space did not buy (screen unchanged, diff %.1f) -> clicking the buy button" % diff)
            D.real_click(win, *at(0.497, 0.855)); time.sleep(1.5)
            img3 = capture_window(win)
            try:
                cv2.imwrite("buy_after2.png", img3)
                diff = float(np.abs(img.astype(np.int16) - img3.astype(np.int16)).mean())
            except Exception:
                pass
            H.log("buy_scrolls: after the button click the screen changed by %.1f" % diff)
            if diff < 4.0:
                global POOR
                POOR = True
                H.log("buy_scrolls: purchase did not happen (not enough Nine?) -> poor mode")
                leave_shop(win)
                return "A"
        else:
            H.log("buy_scrolls: purchase confirmed (screen changed by %.1f)" % diff)
        D.real_click(win, *at(0.5, 0.5)); time.sleep(0.8)       # close any reward popup
        leave_shop(win)
        H.log("buy_scrolls: done")
        return "A"
    except Exception as e:
        H.log("buy_scrolls failed: %r" % (e,))
        return H.ask("buy_scrolls_failed", "Buying scrolls failed: %r. What now?" % (e,),
                     {"A": "keep going", "B": "stop the program"}, "A",
                     img=capture_window(win), timeout=int(cfg.get("question_timeout_sec", 120)))


# ------------------------------------------------------------------ one round

def run_round(win, cfg):
    global POOR
    POOR = False
    H.log("=== round start ===")
    close_left_panel(win)
    try:
        import importlib
        import open_boxes as OB
        importlib.reload(OB)
        if cfg.get("open_boxes", True) and not cfg.get("reopen_after"):     # reopen_after: dismantle FIRST, open afterwards
            n = OB.run(win)
            H.log("unidentified equipment opened: %d" % n)
            if getattr(OB, "LEFT_OVER", False) and cfg.get("dismantle", True):
                # bag too full to open them: free slots first (dismantle everything NOT registrable), then open again
                H.log("bag too full to open the unidentified items -> dismantling first to free slots")
                close_left_panel(win)
                r0 = dismantle_phase(win, cfg, include_collectable=True)
                H.log("pre-dismantle result: %s" % r0)
                close_left_panel(win)
                n = OB.run(win)
                H.log("unidentified equipment opened (after freeing slots): %d" % n)
    except Exception as e:
        H.log("opening unidentified equipment failed: %s" % e)
    EL.SCROLLS_FRESH = False
    outcome = "skipped"
    if cfg.get("enhance", True):
        outcome = "fail"
        for attempt in range(3):
            outcome = collection_phase(win, cfg)
            if outcome != "fail":
                break
            H.log("collection phase failed (attempt %d of 3) -> trying again" % (attempt + 1))
            close_collection(win)
            close_left_panel(win)
            time.sleep(1.0)
        if outcome == "need_scrolls":
            if buy_scrolls(win, cfg) == "B":
                return "stop"
            EL.SCROLLS_FRESH = True
            if POOR:
                # not enough Nine for scrolls: dismantle what is in the bag, then tell the caller to go and earn Nine
                close_collection(win)
                close_left_panel(win)
                if cfg.get("dismantle", True):
                    H.log("dismantle result: %s" % dismantle_phase(win, cfg, include_collectable=False))
                H.log("=== round end (poor) ===")
                return "poor"
            # try the collection again right away with the new scrolls (one time)
            close_collection(win)
            close_left_panel(win)
            time.sleep(1.0)
            outcome = collection_phase(win, cfg)
            H.log("collection phase after buying scrolls: %s" % outcome)
            if outcome == "need_scrolls":
                H.log("still no scrolls after buying (maybe another scroll type is needed)")
    if cfg.get("dismantle", True):
        # dismantling is essential (bag fills up). If the collection part failed, collection-registrable items stay safe.
        failed = (outcome == "fail" and cfg.get("enhance", True))
        if failed:
            H.log("collection failed -> dismantling anyway, but WITHOUT collection-registrable items")
            close_collection(win)
        close_left_panel(win)
        res = dismantle_phase(win, cfg, include_collectable=(not failed) and bool(cfg.get("dismantle_leftovers", True)))
        H.log("dismantle result: %s" % res)
        # unidentified items that could not be opened because the bag was full: open them now that slots are free,
        # then register what they gave and dismantle the rest (one extra pass)
        try:
            import open_boxes as OB2
            if (getattr(OB2, "LEFT_OVER", False) or cfg.get("reopen_after")) and cfg.get("open_boxes", True):
                n2 = OB2.run(win)
                H.log("unidentified equipment opened after dismantling: %d" % n2)
                if n2 > 0:
                    if cfg.get("enhance", True):
                        collection_phase(win, cfg)
                        close_collection(win)
                    close_left_panel(win)
                    res = dismantle_phase(win, cfg, include_collectable=bool(cfg.get("dismantle_leftovers", True)))
                    H.log("second dismantle result: %s" % res)
        except Exception as e:
            H.log("second box pass failed: %s" % e)
    H.log("=== round end (collection: %s) ===" % outcome)
    H.status("round finished, waiting for the next round")
    return "ok"
