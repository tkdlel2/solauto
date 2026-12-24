import time
import pyautogui
from fav_cleanup import shot
import town_shop as TS

# autohunt.py - is the game's auto hunting running?  The top-left HUD shows "자동 사냥 중" under the name while it runs.
# Y toggles it, so Y is pressed only after the text was missing in two looks and never more than once per check.


def running(win):
    return TS.find(shot(win), "auto_on.png", 0.75) is not None


def ensure(win, log, hud_ok=True):
    """True when auto hunting is on (after pressing Y once if it was off)."""
    if not hud_ok:
        return False
    if running(win):
        return True
    time.sleep(1.5)
    if running(win):
        return True
    pyautogui.press("y")
    log("auto hunting was off -> pressed Y")
    for _ in range(3):
        time.sleep(1.5)
        if running(win):
            log("auto hunting is on")
            return True
    log("auto hunting: could not confirm after Y")
    return False
