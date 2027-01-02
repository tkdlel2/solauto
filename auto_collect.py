import random
import json
import os
import threading
import time
import cv2
import numpy as np
import pyautogui
import keyfocus  # noqa: F401
from bot import find_game_window, focus_game
pyautogui.FAILSAFE = False      # bot.py turns the corner-stop on again when it is (re)loaded: a mouse in the corner must not kill the job
from fav_cleanup import shot, click_n
import helpdesk as H
import ground_nav as GN

# auto_collect.py - the hunting loop:  go to a ground -> hunt (auto-hunt) -> every few minutes run one normal round
#   (register / enhance in the collection, then multi-dismantle) -> next ground.
#   Safety: HP is watched; when HP gets low the character goes back to the previous (easier) ground and the
#   too-hard ground is remembered per character in auto_state.json; death stops everything and leaves a picture.
#   Delete key stops it at once (the GUI raises an exception in the next mouse / keyboard action).

STATE = "auto_state.json"
HP_BAR = (92, 60, 322, 76)        # x0, y0, x1, y1 of the red HP bar on the 1267x722 picture
WEIGHT_LIMIT = 49                  # run a round (fill collection / dismantle) when the bag weight is at least this percent
LOW_HP = 0.35                     # below this fraction the ground is too hard
DEAD_HP = 0.03


def log(t):
    print(t)
    try:
        H.log("[auto] " + t)
    except Exception:
        pass


def load_state():
    try:
        return json.load(open(STATE, "r", encoding="utf-8"))
    except Exception:
        return {"too_hard": []}


def save_state(s):
    json.dump(s, open(STATE, "w", encoding="utf-8"), ensure_ascii=False)


def hp_fraction(img):
    """Share of the HP bar that is red (None when the bar cannot be seen, e.g. a full screen window is open)."""
    x0, y0, x1, y1 = HP_BAR
    return hp_fraction_band(img[y0:y1, x0:x1])


def hp_fast(win):
    """Same result as hp_fraction(shot(win)) but only the small HP bar area is captured (about 10x faster)."""
    x0, y0, x1, y1 = HP_BAR
    sx, sy = win.width / 1267.0, win.height / 722.0
    im = pyautogui.screenshot(region=(int(win.left + x0 * sx), int(win.top + y0 * sy),
                                      max(4, int((x1 - x0) * sx)), max(2, int((y1 - y0) * sy))))
    band = cv2.cvtColor(np.array(im), cv2.COLOR_RGB2BGR)
    band = cv2.resize(band, (x1 - x0, y1 - y0), interpolation=cv2.INTER_AREA)
    return hp_fraction_band(band)


def hp_fraction_band(band):
    x0, y0, x1, y1 = HP_BAR
    band = band.astype(np.int16)
    b, g, r = band[:, :, 0], band[:, :, 1], band[:, :, 2]
    red = ((r > 140) & (g < 95) & (b < 95) & (r - g > 70)).mean(axis=0)     # per column: share of red pixels
    cols = red > 0.5
    if cols.sum() < 3 and red.max() < 0.2:
        return 0.0 if looks_like_bar(band) else None
    idx = np.where(cols)[0]
    return float((idx.max() + 1) / (x1 - x0)) if len(idx) else 0.0


def looks_like_bar(band):
    """An empty bar is dark with a lighter frame; a missing bar (menu open) is something else - treat as unknown."""
    return float(band.mean()) < 90


def sleep_checked(sec):
    """Sleep in 1-second steps; pyautogui.moveRel raises when the Delete key was pressed."""
    end = time.time() + sec
    while time.time() < end:
        pyautogui.moveRel(0, 0)
        time.sleep(1)


HUD_BOX = (22, 45, 92, 115)         # level circle at the top left: only visible on the field screen (windows cover it)
HUD_FILE = "hud2.png"


def _edges(g):
    return cv2.Canny(cv2.GaussianBlur(g, (3, 3), 0), 60, 160)


def _hud_gray(img):
    x0, y0, x1, y1 = HUD_BOX
    return _edges(cv2.cvtColor(img[y0 - 5:y1 + 5, x0 - 5:x1 + 5], cv2.COLOR_BGR2GRAY))


