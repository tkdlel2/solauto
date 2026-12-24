import os
import time
import cv2
import numpy as np
import pyautogui
from bot import find_game_window, capture_window
import register_all as ra
import enhance_once as eo
from nav_test import click_at

SINGLE_TAB = (0.080, 0.154)   # '단일' tab at the top left of the enhance screen (fraction of window)

# enhance_loop.py - works through ALL red-dot slots of the Unengraved tab, then the Engraved tab.
#   Register ready            -> register
#   Enhance ready, target 1-5 -> enhance screen -> Auto register -> Enhance -> ESC back
#   target 6+ / nothing       -> leave it alone (remembered, not tried again)
#   Enhance button greyed     -> stop and tell you that scrolls are needed (buying comes in a later step)
# Emergency stop: move the mouse to the top-left corner of the screen.

CONFIRM_ENHANCE = True    # True = wait for Enter before every real enhancement. Set False when you trust it.
MAX_ACTIONS = 40          # stop after this many registrations + enhancements per run


# Bulk enhance grid (6 x 3 slots). Auto register fills as many items as it finds; at high levels one success makes
# the rest of that batch a waste of scrolls, so only the first ITEMS_PER_TRY items stay in the grid.
ITEMS_PER_TRY = 1
TRIM_FROM_LEVEL = 1
_SLOT_X = [zx * 0.993 / 1266 for zx in (459, 528, 597, 667, 737, 806)]
_SLOT_Y = [zy * 0.9948 / 679 for zy in (352, 421, 490)]


def grid_slots():
    return [(x, y) for y in _SLOT_Y for x in _SLOT_X]


def slot_filled(img, win, frac):
    s = win.width / 1270.0
    cx, cy = eo.fx(win, frac[0]), eo.fy(win, frac[1])
    h = int(22 * s)
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    patch = g[cy - h: cy + h, cx - h: cx + h]
    return patch.size > 0 and float(patch.std()) > 12


def trim_items(win, keep):
    """Click away every item after the first `keep` in the bulk grid. Returns how many are left."""
    slots = grid_slots()
    removed = 0
    for i in range(len(slots) - 1, keep - 1, -1):
        img = capture_window(win)
        if slot_filled(img, win, slots[i]):
            eo.press_at(win, slots[i], 0.45)
            removed += 1
    img = capture_window(win)
    left = sum(1 for f in slots if slot_filled(img, win, f))
    if removed:
        print("  bulk grid: removed %d item(s), %d left" % (removed, left))
    return left


def empty_enhance_screen(img):
    """True when the enhance screen shows the message 'select an item to engrave' (nothing selected)."""
    try:
        t = cv2.imread(os.path.join(os.path.dirname(os.path.abspath(__file__)), "box_tpl", "enh_empty.png"), cv2.IMREAD_GRAYSCALE)
        if t is None:
            return False
        h, w = img.shape[:2]
        g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        if (w, h) != (1280, 720):
            g = cv2.resize(g, (1280, 720))
        band = g[440:540, 380:900]
        r = cv2.matchTemplate(band, t, cv2.TM_CCOEFF_NORMED)
        return float(r.max()) >= 0.75
    except Exception:
        return False


def same_picture_ignoring_banner(img_a, img_b):
    """Like register_all.same_picture, but the game's [Alert] banner (top of the list) is ignored,
    because it appears and disappears by itself and made the list look 'always moving'."""
    A = ra.list_area(img_a).astype(np.int16)
    B = ra.list_area(img_b).astype(np.int16)
    d = np.abs(A - B).mean(axis=2)
    H = img_a.shape[0]
    d[int(0.025 * H): int(0.10 * H)] = 0
    return d.mean() < 1.5


ra.same_picture = same_picture_ignoring_banner


def tile_signature(img, dot, win):
    """Identify a slot by its POSITION on the first page (pictures of dark icons look alike, so comparing the
    pictures wrongly 'recognized' lit slots as already-skipped ones)."""
    return (int(dot[0]), int(dot[1]))


def tile_known(sig, known):
    return any(abs(sig[0] - k[0]) <= 12 and abs(sig[1] - k[1]) <= 12 for k in known)


