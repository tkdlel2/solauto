import time
import pyautogui
from fav_cleanup import shot
import town_shop as TS

# autohunt.py - Y toggles the game's auto hunting.  When it is switched ON a banner (skull + zone + monster name) shows up
# under the Nine for a few seconds; when it is switched OFF nothing shows.  So after pressing Y we look for the banner:
# seen = hunting now ON; not seen = it was ON and is OFF now -> press Y once more.

REGION = (20, 200, 440, 860)       # y0, y1, x0, x1 in the normalized picture


def banner(img):
    y0, y1, x0, x1 = REGION
    return TS.find(img[y0:y1, x0:x1], "hunt_on.png", 0.85) is not None


def wait_banner(win, seconds=7.0):
    t0 = time.time()
    while time.time() - t0 < seconds:
        if banner(shot(win)):
            return True
        time.sleep(0.5)
    return False


def start(win, log):
    """Make sure auto hunting is ON (works whether it was on or off before). True when the ON banner was seen."""
    for _ in range(3):
        pyautogui.press("y")
        if wait_banner(win):
            log("auto hunting is ON (banner seen)")
            return True
        log("no ON banner after Y -> it was on and is off now, pressing Y again")
    log("auto hunting: could not confirm ON")
    return False
