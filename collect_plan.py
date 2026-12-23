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
from fav_cleanup import tile_level

import os as _os
MAX_PLUS = int(_os.environ.get('SOL_MAX_PLUS', '6'))          # slots that need +7 or more are not hunted for (normal slots +5, important slots +6 at most)


# collect_plan.py - builds the hunting plan from the COLLECTION screen:
#   tab "incomplete" + the filter the player chose in the game -> every item slot of every listed collection ->
#   the FIRST hunting ground of its "monster kill" source list (only grounds 1..MAX_MAP, no tower / sky island)
#   -> the number of that ground (read through the world map: the selected row of the region list is compared with
#   the stored row pictures of ground_nav.learn).
#   Result: hunt_plan.json = {"grounds": {"39": 4, ...}, "built": "time"}  (ground -> number of item slots found there)

PLAN_FILE = "hunt_plan.json"
MAX_MAP = 39
TABS = [("즐겨찾기", (653, 110))]   # only the favorites (starred rows): the user stars what the program should collect
TABKEY = {"비각인": "unengraved", "각인": "engraved", "즐겨찾기": "fav"}
TAB_INCOMPLETE = (178, 664)            # "incomplete" tab at the bottom left of the collection screen
LIST_X = (95, 330)                     # name text of a row
LIST_Y0, LIST_Y1 = 150, 600            # visible part of the list (1267x722 picture)
ROW_PITCH = 95
ARROW_X = 945                          # move arrow of the first row in the source pop-up
WHEEL = 120


def log(t):
    print(t)