def tab_has_dot(img, win, index):
    """Is there a red dot next to the tab's label? (= something in this tab can be done)"""
    sc = ra.scale(win)
    H, W = img.shape[:2]
    cx = int(ra.TAB_X[index] * W)
    cy = int(0.129 * H)
    x0, x1 = cx - int(5 * sc), cx + int(40 * sc)
    y0, y1 = cy - int(12 * sc), cy + int(12 * sc)
    reg = img[y0:y1, x0:x1].astype(int)
    mask = (reg[:, :, 2] > 180) & (reg[:, :, 1] < 70) & (reg[:, :, 0] < 70)
    return int(mask.sum()) >= 15


import glob
import os

PRIORITY_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "priority")
PRIORITY_LEVEL = 6          # important slots (title pictures saved in the 'priority' folder) go up to +6
_priority_cache = None
KEYWORD_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "keywords")
_keyword_cache = None
_reverse = False            # current scan direction
_tab_dir = {}               # per tab: flips on every visit (left->right, then right->left)


def _priority_templates():
    global _priority_cache
    if _priority_cache is None:
        _priority_cache = []
        for f in sorted(glob.glob(os.path.join(PRIORITY_DIR, "*.png"))):
            t = cv2.imread(f)
            if t is not None:
                _priority_cache.append((os.path.basename(f), cv2.cvtColor(t, cv2.COLOR_BGR2GRAY)))
    return _priority_cache


def _keyword_templates():
    global _keyword_cache
    if _keyword_cache is None:
        _keyword_cache = []
        for f in sorted(glob.glob(os.path.join(KEYWORD_DIR, "*.png"))):
            t = cv2.imread(f)
            if t is not None:
                _keyword_cache.append((os.path.basename(f), cv2.cvtColor(t, cv2.COLOR_BGR2GRAY)))
    return _keyword_cache


def row_has_keyword(img, win, y):
    """Important stat line? (words are small pictures cut from the game list, folder 'keywords')
       kw_recovery / kw_reduction / kw_defense  -> important
       kw_damage                                -> important unless the line starts with the melee or magic
                                                   prefix (ex_melee / ex_magic pictures); damage REDUCTION stays important."""
    tpls = _keyword_templates()
    if not tpls:
        return None
    H, W = img.shape[:2]
    strip = cv2.cvtColor(img[int(y - 0.005 * H): int(y + 0.05 * H), int(0.04 * W): int(0.55 * W)], cv2.COLOR_BGR2GRAY)
    base = win.width / 1280.0
    found = set()
    for name, t in tpls:
        stem = os.path.splitext(name)[0]
        best = 0.0
        for f in (0.9, 0.95, 1.0, 1.05, 1.1):
            sc = base * f
            tt = cv2.resize(t, None, fx=sc, fy=sc)
            if tt.shape[0] >= strip.shape[0] or tt.shape[1] >= strip.shape[1]:
                continue
            best = max(best, float(cv2.matchTemplate(strip, tt, cv2.TM_CCOEFF_NORMED).max()))
        if best > (0.95 if stem == 'ex_pvp' else 0.85):          # 'PVE' looks like 'PVP' (0.857): PVP needs a near-perfect match
            found.add(stem)
    if "ex_pvp" in found:
        return "ex_pvp"                          # PVP: never enhanced or registered (caller checks for this)
    strong = [n for n in ("kw_reduction", "kw_defense", "kw_recovery") if n in found]
    if strong:
        return strong[0]
    if "kw_damage" in found and any(n in found for n in ("ex_melee", "ex_magic")):
        return "ex_dmg"                          # plain melee / magic DAMAGE slot: never registered, never enhanced
    if "kw_damage" in found and not any(n.startswith("ex_") for n in found):
        return "kw_damage"
    return None


def row_is_priority(img, win, y):
    """Is the slot title on this row one of the saved 'important' titles? (picture match, several sizes)"""
    kw = row_has_keyword(img, win, y)
    if kw:
        return kw
    return None      # title pictures are switched off: "...수집 II" also matched "...수집 III" / "...수집 I"
    tpls = _priority_templates()
    if not tpls:
        return None
    H, W = img.shape[:2]
    strip = cv2.cvtColor(img[max(0, int(y - 0.06 * H)): int(y + 0.06 * H), int(0.04 * W): int(0.50 * W)], cv2.COLOR_BGR2GRAY)
    base = win.width / 1280.0
    for name, t in tpls:
        for f in (0.9, 0.95, 1.0, 1.05, 1.1):
            sc = base * f
            tt = cv2.resize(t, None, fx=sc, fy=sc)
            if tt.shape[0] >= strip.shape[0] or tt.shape[1] >= strip.shape[1]:
                continue
            if cv2.matchTemplate(strip, tt, cv2.TM_CCOEFF_NORMED).max() > 0.80:
                return name
    return None


