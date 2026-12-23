import time
import cv2
import numpy as np
import pyautogui
from bot import find_game_window, capture_window
from register_all import (open_tab, find_list_dots, register_button_ready, scale,
                          window_shape_ok, dialog_open)
from nav_test import (collection_is_open, find_collection_icon, click_at, MENU_BTN, REF_W)

# enhance_once.py - handles ONE red-dot slot of the Unengraved tab (then the Engraved tab if the first has none).
#   - "Register" is ready  -> registers it.
#   - otherwise "Enhance" is ready -> goes to the enhance screen, checks the target number (must be 1..5),
#     loads same-type items with "Auto register", then presses Enhance.
# STEP_MODE = True: before every risky click the program waits for you to press Enter.
# Emergency stop: move the mouse to the top-left corner of the screen.

STEP_MODE = True
MAX_LEVEL = 5

SEL_X = [505 / 1270, 535 / 1270, 565 / 1270, 596 / 1270, 626 / 1270, 656 / 1270, 686 / 1270, 716 / 1270, 746 / 1270]
SEL_Y = 583 / 717
ENH_BTN = (569 / 1270, 666 / 717)      # "Enhance" button on the enhance screen
AUTO_BTN = (746 / 1270, 666 / 717)     # "Auto register" on the enhance screen
COL_ENH_BTN = (1088 / 1275, 665 / 717) # "Enhance" button on the collection screen


def fx(win, f):
    return int(round(f * win.width))


def fy(win, f):
    return int(round(f * win.height))


def band_bright(img, win, frac, half_w, half_h):
    x, y = fx(win, frac[0]), fy(win, frac[1])
    s = win.width / REF_W
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    reg = gray[y - int(half_h * s): y + int(half_h * s), x - int(half_w * s): x + int(half_w * s)]
    return float(np.percentile(reg, 99))


def collection_enhance_ready(img, win):
    return band_bright(img, win, COL_ENH_BTN, 50, 12) > 130


def enhance_button_ready(img, win):
    return band_bright(img, win, ENH_BTN, 100, 14) > 175


def selected_number(img, win):
    """Which of the boxes 1..9 is lit? The selected box is clearly the brightest one (gold in the safe zone,
    bright red above it). Returns (number, strength) or (None, strength)."""
    s = win.width / REF_W
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    vals = []
    for f in SEL_X:
        x, y = fx(win, f), fy(win, SEL_Y)
        vals.append(float(gray[y - int(8 * s): y + int(8 * s), x - int(10 * s): x + int(10 * s)].mean()))
    best = int(np.argmax(vals))
    second = sorted(vals)[-2]
    strength = vals[best] - second
    ok = strength >= 25
    return (best + 1 if ok else None), strength


def enhance_screen_open(img, win):
    n, _ = selected_number(img, win)
    return n is not None and band_bright(img, win, ENH_BTN, 100, 14) > 100


def wait_for(cond, seconds=5.0):
    end = time.time() + seconds
    while time.time() < end:
        time.sleep(0.4)
        img = capture_window(win_global)
        if cond(img):
            return img
    return None


def ask(text):
    if STEP_MODE:
        input("  >> " + text + "  (Enter = go, Ctrl+C = cancel) ")


def press_at(win, frac, pause=0.8):
    click_at(win, fx(win, frac[0]), fy(win, frac[1]))
    time.sleep(pause)


def open_collection(win):
    """Open the collection from the main menu. The menu button TOGGLES the menu, so look for the collection icon
    first (menu already open?) and only then press the button; retry a few times so that a menu that was
    open (and got closed by our click) is opened again."""
    if collection_is_open(win):
        return True
    s = win.width / REF_W
    found = False
    for _try in range(5):
        if _try:
            time.sleep(1.5)
        x, y, score = find_collection_icon(capture_window(win), win)
        if score < 0.70:
            click_at(win, int(win.width - MENU_BTN[0] * s), int(MENU_BTN[1] * s))
            for _ in range(6):
                time.sleep(0.5)
                x, y, score = find_collection_icon(capture_window(win), win)
                if score >= 0.70:
                    break
        if score >= 0.70:
            click_at(win, x, y)
            found = True
            break
    if not found:
        cv2.imwrite("debug_menu.png", capture_window(win))
        print("Menu/collection icon not found. Saved debug_menu.png")
        return False
    for _ in range(10):
        time.sleep(0.5)
        if collection_is_open(win):
            return True
    return False