def learn_hud(img):
    """Remembers how the field HUD looks (once, while the HP bar is clearly full of red)."""
    if os.path.exists(HUD_FILE):
        return
    f = hp_fraction(img)
    if f is not None and f > 0.5:
        x0, y0, x1, y1 = HUD_BOX
        cv2.imwrite(HUD_FILE, _edges(cv2.cvtColor(img[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)))
        log("learned the field HUD picture")


def hud_present(img):
    """True when the field HUD is visible (no full-screen window on top). True too when not learned yet."""
    if not os.path.exists(HUD_FILE):
        return True
    t = cv2.imread(HUD_FILE, cv2.IMREAD_GRAYSCALE)
    if t is None:
        return True
    res = cv2.matchTemplate(_hud_gray(img), t, cv2.TM_CCOEFF_NORMED)
    return float(res.max()) >= 0.45


def close_windows(win, tries=4):
    """A window (collection, bag, map ...) is open on top of the field: press its X until the HUD is back."""
    for _ in range(tries):
        if hud_present(shot(win)):
            return True
        time.sleep(1.0)
        if hud_present(shot(win)):
            return True
        try:
            if getattr(win, "isMinimized", False) or win.left < -1000:
                log("the game window is minimized -> bringing it back")
                focus_game(win)
                time.sleep(1.5)
                continue
        except Exception:
            pass
        log("a window is open on the field screen -> closing it")
        click_n(win, 1218, 62, 1.2)
    return hud_present(shot(win))


CFG = {}
AH = {"next": 0.0, "last": None, "same": 0}   # hunting check state (Nine must change)
RETURNED = threading.Event()        # set by the heal guard after it pressed F5 (return scroll): the hunting loop must react
GUARD_QUIET_UNTIL = [0.0]


def start_return(win):
    """Quest mode, started by the button: go to town first (return scroll) so shop / bag work happens before the quest hunt."""
    from fav_cleanup import click_n
    log("quest mode: starting with a return to town (shop + bag), then back to the quest")
    for attempt in range(2):
        for _ in range(5):
            click_n(win, SCROLL_SLOT[0], SCROLL_SLOT[1], 0.12)
        t0 = time.time()
        while time.time() - t0 < 18:
            sleep_checked(0.5)
            if not hud_present(shot(win)):
                RETURNED.set()                       # same path as an HP return: after_return buys scrolls, then the quest line is clicked
                AH["start_cycle"] = True
                return True
        if attempt == 0:
            log("quest mode: the click did not start the return -> pressing F5 once")
            pyautogui.press("f5")
            t0 = time.time()
            while time.time() - t0 < 18:
                sleep_checked(0.5)
                if not hud_present(shot(win)):
                    RETURNED.set()
                    AH["start_cycle"] = True
                    return True
    log("quest mode: the return did not start (maybe already in town) -> clicking the quest line now")
    return False


def _gkey(win, key):
    """A key press the game really sees: game window in front, key held for a moment (a 0-ms tap is sometimes missed)."""
    try:
        focus_game(win)
    except Exception:
        pass
    pyautogui.keyDown(key)
    time.sleep(0.1)                   # NOT sleep_checked (it sleeps a full second -> key auto-repeat toggles the panel again)
    pyautogui.keyUp(key)


def show_companion(win):
    """F9 -> the character panel (the 'switch' button visible). F9 closes it when it is already open, so look after every press."""
    import revive
    for k in range(3):
        _gkey(win, "f9")
        for _w in range(6):               # the panel can take a few seconds to fade in on a slow PC: look for up to ~3 s before pressing again
            time.sleep(0.5)
            pyautogui.moveRel(0, 0)
            if revive.switch_button(shot(win)) is not None:
                return True
        log("quest mode: F9 did not show the character panel (try %d)" % (k + 1))
    return False


def show_quest(win):
    """F6 -> the quest list (the character panel is gone). Checked after every press, retried when the panel is still there."""
    import revive
    for k in range(3):
        _gkey(win, "f6")
        for _w in range(6):
            time.sleep(0.5)
            pyautogui.moveRel(0, 0)
            if revive.switch_button(shot(win)) is None:
                time.sleep(0.5)
                return True
        log("quest mode: F6 did not bring the quest list back (try %d)" % (k + 1))
    return False


QUEST_ROW = (195, 200)                 # normalized picture: first line of the quest list on the left of the HUD


def click_quest(win):
    """Quest mode: click the first quest line so the character walks to the quest and auto-hunts for it.
    Checks that hunting really started (ON banner or the Nine changing); clicks again (also slightly different spots), last resort Y."""
    import fav_cleanup as FC
    import autohunt
    close_windows(win)
    t_hp = time.time()                         # never walk out to hunt with a nearly empty HP bar (a freshly revived character): rest in town first
    low_logged = False
    while time.time() - t_hp < 90:
        f_hp = hp_fast(win)
        if f_hp is None or f_hp >= 0.75:
            break
        if not low_logged:
            log("quest mode: HP %d%% is too low to go hunting -> resting first (until 75%%, up to 90 s)" % int(f_hp * 100))
            low_logged = True
        sleep_checked(3.0)
    show_companion(win)                        # F9 / F6 are checked: a missed key must not leave the quest list closed
    show_quest(win)
    row = max(1, min(3, int(CFG.get("quest_row", 1) or 1)))
    qy = QUEST_ROW[1] + (row - 1) * 52               # the quest lines on the left of the HUD are ~52 apart (normalized)
    spots = [(QUEST_ROW[0], qy), (QUEST_ROW[0] + 40, qy - 6), (QUEST_ROW[0] - 20, qy + 8)]
    ok = False
    for k, (x, y) in enumerate(spots):
        log("quest mode: clicking the first quest line (try %d, spot %d,%d) -> the character goes to the quest" % (k + 1, x, y))
        FC.click_n(win, x, y, pause=2.0)
        sleep_checked(8)                                 # walking / loading
        try:
            ok = bool(autohunt.banner(shot(win))) or hunting_by_nine(win, tries=3, gap=10)
        except Exception:
            ok = False
        if ok:
            log("quest mode: the character is hunting the quest again")
            break
        log("quest mode: no sign of hunting after the click")
    if not ok:
        log("quest mode: still nothing -> pressing Y (auto hunt) as the last resort")
        autohunt.start(win, log)
    AH["same"] = 0
    AH["last"] = None
    AH["still"] = 0


def after_return(win, cfg):
    """The character used the return scroll (F5) and stands in town: wait for the cast, buy new scrolls, and the caller walks back."""
    log("returned to town (HP guard) -> waiting for the teleport")
    GUARD_QUIET_UNTIL[0] = time.time() + 240      # in town the HP bar is still low: the guard must not read a second return scroll while shop/bag work runs
    for _ in range(20):
        time.sleep(1.0)
        pyautogui.moveRel(0, 0)
    RETURNED.clear()
    try:
        import town_shop
        town_shop.buy_return_scrolls(win, cfg, log)
    except ImportError:
        log("shop purchase of return scrolls: not built yet")
    except Exception as e:
        log("shop purchase failed: %s" % e)
    try:
        close_windows(win)
        rest_in_town(win)
    except Exception:
        pass
    GUARD_QUIET_UNTIL[0] = time.time() + 20
    return pick_return_ground(cfg)


OTHER_SKIP_UNTIL = [0.0]


def companion_recover(win, cfg):
    """Wrapper: keep the heal guard quiet for the whole recovery. The other character stands in town at 25-60% HP while it rests;
    without this the guard read that low bar and clicked the return scroll 5 times in town (PC7/PC9/PC10: return click during the
    sub's rest, then the shop / 'walk to ground' of the next step failed)."""
    GUARD_QUIET_UNTIL[0] = time.time() + 600
    try:
        return _companion_recover_inner(win, cfg)
    finally:
        GUARD_QUIET_UNTIL[0] = time.time() + 20


def _companion_recover_inner(win, cfg):
    """The other character of the account is dead: switch to it, revive + restore, buy scrolls, send it hunting, switch back."""
    import revive
    log("the other character is dead -> switching to it")
    if not revive.switch_character(win, log):
        return False
    time.sleep(3.0)
    try:
        revive.learn_other(win, log)
    except Exception:
        pass
    for k in range(2):                                    # accuracy first: make sure it really IS the other character now
        m = revive.is_main(shot(win))
        if m is not True:
            break
        log("still the main character in front -> switching again")
        revive.switch_character(win, log)
        time.sleep(4.0)
    else:
        log("the switch did not work -> not recovering now")
        return False
    revive.recover(win, log)
    time.sleep(3.0)
    try:
        import town_shop
        town_shop.buy_return_scrolls(win, cfg, log)
    except Exception as e:
        log("shop purchase failed: %s" % e)
    import random
    gs = [int(x) for x in (cfg.get("sub_grounds") or []) if str(x).isdigit() and 1 <= int(x) <= 60] or [47]
    g = random.choice(gs)                          # the grounds chosen in the GUI for this (stronger) character
    try:
        rest_in_town(win, "other character: ")
    except Exception:
        pass
    log("other character: going to ground %d (random pick of %s)" % (g, gs))
    try:
        GN.log = log                                 # the map search messages (row found / not found) belong in bot_log too
    except Exception:
        pass
    if GN.goto(win, g):
        time.sleep(2.0)
        import autohunt                      # death stopped the auto hunting: start it again (Y + banner check)
        autohunt.start(win, log)
        log("other character: auto hunting started on ground %d" % g)
        time.sleep(3.0)
    else:
        log("other character: could not walk to ground %d -> not checking the other character again for 20 min (it stands 'waiting', not dead)" % g)
        OTHER_SKIP_UNTIL[0] = time.time() + 1200
    for _k in range(3):                       # back to the original character (button not found = nothing clicked, so a retry is safe; PC4 stayed on the wrong character for 45 min)
        if revive.switch_character(win, log):
            break
        time.sleep(4.0)
    try:
        time.sleep(2.0)
        revive.ensure_main(win, log, hud_present)
    except Exception as e:
        log("main character check failed: %s" % e)
    GUARD_QUIET_UNTIL[0] = time.time() + 20
    return True


def rest_in_town(win, label=""):
    """Never walk out to hunt with a nearly empty HP bar: wait in town until HP is back to 75% (at most 90 s)."""
    t0 = time.time()
    logged = False
    while time.time() - t0 < 90:
        try:
            f = hp_fast(win)
        except Exception:
            return
        if f is None or f >= 0.75:
            return
        if not logged:
            log("%sHP %d%% is too low to go hunting -> resting in town first (until 75%%, up to 90 s)" % (label, int(f * 100)))
            logged = True
        sleep_checked(3.0)


def pick_return_ground(cfg):
    """Random choice among the grounds the user listed for walking back after a return (None = keep the old one)."""
    import random
    gs = [int(x) for x in cfg.get("return_grounds", []) if str(x).isdigit() and 1 <= int(x) <= 60]
    g = random.choice(gs) if gs else None
    if g:
        if not CFG.get("quest_mode"):
            log("return: walking back to ground %d (random pick of %s)" % (g, gs))
    return g


def watch(win, seconds, label):
    """Hunt for `seconds`; returns 'ok', 'low' (HP too low) or 'dead'."""
    end = time.time() + seconds
    low_n = dead_n = 0
    while time.time() < end:
        sleep_checked(10)
        if RETURNED.is_set():
            return "returned"
        img = shot(win)
        try:
            import revive
            if revive.dead_screen(img):                        # death screen: revive, restore the penalty, then walk back
                now_t = time.time()
                AH["deaths"] = [t for t in AH.get("deaths", []) if now_t - t < 1200] + [now_t]
                if len(AH["deaths"]) >= 2 and AH.get("heal_bump", 0) < 20:
                    AH["heal_bump"] = AH.get("heal_bump", 0) + 10
                    log("died %d times in 20 min -> the return guard now starts earlier: +%d%% (HP below %s%%)"
                        % (len(AH["deaths"]), AH["heal_bump"], min(90, pct_range(CFG.get("heal_pct", "50-70"))[1] + AH["heal_bump"])))
                if revive.recover(win, log):
                    RETURNED.set()
                    return "returned"
                return "dead"
        except Exception as e:
            log("death handling failed: %s" % e)
        try:
            if time.time() >= AH.get("align_next", 0):                # keep the game window top-left at its usual size
                AH["align_next"] = time.time() + 30
                import bot as _bot
                if not hasattr(_bot, "align_game"):          # an old bot.py is still loaded in this process: reload it
                    import importlib
                    _bot = importlib.reload(_bot)
                if _bot.align_game(win):
                    img = shot(win)
        except Exception as e:
            if not AH.get("align_err"):                      # say it once, not every 30 s
                AH["align_err"] = True
                log("window align failed (not repeated): %s" % e)
            AH["align_next"] = time.time() + 600
        peek = False
        if CFG.get("quest_mode"):
            # the quest list (F6) and the character panel (F9) share the same spot of the screen and the same key closes a panel again:
            # every 5 minutes F9 shows the character panel for the checks below, afterwards F6 brings the quest list back
            if time.time() >= AH.get("peek_next", 0) and hud_present(img):
                AH["peek_next"] = time.time() + 300
                AH["main_next"] = 0
                log("quest mode: F9 -> looking at the character panel (main character / other character alive?)")
                AH["peek_t0"] = time.time()
                if not show_companion(win):
                    log("quest mode: the character panel did not open -> skipping this check")
                    show_quest(win)
                    continue
                peek = True
                img = shot(win)
        run_checks = (not CFG.get("quest_mode")) or peek
        try:
            import revive
            if run_checks and time.time() >= AH.get("main_next", 0) and hud_present(img):      # the MAIN character must be the one in front (not in quest mode: the user chose who hunts)
                AH["main_next"] = time.time() + 45
                revive.ensure_main(win, log, hud_present)
                img = shot(win)
        except Exception as e:
            log("main character check failed: %s" % e)
        try:
            import revive
            if run_checks and time.time() >= OTHER_SKIP_UNTIL[0] and hud_present(img) and revive.companion_dead(img):
                companion_recover(win, CFG)
                AH["next"] = time.time() + 60
                if CFG.get("quest_mode"):
                    click_quest(win)                         # the switch (and back) cleared the quest selection
                if peek:
                    show_quest(win)                          # quest list back
                continue
        except Exception as e:
            log("other character handling failed: %s" % e)
        if peek:
            ok_q = show_quest(win)                           # quest list back
            log("quest mode: F6 -> quest list is back" if ok_q else "quest mode: F6 -> could not confirm that the quest list is back")
            img = shot(win)
            try:
                import revive as _rv
                if _rv.SWITCH_AT >= AH.get("peek_t0", 0):
                    log("quest mode: the character was switched -> the quest selection is gone, clicking the quest line again")
                    click_quest(win)
            except Exception as e:
                log("quest mode: re-click after the switch failed: %s" % e)
        if time.time() >= AH["next"] and hud_present(img):      # hunting check: the Nine must change while the character hunts
            AH["next"] = time.time() + 60
            rg = nine_range(win)
            if rg is not None:
                AH["same"] = AH["same"] + 1 if rg == AH["last"] else 0
                if rg != AH["last"]:
                    AH["nine_change_t"] = time.time()            # the Nine moves = the character hunts = it is alive
                AH["last"] = rg
                if AH["same"] >= 2:                              # same Nine for ~2 minutes -> auto hunting (Y) is probably off
                    if CFG.get("quest_mode"):
                        # Y would replace the quest's own auto progress by plain auto hunting ("quest auto progress ended"): click the quest instead
                        log("Nine unchanged for 2 minutes (%s) -> quest mode: clicking the quest line (Y is not pressed)" % (rg,))
                        click_quest(win)
                    else:
                        log("Nine unchanged for 2 minutes (%s) -> making sure auto hunting is ON (Y)" % (rg,))
                        import autohunt
                        autohunt.start(win, log)
                    AH["same"] = 0
                    AH["last"] = None
                if rg == AH.get("still_last"):                  # minutes the Nine has not changed at all (independent of the Y press)
                    AH["still"] = AH.get("still", 0) + 1
                else:
                    AH["still"] = 0
                AH["still_last"] = rg
                if AH.get("retry_ground") and AH["still"] >= 5:   # 5 minutes without any change: probably standing in town
                    AH["still"] = 0
                    return "stuck"
            img = shot(win)
        learn_hud(img)
        f = hp_fraction(img)
        if f is None:
            continue
        if f <= DEAD_HP and not hud_present(img):
            close_windows(win)           # not dead: a window was left open
            dead_n = 0
            continue
        if f <= DEAD_HP:
            dead_n += 1
        else:
            dead_n = 0
        low_n = low_n + 1 if f < LOW_HP else 0
        if dead_n >= 3:
            if time.time() - AH.get("nine_change_t", 0) < 180:      # the Nine is still changing -> alive and hunting: the HP bar reading is wrong, not "dead"
                if time.time() - AH.get("false_dead_log", 0) > 1800:
                    AH["false_dead_log"] = time.time()
                    x0_, y0_, x1_, y1_ = HP_BAR
                    log("HP bar reads empty but the Nine is still changing -> the character is alive, ignoring the HP reading (band mean %.0f)"
                        % float(img[y0_:y1_, x0_:x1_].mean()))
                dead_n = 0
                low_n = 0
                continue
            return "dead"
        if low_n >= 3:
            return "low"
    return "ok"


LAST_REM = None


def ground_left(win, g):
    """How many planned collection slots of ground g are still open (None when unknown). Opens and closes the collection."""
    try:
        import collect_plan as CP
        plan = CP.load_plan()
        if not plan or not plan.get("slots"):
            return None
        CP.open_collection(win)
        try:
            rem = CP.remaining(win, plan)
        finally:
            if not CP.on_field(shot(win)):
                CP.close_collection(win)
        if rem is None:
            return None
        log("open slots per ground: %s" % dict(sorted(rem.items())))
        global LAST_REM
        LAST_REM = dict(rem)
        # one favorite row at a time: only the slots of the first (top) row that still has an open slot count
        front = None
        for sl in plan["slots"]:
            if not sl.get("done"):
                front = sl["sig"]
                break
        n_front = sum(1 for sl in plan["slots"] if not sl.get("done") and sl["sig"] == front and int(sl["g"]) == int(g))
        log("front row open slots on ground %d: %d" % (g, n_front))
        return n_front
    except Exception as e:
        log("progress check failed: %s" % e)
        return None


FRONT_ROWS = 1                     # the plan only looks at the top favorite rows (rows that break the rules are unstarred on the way)
FARM_GROUNDS = [28, 29, 31, 32, 39]  # the money grounds (the user's list): Nine is farmed here when it runs short
FARM_GROUND = FARM_GROUNDS[-1]
FARM_TARGET = 1000000              # go back to the collection work when this much Nine is reached
NINE_LOW = 100000                  # "short of Nine" = below this -> go and farm
FARM_STAY_MIN = 20                 # minutes on one money ground before trying the next one
FARM_MAX_MIN = 120                 # safety: when Nine cannot be read, farm at most this long


def nine_now(win):
    """Nine on the field screen (int) or None when it cannot be read."""
    try:
        import importlib
        import gold as GD
        GD = importlib.reload(GD)
        return GD.read_gold(shot(win))
    except Exception as e:
        log("Nine check failed: %s" % e)
        return None


def nine_range(win):
    """(low, high) bounds of the Nine; equal when every digit was read. None when nothing could be read."""
    try:
        import importlib
        import gold as GD
        GD = importlib.reload(GD)
        return GD.read_gold_range(shot(win))
    except Exception as e:
        log("Nine check failed: %s" % e)
        return None


def hunting_by_nine(win, tries=5, gap=12):
    """True when the Nine changes within ~1 minute (the character is hunting). Presses nothing."""
    first = nine_range(win)
    if first is None:
        return False
    for _ in range(tries):
        sleep_checked(gap)
        cur = nine_range(win)
        if cur is not None and cur != first:
            return True
    return False


def farm_settings(cfg):
    """(grounds, low, target) from the GUI settings (cfg) with the module defaults as fallback."""
    gs = []
    for x in (cfg.get("farm_grounds") or FARM_GROUNDS):
        try:
            gs.append(int(x))
        except (TypeError, ValueError):
            pass
    gs = gs or list(FARM_GROUNDS)
    try:
        low = int(cfg.get("nine_low", NINE_LOW))
        tgt = int(cfg.get("nine_target", FARM_TARGET))
    except (TypeError, ValueError):
        low, tgt = NINE_LOW, FARM_TARGET
    return gs, low, max(tgt, low)


def farm_money(win, cfg):
    """Hunt on the money grounds (chosen in the GUI; default 28, 29, 31, 32, 39 in turn) until the Nine reach the target.
    While farming only the DISMANTLE part of a round is run (no collection work). Returns 'ok', 'low', 'dead', 'stop' or 'fail'."""
    import importlib
    import round_runner as RR
    import weight as WT
    WT = importlib.reload(WT)
    grounds, low, target = farm_settings(cfg)
    dis_only = bool(cfg.get("farm_dismantle_only", True))
    fcfg = dict(cfg)
    if dis_only:
        fcfg["enhance"] = False
        fcfg["dismantle"] = True
        fcfg["dismantle_leftovers"] = True
    log("=== NINE FARMING: money grounds %s, until %s Nine%s ===" % (grounds, format(target, ","),
        " - only dismantling while farming" if dis_only else ""))
    end = time.time() + FARM_MAX_MIN * 60
    k = 0
    last_round = time.time()
    while time.time() < end:
        g = grounds[k % len(grounds)]
        k += 1
        if not GN.goto(win, g):
            log("could not go to the money ground %d" % g)
            continue
        until = min(end, time.time() + FARM_STAY_MIN * 60)
        while time.time() < until:
            v = watch(win, 120, g)
            if v == "returned":
                g = after_return(win, cfg) or g
                if not GN.goto(win, g):
                    return "fail"
                continue
            if v != "ok":
                return v
            rg = nine_range(win)
            if rg is None:
                log("Nine: not readable yet")
            else:
                log("Nine: %s%s (money ground %d)" % (format(rg[0], ","), "" if rg[0] == rg[1] else " .. %s" % format(rg[1], ","), g))
                if rg[0] >= target:                      # even the lowest possible value is enough
                    return "ok"
            try:
                w = WT.weight_now(win)
            except Exception:
                w = None
            heavy = (w is not None and w >= WEIGHT_LIMIT) or bool(getattr(WT, "LAST_FULL", False))
            if heavy or time.time() - last_round >= 180:
                log("money ground %d: %s round (%s)" % (g, "dismantle-only" if dis_only else "full", "weight" if heavy else "interval"))
                rr = RR.run_round(win, fcfg)
                last_round = time.time()
                if rr == "stop":
                    return "stop"
    log("farming time is over (%d min) -> going back" % FARM_MAX_MIN)
    return "ok"


KEEP_STREAK = [2]          # rounds in a row that kept collection-registrable items; 2 at the start = the first round cleans the bag
KEEP_ROUNDS_MAX = 2        # keep them for at most this many rounds in a row (the bag has only 100 slots)


def round_cfg(cfg, heavy):
    """Collection-registrable items (e.g. a +5 item for a +6 slot) are KEPT after the round, so that a slot is seen through to
    its end. Only when the bag stays heavy (a weight round right after a weight round) they are dismantled too."""
    c = dict(cfg)
    heavy = bool(heavy) or KEEP_STREAK[0] >= KEEP_ROUNDS_MAX
    KEEP_STREAK[0] = 0 if heavy else KEEP_STREAK[0] + 1
    c["dismantle_leftovers"] = heavy
    return c


def hunt_ground(win, g, minutes, round_minutes, cfg, state):
    """Go to ground g, hunt `minutes`, run a round every `round_minutes`. Returns 'ok', 'low', 'dead', 'stop' or 'fail'."""
    import round_runner as RR
    left0 = ground_left(win, g)
    if left0 == 0:
        log("ground %d: nothing open here -> skipped without hunting" % g)
        return "ok"
    r0 = nine_range(win)
    n0 = r0[1] if r0 else None                    # the highest possible value: farm only when even that is too low
    if n0 is not None and n0 < farm_settings(cfg)[1]:
        log("Nine %s is below %s -> farming on the money grounds first" % (format(n0, ","), format(farm_settings(cfg)[1], ",")))
        v = farm_money(win, cfg)
        if v != "ok":
            return v
    if not GN.goto(win, g):
        log("could not go to ground %d" % g)
        return "fail"
    import importlib
    import weight as WT
    WT = importlib.reload(WT)
    end = time.time() + minutes * 60
    last_round = time.time()
    last_was_weight = False
    while time.time() < end:
        verdict = watch(win, min(120, max(5, end - time.time())), g)
        if verdict == "returned":
            g = after_return(win, cfg) or g
            if not GN.goto(win, g):
                return "fail"
            last_round = time.time()
            continue
        if verdict != "ok":
            return verdict
        why = None
        try:
            w = WT.weight_now(win)
        except Exception as e:
            w = None
            log("weight check failed: %s" % e)
        if w is None:
            log("bag weight: not readable yet (unknown digits are saved in weight_samples)")
        else:
            log("bag weight %.2f%%" % w)
            if w >= WEIGHT_LIMIT:
                why = "weight %.0f%% >= %d%%" % (w, WEIGHT_LIMIT)
        if why is None and getattr(WT, "LAST_FULL", False):
            why = "bag slots full"
        if why is None:
            rn = nine_range(win)
            nn = rn[1] if rn else None
            if nn is not None and nn < farm_settings(cfg)[1]:
                log("Nine %s is below %s -> farming on the money grounds" % (format(nn, ","), format(farm_settings(cfg)[1], ",")))
                v = farm_money(win, cfg)
                if v != "ok":
                    return v
                log("enough Nine again -> back to ground %d" % g)
                if not GN.goto(win, g):
                    return "fail"
                last_round = time.time()
                continue
        if why is None and time.time() - last_round >= round_minutes * 60:
            why = "interval"
        if why is None:
            continue
        log("ground %d: running a round (%s)" % (g, why))
        is_weight = why.startswith("weight")
        rr = RR.run_round(win, round_cfg(cfg, is_weight and last_was_weight))
        last_was_weight = is_weight
        if rr == "stop":
            return "stop"
        if rr == "poor":
            log("not enough Nine for scrolls -> going to the money grounds to earn Nine")
            v = farm_money(win, cfg)
            if v != "ok":
                return v
            log("enough Nine again -> back to ground %d" % g)
            if not GN.goto(win, g):
                return "fail"
        last_round = time.time()
        left = ground_left(win, g)
        if left == 0:
            log("ground %d: every planned slot here is registered -> moving on" % g)
            return "ok"
    # the hunting time of this ground is over: register what dropped and dismantle the rest once before moving on
    log("ground %d: time is over -> one last round before moving on" % g)
    rr = RR.run_round(win, round_cfg(cfg, False))
    if rr == "stop":
        return "stop"
    return "ok"


def handle(verdict, g, win, state):
    """Common reaction to a verdict. Returns True when the whole run must stop."""
    if verdict == "dead":
        cv2.imwrite("auto_dead_%s.png" % time.strftime("%H%M%S"), shot(win))
        log("the character seems DEAD on ground %d -> stopped (picture saved: auto_dead_*.png)" % g)
        return True
    if verdict == "stop":
        log("the round asked to stop")
        return True
    if verdict == "low":
        log("HP too low on ground %d -> remembered as too hard for this character" % g)
        state["too_hard"].append(g)
        save_state(state)
    return False


CLICKS = 5                         # clicks on the return scroll slot per attempt
SCROLL_SLOT = (813, 650)           # the F5 quick slot (return scroll) in the normalized 1267x722 game picture


def pct_range(v, default=(50, 70)):
    """'50-70' -> (50, 70); '70' -> (70, 70); anything else -> default."""
    try:
        s = str(v).replace("~", "-").replace("%", "").strip()
        if "-" in s:
            lo, hi = [int(float(x)) for x in s.split("-", 1)]
        else:
            lo = hi = int(float(s))
        lo, hi = sorted((max(5, min(95, lo)), max(5, min(95, hi))))
        return lo, hi
    except Exception:
        return default


def heal_guard(win, cfg, stop):
    """Background watcher: when the red HP bar is below heal_pct percent and we are on the field screen, the return scroll
    (F5) is pressed right away (Y is NOT pressed first). The game window is brought to the front before every key press
    (keyfocus). The guard checks that the return really started (loading picture). Only when the return did not start
    twice in a row (hunting may cancel the cast) it stops the auto hunting once with Y as the last resort."""
    import autohunt
    lo_p, hi_p = pct_range(cfg.get("heal_pct", "50-70"))
    base_pct = random.randint(lo_p, hi_p)               # re-picked inside the range once a minute
    pick_t = time.time()
    pct = base_pct / 100.0
    presses = max(1, min(10, int(cfg.get("heal_presses", 3))))
    log("return guard on: HP below %s%% -> mouse click on the return scroll slot right away (F5 only as a backup)" % (("%d-%d" % (lo_p, hi_p)) if lo_p != hi_p else str(lo_p)))
    last = 0.0
    fails = 0                        # how many return attempts in a row did not start
    hunt_off = False                 # True: the last-resort Y switched the auto hunting off and it is not back on yet
    while not stop.is_set():
        try:
            time.sleep(0.12)                                  # fast polling: only the cheap red-bar check runs every cycle
            if time.time() - pick_t > 60:
                base_pct = random.randint(lo_p, hi_p); pick_t = time.time()
            pct = min(90, base_pct + int(AH.get("heal_bump", 0))) / 100.0       # raised after repeated deaths
            if time.time() - last < 1.5 or RETURNED.is_set() or time.time() < GUARD_QUIET_UNTIL[0]:
                continue
            f = hp_fast(win)                                  # small capture of the HP bar only
            if f is None or f <= DEAD_HP:
                continue
            if f < pct:
                img = shot(win)                               # HP is low: full picture, the HUD must be visible
                if not hud_present(img):
                    continue
            if f >= pct:
                fails = 0
                if hunt_off:                                  # HP is fine again but the return never started: hunt again
                    log("HP %d%% again -> auto hunting back on" % int(f * 100))
                    autohunt.start(win, log)
                    hunt_off = False
                    last = time.time()
                continue
            if fails >= 1 and not hunt_off:
                log("the click and F5 did not start the return (auto hunting may cancel it) -> stopping the auto hunting (Y) first")
                pyautogui.press("y")
                hunt_off = True
                time.sleep(0.4)
            from fav_cleanup import click_n
            log("HP %d%% -> clicking the return scroll slot %d times" % (int(f * 100), CLICKS))
            for _ in range(CLICKS):                                     # mouse clicks first (F5 was not reliable)
                click_n(win, SCROLL_SLOT[0], SCROLL_SLOT[1], 0.12)
            last = time.time()
            went = False
            for step in range(2):
                t0 = time.time()
                while time.time() - t0 < 18 and not stop.is_set():     # the cast + loading takes about 14 s: do not interrupt it
                    time.sleep(0.25)
                    if not hud_present(shot(win)):
                        went = True
                        break
                if went or stop.is_set() or step == 1:
                    break
                log("the click did not start the return -> pressing F5 once")
                pyautogui.press("f5")
            if went:
                fails = 0
                hunt_off = False                              # the town resets it; the hunting loop starts it again
                RETURNED.set()
            else:
                fails += 1
                log("return did not start within 20 s (%d in a row; stunned / blocked?) -> trying again" % fails)
                last = time.time() - 2.0
        except BaseException as e:             # also the Delete-key stop exception: the guard just ends
            if isinstance(e, Exception):
                log("heal guard: %s" % e)
                time.sleep(2)
                continue
            return


def run(cfg, grounds, minutes, round_minutes):
    stop = threading.Event()
    CFG.clear()
    CFG.update(cfg)
    win0 = find_game_window()
    if win0 is not None and cfg.get("heal_on", True):
        threading.Thread(target=heal_guard, args=(win0, cfg, stop), daemon=True, name="job-heal").start()
    try:
        return _run_inner(cfg, grounds, minutes, round_minutes)
    finally:
        stop.set()


def _run_inner(cfg, grounds, minutes, round_minutes):
    """grounds = list of numbers, or ['plan'] = build the plan from the collection screen (filter + incomplete tab)."""
    import importlib
    import collect_plan as CP
    importlib.reload(GN)
    importlib.reload(CP)
    win = find_game_window()
    if win is None:
        log("game window not found")
        return
    state = load_state()
    use_plan = (len(grounds) == 1 and str(grounds[0]).lower() in ("plan", "p", "0"))
    passes = 0
    while True:
        if use_plan:
            plan = None                      # always look at the top row fresh (cheap)
            age = None
            try:
                age = time.time() - time.mktime(time.strptime(plan["built"], "%Y-%m-%d %H:%M:%S"))
            except Exception:
                pass
            if plan and plan.get("grounds") and plan.get("slots") and age is not None and age < 3 * 3600:
                log("using the saved plan (built %d min ago)" % (age / 60))
            else:
                plan = None
                for attempt in range(4):               # opening the collection can fail once (a pop-up, a slow screen): try again
                    try:
                        CP.open_collection(win)
                        plan = CP.build(win, FRONT_ROWS)
                        break
                    except CP.NotInCollection as e:
                        log("collection not open (attempt %d of 4): %s" % (attempt + 1, e))
                        close_windows(win)
                        time.sleep(3)
                    finally:
                        if not CP.on_field(shot(win)):
                            CP.close_collection(win)
                if plan is None:
                    log("STOPPED: the collection screen could not be opened after 4 tries")
                    return
            if plan.get("slots"):
                gl = []                  # top favorite row first, left to right: finish one row before the next row
                for sl in plan["slots"]:
                    if not sl.get("done") and int(sl["g"]) not in gl:
                        gl.append(int(sl["g"]))
            else:
                gl = sorted(int(k) for k in plan["grounds"])
            if not gl:
                log("plan is empty: nothing left to collect on grounds <= %d" % CP.MAX_MAP)
                return
        else:
            gl = [int(x) for x in grounds]
        gl = [g for g in gl if g not in state["too_hard"]]
        if not gl:
            log("every ground in the plan was too hard for this character")
            return
        log("pass %d, grounds: %s" % (passes + 1, gl))
        for g in gl:
            v = hunt_ground(win, g, minutes, round_minutes, cfg, state)
            if handle(v, g, win, state):
                return
            if LAST_REM == {}:
                log("every planned slot is registered -> checking the favorites again (new plan)")
                break
        passes += 1
        if not use_plan and len(gl) == 1 and False:
            return


def hunt_only(cfg):
    """Hunting WITHOUT collecting: walk to one of the chosen grounds, keep auto hunting on, dismantle the bag when it gets heavy
    (or every few minutes), and stay protected (HP guard, death -> revive + restore + shop, the other character)."""
    import importlib
    import random
    import round_runner as RR
    import weight as WT
    import autohunt
    WT = importlib.reload(WT)
    stop = threading.Event()
    CFG.clear()
    CFG.update(cfg)
    win = find_game_window()
    if win is None:
        log("game window not found")
        return "fail"
    try:
        import revive
        if cfg.get("quest_mode"):
            # the quest list hides the character panel: F9 shows it, the character in front NOW becomes the "main" one when the
            # user pressed the start button (not after an automatic restart), F6 brings the quest list back
            show_companion(win)
            if cfg.get("main_fixed") and os.path.exists(revive.MAIN_FILE):
                log("quest mode: main character is FIXED (checkbox) -> bringing it in front if needed")
                revive.ensure_main(win, log, lambda im: True)
            elif cfg.get("fresh_start"):
                revive.learn_main(win, log, force=True)
                log("quest mode: the character in front at start is the one to keep (main or sub)")
            else:
                revive.learn_main(win, log)
            show_quest(win)
        else:
            if cfg.get("main_fixed") and os.path.exists(revive.MAIN_FILE):
                log("main character is FIXED (checkbox) -> bringing it in front if needed")
                revive.ensure_main(win, log, hud_present)
            elif cfg.get("fresh_start"):           # the user pressed the start button: the character in front NOW is the one to keep (main or sub)
                revive.learn_main(win, log, force=True)
                log("the character in front at start is the one to keep (main or sub) -> no switching dance at start")
            else:
                revive.learn_main(win, log)      # first time only: remember how the MAIN character looks
                revive.ensure_main(win, log, hud_present)
    except Exception as e:
        log("main character check failed: %s" % e)
    if cfg.get("heal_on", True):
        threading.Thread(target=heal_guard, args=(win, cfg, stop), daemon=True, name="job-heal").start()
    gs = [int(x) for x in cfg.get("return_grounds", []) if str(x).isdigit() and 1 <= int(x) <= 60]
    if not gs:
        gs = [39]
        log("hunt only: no ground number entered -> using ground 39 (cursed mountains)")
    lo_m = float(cfg.get("hunt_min_min", 3))
    hi_m = max(lo_m, float(cfg.get("hunt_min_max", 5)))
    interval = random.uniform(lo_m, hi_m) * 60
    fcfg = dict(cfg)
    fcfg["enhance"] = False
    fcfg["dismantle"] = True
    fcfg["dismantle_leftovers"] = True
    if cfg.get("collect_here"):          # hunt where the character stands AND register / enhance the Unengraved + Engraved tabs each round
        fcfg["enhance"] = True
        fcfg["favorites_only"] = False
        log("hunt here + collect: each round also works the Unengraved and Engraved tabs (not only the favorites)")
    fcfg["reopen_after"] = True          # multi-dismantle -> open unidentified white/green equipment -> dismantle once more
    try:
        import ground_nav as _gn
        _d = getattr(_gn, "DIR", "?")
        log("diag: ground_nav=%s rows=%s files=%s" % (getattr(_gn, "__file__", "?"), _d,
                                                    len(os.listdir(_d)) if os.path.isdir(_d) else "no folder"))
    except Exception as _e:
        log("diag failed: %r" % (_e,))
    log("=== HUNT ONLY (no collecting): grounds %s, dismantle when the bag is heavy or every %g..%g min (random) ===" % (gs, lo_m, hi_m))
    AH["retry_ground"] = True                      # watch(): report 'stuck' when the Nine stays the same for 5 minutes
    AH["still"] = 0
    tour = [int(x) for x in (cfg.get("tour") or [])] if cfg.get("tour_on") else []
    t_lo = float(cfg.get("tour_min_lo", cfg.get("tour_min", 15)))
    t_hi = max(t_lo, float(cfg.get("tour_min_hi", t_lo)))
    stay = random.uniform(t_lo, t_hi) * 60            # drawn again for every ground
    t_idx = 0
    if cfg.get("tour_on"):
        if not tour:
            log("tour: no ground range entered -> not started")
            stop.set()
            return "fail"
        gs = list(tour)
        log("=== TOUR: grounds %s in this order, %g..%g min each at random (hunting + collecting Unengraved/Engraved, up to +%s, %s item(s) per try) ===" % (tour, t_lo, t_hi, cfg.get("max_enhance_level"), cfg.get("bulk_items")))
    try:
        g = tour[0] if tour else random.choice(gs)
        if cfg.get("quest_mode"):
            log("=== QUEST HUNT: after every HP return / 5 min without change the first quest line is clicked again ===")
        if cfg.get("start_here"):
            log("hunt only: starting right here (no walking first)")
            if cfg.get("quest_mode"):
                log("hunt only: quest mode -> Y is not pressed (it would end the quest's auto progress)")
                skip_y = True
            elif hunting_by_nine(win):
                log("hunt only: the Nine is changing -> auto hunting already runs, Y is not pressed")
                skip_y = True
            else:
                log("hunt only: the Nine does not change -> checking auto hunting with Y")
                skip_y = False
        else:
            skip_y = False
            fails_go = 0
            while not GN.goto(win, g):
                log("hunt only: could not go to ground %d -> retrying in 30 s" % g)
                sleep_checked(30)
                fails_go += 1
                if tour:
                    if fails_go >= 2:                       # this ground cannot be reached: skip it
                        t_idx = (t_idx + 1) % len(tour)
                        g = tour[t_idx]
                        fails_go = 0
                else:
                    g = random.choice(gs)
        if not skip_y:
            autohunt.start(win, log)
        if cfg.get("quest_mode") and cfg.get("fresh_start"):
            try:
                if not start_return(win):
                    click_quest(win)
            except Exception as e:
                log("quest mode: start return failed: %s" % e)
        elif cfg.get("quest_mode"):
            try:
                if not hunting_by_nine(win):
                    log("quest mode: restarted and the Nine does not change -> clicking the quest line (a character switch clears it)")
                    click_quest(win)
            except Exception as e:
                log("quest mode: restart check failed: %s" % e)
        last_round = time.time()
        ground_start = time.time()
        while True:
            try:
                v = watch(win, 120, g)
                if v == "returned":
                    g = after_return(win, cfg) or (tour[t_idx] if tour else random.choice(gs))
                    if cfg.get("quest_mode"):
                        sleep_checked(2)
                        if AH.pop("start_cycle", False):
                            try:
                                log("quest mode: bag work in town before going back to the quest")
                                GUARD_QUIET_UNTIL[0] = time.time() + 240
                                RR.run_round(win, fcfg)
                            except Exception as e:
                                log("quest mode: bag work failed: %s" % e)
                            close_windows(win)
                        click_quest(win)
                        GUARD_QUIET_UNTIL[0] = time.time() + 20
                    elif GN.goto(win, g):
                        autohunt.start(win, log)
                    last_round = time.time()
                    continue
            except Exception as e:                    # one failed step must not end the whole hunting job
                import traceback
                log("hunt only: error %r -> continuing in 5 s | %s" % (e, traceback.format_exc().strip().splitlines()[-3:]))
                RETURNED.clear()
                sleep_checked(5)
                continue
            if v == "dead":
                real_dead = True
                try:
                    import revive as _rv
                    real_dead = bool(_rv.dead_screen(shot(win)))
                except Exception:
                    real_dead = True
                if real_dead:
                    AH["false_dead_n"] = 0
                    log("hunt only: dead -> the death screen handler takes over")
                    sleep_checked(5)
                    continue
                # no death screen: the HP bar reading is wrong (a quest-complete / level-up popup darkens it): do not loop here,
                # go on with the normal checks below (dismantle round closes the popup); say it once per 30 minutes
                AH["false_dead_n"] = AH.get("false_dead_n", 0) + 1
                if time.time() - AH.get("false_dead_hunt_log", 0) > 1800:
                    AH["false_dead_hunt_log"] = time.time()
                    log("hunt only: HP bar reads empty but there is no death screen (popup over the HP bar?) -> not treating it as dead (%d in a row)" % AH["false_dead_n"])
                if AH["false_dead_n"] >= 3:
                    AH["false_dead_n"] = 0
                    close_windows(win)
            if v == "stuck":
                log("hunt only: the Nine did not change for 5 minutes -> going back to ground %d and hunting again" % g)
                close_windows(win)
                if cfg.get("quest_mode"):
                    click_quest(win)
                elif GN.goto(win, g):
                    autohunt.start(win, log)
                    ground_start = max(ground_start, time.time() - 60)
                else:
                    log("hunt only: could not walk back to ground %d (will try again in 5 minutes)" % g)
                continue
            if tour and time.time() - ground_start >= stay:
                log("tour: %g min at ground %d are over -> one collecting round, then the next ground" % (stay / 60, g))
                if RR.run_round(win, fcfg) == "stop":
                    return "stop"
                close_windows(win)
                last_round = time.time()
                for _ in range(len(tour)):
                    t_idx = (t_idx + 1) % len(tour)
                    if t_idx == 0:
                        log("tour: one full lap done -> starting again from ground %d" % tour[0])
                    if GN.goto(win, tour[t_idx]):
                        g = tour[t_idx]
                        autohunt.start(win, log)
                        ground_start = time.time()
                        stay = random.uniform(t_lo, t_hi) * 60
                        log("tour: ground %d -> staying %.0f min" % (g, stay / 60))
                        break
                    log("tour: could not go to ground %d -> skipping it" % tour[t_idx])
                else:
                    log("tour: no ground could be reached -> trying again in 60 s")
                    sleep_checked(60)
                    ground_start = time.time() - stay
                continue
            try:
                w = WT.weight_now(win)
            except Exception:
                w = None
            heavy = (w is not None and w >= WEIGHT_LIMIT) or bool(getattr(WT, "LAST_FULL", False))
            if heavy and time.time() - last_round < 600 and not (w is not None and w >= 80):
                heavy = False          # a round just ran: the weight is items that cannot be dismantled -> do not repeat every 3 min (HP drops during a round)
            if heavy or time.time() - last_round >= interval:
                log("hunt only: dismantle round (%s)" % ("weight" if heavy else "interval"))
                if RR.run_round(win, fcfg) == "stop":
                    return "stop"
                last_round = time.time()
                interval = random.uniform(lo_m, hi_m) * 60
                close_windows(win)
    finally:
        stop.set()


def main(mode="hp", arg=None, cfg=None):
    win = find_game_window()
    if win is None:
        log("game window not found")
        return
    focus_game(win)
    try:
        import revive
        revive.learn_main(win, log)
    except Exception as e:
        log('main character learn failed: %s' % e)
    win = find_game_window() or win
    if mode == "hp":
        for _ in range(5):
            f = hp_fraction(shot(win))
            log("HP bar: %s" % ("not visible" if f is None else "%.0f%%" % (f * 100)))
            time.sleep(1)
    elif mode == "run":
        grounds, minutes, rmin = arg
        run(cfg, grounds, minutes, rmin)
    elif mode == "hunt":
        hunt_only(cfg)