def process_dot_p(win, dot, tab_index, name):
    """process_dot, but important slots may go up to +PRIORITY_LEVEL."""
    img = capture_window(win)
    s = ra.scale(win)
    pri = row_is_priority(img, win, dot[1] + 18 * s)
    if pri == "ex_pvp":
        print("  PVP slot -> not registered, not enhanced (its items get dismantled)")
        return "skipped"
    if pri == "ex_dmg":
        print("  melee / magic damage slot -> not registered, not enhanced (its items get dismantled)")
        return "skipped"
    old = eo.MAX_LEVEL
    if pri:
        eo.MAX_LEVEL = max(old, PRIORITY_LEVEL)
        print("  important slot (%s) -> may go up to +%d" % (pri, eo.MAX_LEVEL))
    try:
        return process_dot(win, dot, tab_index, name)
    finally:
        eo.MAX_LEVEL = old


def safe_open_tab(win, index):
    """Never click the tab row unless the collection list is really on screen. On the enhance screen that same row
    holds the single / bulk / RESTORE tabs, and restore must never be touched."""
    for _ in range(3):
        if eo.collection_is_open(win):
            return ra.open_tab(win, index)
        pyautogui.press("esc")          # leave the enhance screen (ESC only steps back)
        time.sleep(1.2)
    print("  the collection screen is not showing -> not clicking any tab")
    return False


def reset_to_top(win, tab_index):
    """Only hop between the Unengraved and Engraved tabs (no 'All' tab, no scrolling): the first page is what we use."""
    if not safe_open_tab(win, tab_index):
        return False
    time.sleep(0.4)
    ra.scroll_list(win, 60)                 # one big wheel turn up: the list always starts at the top
    before = capture_window(win)
    ra.scroll_list(win, 10)
    if not ra.same_picture(before, capture_window(win)):
        ra.go_to_top(win)                   # still moving -> keep going up
    return True


def back_to_collection(win, tab_index):
    time.sleep(1.0)
    if not eo.collection_is_open(win):
        if not eo.open_collection(win):
            return False
    return safe_open_tab(win, tab_index)


SCROLLS_FRESH = False   # set by the round runner right after buying scrolls: an empty enhance screen then means "no matching item", not "no scrolls"