def work_one_tab(win, tab_index, name):
    if not open_tab(win, tab_index):
        print(name, ": could not open the tab.")
        return "fail"
    time.sleep(0.8)
    img = capture_window(win)
    dots = find_list_dots(img, win)
    print(name, ": red dots on screen:", len(dots))
    if not dots:
        return "none"
    s = scale(win)
    x, y = dots[0]
    start = img
    click_at(win, x + int(-17 * s), y + int(18 * s))
    time.sleep(0.9)
    img = capture_window(win)
    if dialog_open(start, img):
        print("A pop-up is open. Stopping.")
        return "fail"

    if register_button_ready(img, win):
        print(name, ": Register is ready.")
        ask("Press Register now?")
        from register_all import REG_X, REG_Y, px_x, px_y
        click_at(win, px_x(win, REG_X), px_y(win, REG_Y))
        time.sleep(1.2)
        print("Registered one item.")
        return "registered"

    if not collection_enhance_ready(img, win):
        print(name, ": neither Register nor Enhance is available for this slot. Left alone.")
        cv2.imwrite("debug_slot.png", img)
        return "skipped"

    print(name, ": Enhance is available. Going to the enhance screen.")
    ask("Press Enhance (collection screen)?")
    press_at(win, COL_ENH_BTN, 0.5)
    img = wait_for(lambda im: enhance_screen_open(im, win), 6)
    if img is None:
        cv2.imwrite("debug_enhance_screen.png", capture_window(win))
        print("The enhance screen was not recognized. Saved debug_enhance_screen.png. Pressing ESC and stopping.")
        pyautogui.press("esc")
        return "fail"
    number, strength = selected_number(img, win)
    print("Enhance screen is open. Selected target:", number, "(strength %.0f)" % strength)
    cv2.imwrite("enhance_screen_before.png", img)
    if number is None or number > MAX_LEVEL:
        print("Target is above", MAX_LEVEL, "- not enhancing. Going back with ESC.")
        pyautogui.press("esc")
        time.sleep(1)
        return "skipped"
    if not enhance_button_ready(img, win):
        print("The Enhance button is greyed out (not enough scrolls or gold?). Going back with ESC.")
        pyautogui.press("esc")
        time.sleep(1)
        return "need_scrolls"

    ask("Press Auto register (loads same-type items)?")
    press_at(win, AUTO_BTN, 1.0)
    img = capture_window(win)
    cv2.imwrite("enhance_screen_after_auto.png", img)
    number2, _ = selected_number(img, win)
    print("After Auto register the target is:", number2)
    if number2 is None or number2 > MAX_LEVEL:
        print("Unexpected target. Going back with ESC without enhancing.")
        pyautogui.press("esc")
        return "skipped"
    if not enhance_button_ready(img, win):
        print("Enhance became greyed out. Going back with ESC.")
        pyautogui.press("esc")
        return "need_scrolls"

    ask("Press ENHANCE now? (uses scrolls and gold, the item may be destroyed)")
    press_at(win, ENH_BTN, 2.5)
    cv2.imwrite("enhance_screen_result.png", capture_window(win))
    print("Pressed Enhance. Saved enhance_screen_result.png")
    ask("Go back to the collection screen with ESC?")
    pyautogui.press("esc")
    time.sleep(1.2)
    return "enhanced"


def main():
    global win_global
    win = find_game_window()
    if win is None:
        print("Game window not found.")
        return
    win_global = win
    try:
        win.activate()
    except Exception:
        pass
    time.sleep(0.5)
    if not window_shape_ok(win):
        print("Unexpected window shape. Stop.")
        return
    if not open_collection(win):
        print("Could not open the Collection screen.")
        return
    for index, name in ((1, "Unengraved tab"), (2, "Engraved tab")):
        result = work_one_tab(win, index, name)
        print("Result:", result)
        if result not in ("none", "skipped"):
            break
    print("FINISHED (one slot only).")


if __name__ == "__main__":
    main()