def row_centers(img):
    """Centers of the collection rows. The cards are separated by dark gaps (about 5 px) in the empty middle part of
    the list (x 450..590); a card starts right after a gap and is ~91 px tall, so centre = end of gap + 46."""
    g = cv2.cvtColor(img[140:640, 450:590], cv2.COLOR_BGR2GRAY)
    prof = g.mean(axis=1)
    out, run = [], 0
    for i, v in enumerate(list(prof) + [255]):
        if v < 33:
            run += 1
            continue
        if run >= 3:
            out.append(140 + i - 1 + 46)
        run = 0
    out = [y for y in out if y <= LIST_Y1]
    if not out:
        return []
    # cards sit on a fixed 95 px grid: find the phase that most positions agree on and rebuild every row from it
    best_r, best_n = 0, -1
    for r in range(ROW_PITCH):
        n = sum(1 for c in out if min((c - r) % ROW_PITCH, (r - c) % ROW_PITCH) <= 3)
        if n > best_n:
            best_r, best_n = r, n
    first = best_r + ROW_PITCH * ((LIST_Y0 + 20 - best_r + ROW_PITCH - 1) // ROW_PITCH)
    return list(range(first, LIST_Y1, ROW_PITCH))


def sig(img, y):
    return cv2.cvtColor(img[y - 20: y + 20, 95:330], cv2.COLOR_BGR2GRAY)


def same(a, b):
    if a.shape != b.shape or a[6:34].std() < 1e-3:
        return False
    return float(cv2.matchTemplate(b, a[6:34], cv2.TM_CCOEFF_NORMED).max()) > 0.97


def _bin(g):
    """Text pixels = clearly brighter than the (median) background of the picture."""
    return ((g.astype(int) - np.median(g)) > 45).astype(np.uint8) * 255


def selected_ground(win, tag="sel"):
    """World map is open: number of the highlighted (gold outlined) row of the region list, or None when unsure."""
    return read_selected(shot(win), tag)


def read_selected(img, tag="sel"):
    """The highlighted card has another background, so the text is compared as black/white pictures."""
    col = img[GN.LIST_Y0:GN.LIST_Y1, GN.LIST_X0:GN.LIST_X1]
    b, g, r = col[:, 4:14, 0].astype(int), col[:, 4:14, 1].astype(int), col[:, 4:14, 2].astype(int)
    mask = ((r > 150) & (r - b > 40)).sum(axis=1) >= 1
    ys = np.where(mask)[0]
    if len(ys) < 30:
        os.makedirs("plan_debug", exist_ok=True)
        cv2.imwrite("plan_debug/map_nohl_%s.png" % tag, img)
        return None
    yc = int(np.median(ys))
    gray = cv2.cvtColor(col, cv2.COLOR_BGR2GRAY)
    y0 = max(0, yc - 32)
    patch = _bin(gray[y0: yc + 32, GN.NAME_X0 - GN.LIST_X0: GN.NAME_X1 - GN.LIST_X0])
    best = []
    for n in range(1, 80):
        t = GN._tpl(n)
        if t is None:
            break
        tb = _bin(t)
        if patch.shape[0] < tb.shape[0] or patch.shape[1] < tb.shape[1]:
            continue
        sc = float(cv2.matchTemplate(patch, tb, cv2.TM_CCOEFF_NORMED).max())
        best.append((sc, n))
    best.sort(reverse=True)
    if not best or best[0][0] < 0.6 or (len(best) > 1 and best[0][0] - best[1][0] < 0.08):
        cv2.imwrite("plan_debug/map_unsure_%s.png" % tag, img)
        log("   ground read unsure: %s" % best[:3])
        return None
    return best[0][1]


def on_field(img):
    """True when the normal field screen (red HP bar at the top left) is showing instead of the collection screen."""
    band = img[60:76, 92:322].astype(int)
    red = ((band[:, :, 2] > 140) & (band[:, :, 1] < 95) & (band[:, :, 0] < 95)).sum()
    return red > 40


def kalteon_active(img):
    """World map: the small marker under the continent tab Kalteon (x 240) is bright when that tab is the active one."""
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    vals = {}
    for name, x in (("rindel", 101), ("kalteon", 240), ("helrond", 377), ("dungeon", 515)):
        vals[name] = float(g[120:140, x - 8: x + 9].mean())
    return vals["kalteon"] > max(v for k, v in vals.items() if k != "kalteon") + 30


class NotInCollection(Exception):
    pass


def ground_of_tile(win, x, y, tag):
    """Click one item slot -> its first monster ground. Returns (number or None, why)."""
    if on_field(shot(win)):
        raise NotInCollection("the collection screen is not open (field screen is showing)")
    click_n(win, x, y, 0.8)
    img = shot(win)
    if not has_monster_link(img):
        click_n(win, LINK_CLICK[0], LINK_CLICK[1], 1.2)           # the first link (craft / dungeon / ...) opens the pop-up
        if popup_is_open(shot(win)):
            from fav_cleanup import dungeon_check
            bad = dungeon_check(win, tag)
            if bad is not None:
                return None, "far / dungeon (%d)" % bad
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
    before = img
    click_n(win, ARROW_X, POPUP_ROW_YS[0], 2.2)                 # move arrow -> world map with that ground selected
    after = shot(win)
    if float(np.abs(after.astype(np.int16) - before.astype(np.int16)).mean()) < 6:
        close_popup(win)                                        # nothing changed: the arrow did not open the world map
        return None, "arrow did not open the world map"
    if not kalteon_active(after):
        click_n(win, GN.CLOSE_X[0], GN.CLOSE_X[1], 1.2)         # another continent: far away, not used
        if popup_is_open(shot(win)):
            close_popup(win)
        return None, "other continent (far)"
    n = None
    for _ in range(2):
        n = selected_ground(win, tag)
        if n is not None:
            break
        time.sleep(0.8)
    if n is None:
        # the map may show the Favorites sub-tab (only starred grounds): switch to "Region info" and look through the list
        click_n(win, GN.TAB_REGION_INFO[0], GN.TAB_REGION_INFO[1], 1.2)
        for _ in range(2):
            n = selected_ground(win, tag)
            if n is not None:
                break
            time.sleep(0.6)
        if n is None:
            try:
                GN.to_top(win)
                for _ in range(24):
                    n = selected_ground(win, tag)
                    if n is not None:
                        break
                    GN._wheel(win, 3)
            except Exception as e:
                log("   list search failed: %s" % e)
    click_n(win, GN.CLOSE_X[0], GN.CLOSE_X[1], 1.2)             # back to the collection
    if popup_is_open(shot(win)):
        close_popup(win)
    if n is None:
        return None, "ground not recognised"
    return n, "ok"


UNSTAR_HIGH = _os.environ.get('SOL_UNSTAR_HIGH', '0') == '1'   # rows needing more than MAX_PLUS: take the star off (True) or just skip those slots (False)
UNSTAR_IN_PLAN = True       # a row with a +7 item / a far ground / a tower is taken out of the favorites right here


def unstar_row(win, y, s_row):
    """Clicks the star of the row whose name picture is s_row (list position y). Returns True when the row is gone."""
    from fav_cleanup import STAR_X
    for attempt in range(3):
        click_n(win, STAR_X, y, 1.0)
        img = shot(win)
        ys = [yy for yy in row_centers(img) if LIST_Y0 + 20 <= yy <= LIST_Y1 - 25 and same(sig(img, yy), s_row)]
        if not ys:
            return True
        y = ys[0]
    return False


def build(win, max_rows=60):
    """Collection screen must be open. Goes through the tabs Unengraved / Engraved / Favorites (sub tab 'incomplete').
    Returns the plan dict."""
    os.makedirs("plan_debug", exist_ok=True)
    seen, grounds, skipped = [], {}, {}
    rows_done = 0
    slots = []
    for tab_name, tab_xy in TABS:
        log("--- tab %s ---" % tab_name)
        click_n(win, tab_xy[0], tab_xy[1], 1.2)
        click_n(win, TAB_INCOMPLETE[0], TAB_INCOMPLETE[1], 1.0)
        pyautogui.moveTo(win.left + int(500 * win.width / NORM_W), win.top + int(400 * win.height / NORM_H))
        for _ in range(6):                                          # list to the top
            pyautogui.scroll(15 * WHEEL)
            time.sleep(0.4)
        stale = 0
        tab_rows = 0
        while tab_rows < max_rows and stale < 2:
            img = shot(win)
            if on_field(img):
                raise NotInCollection("the collection screen is not open (field screen is showing)")
            cs = row_centers(img)
            cv2.imwrite("plan_debug/page_%s_%02d.png" % (TABKEY[tab_name], tab_rows), img)
            new = 0
            removed = False
            for y in cs:
                if y < LIST_Y0 + 20 or y > LIST_Y1 - 25:
                    continue
                s = sig(img, y)
                if any(same(s, o) for o in seen):
                    continue
                bad_row = False
                seen.append(s)
                new += 1
                rows_done += 1
                tab_rows += 1
                sigfile = "plan_debug/sig_%s_%d.png" % (TABKEY[tab_name], tab_rows)
                cv2.imwrite(sigfile, s)
                for k, x in enumerate(tile_xs(img, y)):
                    if bad_row and UNSTAR_IN_PLAN:
                        break
                    if slot_registered(img, x, y):
                        continue                                      # this slot is done already: nothing to look up
                    lv, lsc = tile_level(img, x, y)
                    if lv is not None and lsc >= 0.6 and str(lv).isdigit() and int(lv) > MAX_PLUS:
                        log("%s row %d slot %d -> needs +%s (too high, skipped)" % (tab_name, tab_rows, k + 1, lv))
                        if int(lv) >= 7 or UNSTAR_HIGH:           # +7 or more: always; +6: only when the user chose it
                            bad_row = True
                        continue
                    n, why = ground_of_tile(win, x, y, "%s_r%d_t%d" % (TABKEY[tab_name], tab_rows, k))
                    log("%s row %d slot %d -> %s" % (tab_name, tab_rows, k + 1, (str(n) + " ok") if n else why))
                    if n is None and ("far" in why or "other continent" in why):
                        bad_row = True
                    if n is not None:
                        if n <= MAX_MAP:
                            slots.append({"tab": TABKEY[tab_name], "sig": sigfile, "x": int(x), "g": int(n), "done": False})
                            grounds[n] = grounds.get(n, 0) + 1
                        else:
                            skipped[n] = skipped.get(n, 0) + 1
                    img = shot(win)                                  # the screen may have shifted a little
                if (not bad_row) and not any(q["sig"] == sigfile for q in slots):
                    tab_rows -= 1                                      # nothing to hunt in this row (all skipped): it does not count
                    rows_done -= 1
                if bad_row and UNSTAR_IN_PLAN:
                    # the row's earlier slots may already be in the plan: take them out again
                    slots[:] = [q for q in slots if q["sig"] != sigfile]
                    ok = unstar_row(win, y, s)
                    log("%s row %d -> star %s (7+/far/tower rule)" % (tab_name, tab_rows, "removed" if ok else "NOT removed"))
                    if ok:
                        removed = True
                        tab_rows -= 1                              # a removed row does not count as a planned row
                        rows_done -= 1
                        break
                if tab_rows >= max_rows:
                    break
            if removed:
                continue                                          # the list moved up: look at this page again
            stale = stale + 1 if new == 0 else 0
            pyautogui.moveTo(win.left + int(500 * win.width / NORM_W), win.top + int(400 * win.height / NORM_H))
            pyautogui.scroll(-16 * WHEEL)
            time.sleep(0.8)
    grounds = {}
    for q in slots:
        grounds[q["g"]] = grounds.get(q["g"], 0) + 1
    plan = {"grounds": {str(k): v for k, v in sorted(grounds.items())}, "too_far": {str(k): v for k, v in skipped.items()},
            "rows": rows_done, "built": time.strftime("%Y-%m-%d %H:%M:%S"), "slots": slots}
    json.dump(plan, open(PLAN_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    log("plan: %s" % plan["grounds"])
    return plan


def slot_registered(img, x, y):
    """A registered slot shows a pale gold check mark at the upper left of its picture (the gold frame of a selected
    slot is thinner and stays outside this window)."""
    r = img[y - 27:y - 9, x - 24:x - 6].astype(int)
    b, g, rr = r[:, :, 0], r[:, :, 1], r[:, :, 2]
    return int(((rr > 150) & (g > 130) & (rr - b > 35)).sum()) >= 30


def remaining(win, plan=None):
    """Looks at the incomplete lists again (no clicks on items) and marks which planned slots are registered now.
    Returns {ground: slots still open} (grounds <= MAX_MAP). The collection screen must be open."""
    plan = plan or load_plan()
    if not plan or not plan.get("slots"):
        return None
    slots = plan["slots"]
    sigs = {}
    for sl in slots:
        if sl["sig"] not in sigs:
            sigs[sl["sig"]] = cv2.imread(sl["sig"], cv2.IMREAD_GRAYSCALE)
    for tab_name, tab_xy in TABS:
        key = TABKEY[tab_name]
        mine = [sl for sl in slots if sl["tab"] == key and not sl.get("done")]
        if not mine:
            continue
        for attempt in range(3):
            click_n(win, tab_xy[0], tab_xy[1], 1.2)
            click_n(win, TAB_INCOMPLETE[0], TAB_INCOMPLETE[1], 1.0)
            pyautogui.moveTo(win.left + int(500 * win.width / NORM_W), win.top + int(400 * win.height / NORM_H))
            for _ in range(6):
                pyautogui.scroll(15 * WHEEL)
                time.sleep(0.4)
            matched = set()
            rows_seen = 0
            stale = 0
            pages = 0
            finished = False
            while pages < 40:
                img = shot(win)
                if on_field(img):
                    raise NotInCollection("the collection screen is not open (field screen is showing)")
                cs = row_centers(img)
                rows_seen += len(cs)
                new = 0
                for y in cs:
                    if y < LIST_Y0 + 20 or y > LIST_Y1 - 25:
                        continue
                    cur = sig(img, y)
                    for name, ref in sigs.items():
                        if ref is None or not name.startswith("plan_debug/sig_%s_" % key):
                            continue
                        if same(ref, cur):
                            if name not in matched:
                                new += 1
                            matched.add(name)
                            for sl in mine:
                                if sl["sig"] == name and slot_registered(img, sl["x"], y):
                                    sl["done"] = True
                            break
                pages += 1
                stale = stale + 1 if new == 0 else 0
                if stale >= 2:
                    finished = True
                    break
                pyautogui.moveTo(win.left + int(500 * win.width / NORM_W), win.top + int(400 * win.height / NORM_H))
                pyautogui.scroll(-16 * WHEEL)
                time.sleep(0.8)
            if finished and (matched or rows_seen == 0):
                for sl in mine:
                    if sl["sig"] not in matched:
                        sl["done"] = True            # the whole row left the incomplete list: complete
                break
            if finished:
                # rows are visible but none of them is a planned one: probably the wrong tab/list is showing -> look again
                log("%s: no planned row recognised in the list (attempt %d of 3) -> opening the tab again" % (key, attempt + 1))
                continue
            break
        log("%s: %d of %d planned slots still open" % (key, sum(1 for sl in slots if sl["tab"] == key and not sl.get("done")),
                                                      sum(1 for sl in slots if sl["tab"] == key)))
    json.dump(plan, open(PLAN_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    rem = {}
    for sl in slots:
        if not sl.get("done"):
            rem[sl["g"]] = rem.get(sl["g"], 0) + 1
    return rem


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
        except NotInCollection as e:
            log("STOPPED: %s" % e)
        finally:
            if not on_field(shot(win)):
                close_collection(win)
    elif mode == "rows":                         # test: only show what the row finder sees (collection screen must be open)
        img = shot(win)
        cs = row_centers(img)
        log("rows at y = %s" % cs)
        for y in cs:
            log("  y=%d slots at x=%s" % (y, tile_xs(img, y)))