def process_dot(win, dot, tab_index, name):
    """Returns 'registered', 'enhanced', 'skipped', 'need_scrolls' or 'fail'."""
    s = ra.scale(win)
    start = capture_window(win)
    click_at(win, dot[0] + int(-17 * s), dot[1] + int(18 * s))
    time.sleep(0.9)
    img = capture_window(win)
    if ra.dialog_open(start, img):
        print("A pop-up is open. Stopping.")
        return "fail"

    if ra.register_button_ready(img, win):
        click_at(win, ra.px_x(win, ra.REG_X), ra.px_y(win, ra.REG_Y))
        ra.handle_register_confirm(win)          # the daily "register?" pop-up: tick "do not ask again" + Confirm
        time.sleep(1.2)
        print("  registered one item")
        return "registered"

    if not eo.collection_enhance_ready(img, win):
        return "skipped"

    eo.press_at(win, eo.COL_ENH_BTN, 0.5)
    img = eo.wait_for(lambda im: eo.enhance_screen_open(im, win), 6)
    if img is None:
        # the game remembers the last enhance tab; if it opened on '대량' (bulk) click the '단일' (single) tab once
        print("  enhance screen not recognized -> clicking the single-enhance tab and checking again")
        eo.press_at(win, SINGLE_TAB, 1.2)
        img = eo.wait_for(lambda im: eo.enhance_screen_open(im, win), 4)
    if img is None:
        raw = capture_window(win)
        if empty_enhance_screen(raw):
            # the enhance screen opened with no target item ("select an item to engrave"): the engraving scroll for it is gone
            pyautogui.press("esc")
            back_to_collection(win, tab_index)
            if SCROLLS_FRESH:
                print("  enhance screen is empty although scrolls were just bought -> no matching item in the bag, skipping this slot")
                return "skipped"
            print("  enhance screen is empty (no scroll for this item) -> need scrolls")
            return "need_scrolls"
        cv2.imwrite("debug_enhance_screen.png", raw)
        print("  the enhance screen was not recognized (saved debug_enhance_screen.png)")
        pyautogui.press("esc")
        return "fail"
    number, _ = eo.selected_number(img, win)
    if number is None or number > eo.MAX_LEVEL:
        print("  target is", number, "- above", eo.MAX_LEVEL, "- leaving it")
        pyautogui.press("esc")
        back_to_collection(win, tab_index)
        return "skipped"
    if not eo.enhance_button_ready(img, win):
        print("  Enhance button is greyed out -> scrolls (or gold) are missing")
        pyautogui.press("esc")
        back_to_collection(win, tab_index)
        return "need_scrolls"

    eo.press_at(win, eo.AUTO_BTN, 1.0)
    img = capture_window(win)
    number2, _ = eo.selected_number(img, win)
    if number2 is None or number2 > eo.MAX_LEVEL or not eo.enhance_button_ready(img, win):
        print("  unexpected state after Auto register (target %s). Going back." % number2)
        pyautogui.press("esc")
        back_to_collection(win, tab_index)
        return "skipped"

    if number2 >= TRIM_FROM_LEVEL and ITEMS_PER_TRY > 0:
        trim_items(win, ITEMS_PER_TRY)
        img = capture_window(win)
        if not eo.enhance_button_ready(img, win):
            print("  Enhance button not ready after trimming -> leaving it")
            pyautogui.press("esc")
            back_to_collection(win, tab_index)
            return "skipped"

    if CONFIRM_ENHANCE:
        input("  >> ENHANCE to +%d now? (Enter = go, Ctrl+C = cancel) " % number2)
    eo.press_at(win, eo.ENH_BTN, 2.5)
    for _ in range(4):                      # one ESC is not always enough (result screen, then enhance screen)
        pyautogui.press("esc")
        time.sleep(1.2)
        if eo.collection_is_open(win):
            break
    print("  enhanced (target +%d)" % number2)
    if not back_to_collection(win, tab_index):
        return "fail"
    return "enhanced"


ROWS_Y = [0.262, 0.394, 0.525, 0.656, 0.787]     # slot rows on the first page (fractions of the window)
TILE_X0, TILE_DX, TILE_N = 0.684, 0.049, 7       # tiles are right-aligned in each row


def visible_tiles(img, win):
    """Centres (x, y) of the item tiles that are not registered yet (no gold tick) on the first list page."""
    H, W = img.shape[:2]
    s = ra.scale(win)
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    a = img.astype(int)
    out = []
    for ry in ROWS_Y:
        for k in range(TILE_N):
            cx, cy = int((TILE_X0 - k * TILE_DX) * W), int(ry * H)
            h = int(22 * s)
            patch = g[cy - h: cy + h, cx - h: cx + h]
            if patch.size == 0 or patch.std() < 8:
                continue                                   # no tile here
            # the gold tick sits in a small round spot at the tile's top-left corner. Only look inside that spot:
            # golden item pictures (scale gloves ...) used to be mistaken for a tick when a wider area was checked.
            ty0, ty1 = max(0, cy - int(24 * s)), cy - int(2 * s)
            tx0, tx1 = max(0, cx - int(25 * s)), cx - int(5 * s)
            q = a[ty0:ty1, tx0:tx1]
            yy, xx = np.ogrid[:q.shape[0], :q.shape[1]]
            disc = ((xx - (cx - int(15 * s) - tx0)) ** 2 + (yy - (cy - int(13 * s) - ty0)) ** 2) <= (9 * s) ** 2
            gold_px = int(((q[:, :, 2] > 140) & (q[:, :, 2] - q[:, :, 0] > 45) & disc).sum())
            if disc.sum() > 0 and gold_px >= 0.10 * disc.sum():
                continue                                   # already registered (gold tick)
            out.append((cx, cy))
    return out


def sweep_visible(win, tab_index, name, tried, budget):
    """Click each unregistered tile of the first page once. Returns (final_result_or_None, budget, did_something)."""
    s = ra.scale(win)
    did = 0
    for _ in range(30):
        if budget <= 0:
            return "limit", budget, did
        if not eo.collection_is_open(win):
            for _k in range(3):
                pyautogui.press("esc"); time.sleep(1.2)
                if eo.collection_is_open(win):
                    break
            else:
                print("  collection screen lost during the sweep -> stopping the sweep")
                return "fail", budget, did
        img = capture_window(win)
        todo = []
        for (cx, cy) in visible_tiles(img, win):
            sig = tile_signature(img, (cx + int(17 * s), cy - int(18 * s)), win)
            if not tile_known(sig, tried):
                todo.append(((cx, cy), sig))
        if not todo:
            return None, budget, did
        if _reverse:
            todo = todo[::-1]                       # right-to-left / bottom-to-top this time
        (cx, cy), sig = todo[0]
        result = process_dot_p(win, (cx + int(17 * s), cy - int(18 * s)), tab_index, name)
        print(name, ": tile at (%d,%d)" % (cx, cy), result)
        if result in ("fail", "need_scrolls"):
            return result, budget, did
        if result == "skipped":
            tried.append(sig)
        else:
            budget -= 1
            did += 1
        if result == "enhanced":
            reset_to_top(win, tab_index)
    return None, budget, did


def work_tab(win, tab_index, name, budget):
    if not safe_open_tab(win, tab_index):
        print(name, ": could not open the tab.")
        return "fail", budget
    time.sleep(0.5)
    global _reverse
    _tab_dir[tab_index] = not _tab_dir.get(tab_index, True)
    _reverse = _tab_dir[tab_index]
    print(name, ": scan direction", "reverse (right to left, bottom to top)" if _reverse else "normal (left to right)")
    if not reset_to_top(win, tab_index):
        return "fail", budget
    try:
        cv2.imwrite("last_%s.png" % ("unengraved" if tab_index == 1 else "engraved"), capture_window(win))
    except Exception:
        pass
    area_h = ra.list_area(capture_window(win)).shape[0]
    skipped = []
    while True:
        if budget <= 0:
            print("Reached MAX_ACTIONS. Stopping.")
            return "limit", budget
        if not eo.collection_is_open(win):
            for _k in range(3):
                pyautogui.press("esc"); time.sleep(1.2)
                if eo.collection_is_open(win):
                    break
            else:
                print("  collection screen lost -> stopping this tab")
                return "fail", budget
        img = capture_window(win)
        dots = []
        for d in ra.find_list_dots(img, win):
            if not tile_known(tile_signature(img, d, win), skipped):
                dots.append(d)
        if dots:
            if _reverse:
                dots = dots[::-1]
            sig = tile_signature(img, dots[0], win)
            print(name, ": lit slot at", dots[0])
            result = process_dot_p(win, dots[0], tab_index, name)
            print(name, ":", result)
            if result in ("fail", "need_scrolls"):
                return result, budget
            if result == "skipped":
                skipped.append(sig)
            else:
                budget -= 1
            if result == "enhanced":
                reset_to_top(win, tab_index)   # the list position is unknown after the enhance screen
            continue

        # no dotted slot left. The dot is not always lit (items that arrived earlier), so click every
        # not-yet-registered tile on the visible page once: the enhance button is only active when we own the item.
        res = sweep_visible(win, tab_index, name, skipped, budget)
        if res[0] is not None:
            return res[0], res[1]
        budget = res[1]
        if res[2] == 0:
            print(name, ": visible page finished -> done.")
            return "done", budget
        continue


def main():
    win = find_game_window()
    if win is None:
        print("Game window not found.")
        return
    eo.win_global = win
    try:
        win.activate()
    except Exception:
        pass
    time.sleep(0.5)
    if not ra.window_shape_ok(win):
        print("Unexpected window shape. Stop.")
        return
    if not eo.open_collection(win):
        print("Could not open the Collection screen.")
        return
    budget = MAX_ACTIONS
    for index, name in ((1, "Unengraved tab"), (2, "Engraved tab")):
        result, budget = work_tab(win, index, name, budget)
        print("==", name, "->", result)
        if result in ("fail", "need_scrolls", "limit"):
            break
    print("FINISHED. Actions used:", MAX_ACTIONS - budget)
    if result == "need_scrolls":
        print("Scrolls are missing: buy them in the shop (N), then run again.")


if __name__ == "__main__":
    main()
