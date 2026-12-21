import base64
import time
import cv2
import numpy as np
import pyautogui
from bot import find_game_window, capture_window

# dismantle_once.py (v2) - ONE multi-dismantle. Buttons are found by their PICTURE (never by a guessed position),
# and the program REFUSES to press "Dismantle" unless the Auto-register settings are exactly:
#   Normal + Advanced checked | Rare, Epic, Legendary unchecked | "collection-registrable items" UNCHECKED.
# You press Enter before every click. Emergency stop: move the mouse to the top-left corner of the screen.

TPL = {
    "MULTI": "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",
    "AUTO": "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",
    "DIS": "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",
    "ROW": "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",
}
SCALES = [0.75, 0.8, 0.85, 0.9, 0.95, 1.0, 1.05, 1.1, 1.15, 1.2, 1.3, 1.4]
X_OFFSET_FROM_DIS = 79          # the "X" button is this many pixels right of the "Dismantle" button (at scale 1)
# checkbox centers relative to the settings-row text "collection registrable ..." (left edge, center y), at scale 1
BOXES = {
    "Normal": (-12, -124, True), "Advanced": (46, -124, True),
    "Rare": (104, -124, False), "Epic": (163, -124, False), "Legendary": (-13, -90, False),
    "Collection-registrable": (-13, 0, False),
}


def tpl(name):
    data = np.frombuffer(base64.b64decode(TPL[name]), dtype=np.uint8)
    return cv2.imdecode(data, cv2.IMREAD_COLOR)


def find(img, name, region, min_score=0.72):
    """Search a template (several sizes) inside a region (fractions x0,y0,x1,y1). Returns dict or None."""
    H, W = img.shape[:2]
    x0, y0, x1, y1 = int(region[0] * W), int(region[1] * H), int(region[2] * W), int(region[3] * H)
    sub = img[y0:y1, x0:x1]
    base = tpl(name)
    best = None
    for s in SCALES:
        t = cv2.resize(base, None, fx=s, fy=s, interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)
        if t.shape[0] >= sub.shape[0] or t.shape[1] >= sub.shape[1]:
            continue
        res = cv2.matchTemplate(sub, t, cv2.TM_CCOEFF_NORMED)
        _, score, _, loc = cv2.minMaxLoc(res)
        if best is None or score > best["score"]:
            best = {"score": float(score), "scale": s, "x": x0 + loc[0], "y": y0 + loc[1],
                    "cx": x0 + loc[0] + t.shape[1] // 2, "cy": y0 + loc[1] + t.shape[0] // 2,
                    "w": t.shape[1], "h": t.shape[0]}
    if best and best["score"] >= min_score:
        return best
    return None


BOTTOM = (0.55, 0.68, 1.0, 0.92)
DIALOG = (0.25, 0.15, 0.80, 0.80)


def check_settings(img):
    """Returns (ok, text). Reads the checkboxes of the Auto-register settings window."""
    row = find(img, "ROW", DIALOG, 0.70)
    if row is None:
        return False, "The Auto-register settings window was not found on the screen."
    s = row["scale"]
    a = img.astype(int)
    bad = []
    lines = []
    for name, (dx, dy, want) in BOXES.items():
        cx = int(row["x"] + dx * s)
        cy = int(row["cy"] + dy * s)
        h = max(4, int(7 * s))
        r = a[cy - h: cy + h, cx - h: cx + h]
        gold = int(((r[:, :, 2] > 140) & (r[:, :, 2] - r[:, :, 0] > 45)).sum())   # gold tick; 0 when unchecked
        checked = gold >= 4
        lines.append("   %-24s %s" % (name, "checked" if checked else "unchecked"))
        if checked != want:
            bad.append(name)
    return (not bad), "\n".join(lines) + ("\n   WRONG: " + ", ".join(bad) if bad else "")


def pos(win, x, y):
    return win.left + int(x), win.top + int(y)


def focus_game(win):
    """After you press Enter in the black window, the game has lost the keyboard focus. Give it back."""
    try:
        win.activate()
    except Exception:
        pass
    time.sleep(0.4)


def real_click(win, x, y):
    """Click like a person: focus the game, MOVE the mouse onto the button (the game only notices a button
    after a mouse move), wait a moment, then click."""
    focus_game(win)
    pyautogui.moveTo(x - 6, y - 3)
    pyautogui.moveTo(x, y, duration=0.25)
    time.sleep(0.4)
    pyautogui.click()


def click_found(win, found, text):
    x, y = pos(win, found["cx"], found["cy"])
    pyautogui.moveTo(x, y, duration=0.4)
    input(">> %s\n   The mouse is on the button. Enter = click, Ctrl+C = cancel " % text)
    real_click(win, x, y)
    time.sleep(1.2)


def shot(win, name):
    img = capture_window(win)
    cv2.imwrite(name, img)
    return img


def dimmed(before, after):
    a = cv2.cvtColor(before, cv2.COLOR_BGR2GRAY).mean()
    b = cv2.cvtColor(after, cv2.COLOR_BGR2GRAY).mean()
    return b < a * 0.7


def ensure_bag(win):
    """Make sure the bag is open (multi button or multi-mode bar visible). Presses I at most twice."""
    for attempt in range(3):
        img = shot(win, "dis_0_bag.png")
        if find(img, "AUTO", BOTTOM) or find(img, "MULTI", BOTTOM):
            return img
        if attempt == 2:
            return None
        focus_game(win)
        pyautogui.press("i")        # opens the bag (or closes it if it was open in an unknown state)
        time.sleep(1.4)
    return None


def main():
    win = find_game_window()
    if win is None:
        print("Game window not found.")
        return
    try:
        win.activate()
    except Exception:
        pass
    time.sleep(0.5)

    img = ensure_bag(win)
    if img is None:
        print("The bag could not be opened/recognized. Saved dis_0_bag.png. Stopping, nothing was clicked.")
        return

    auto = find(img, "AUTO", BOTTOM)
    if auto is None:
        multi = find(img, "MULTI", BOTTOM)
        if multi is None:
            print("Could not find the 'Multi dismantle' button. Saved dis_0_bag.png. Stopping, nothing was clicked.")
            return
        click_found(win, multi, "Click 'Multi dismantle'")
        img = shot(win, "dis_1_multi.png")
        auto = find(img, "AUTO", BOTTOM)
        if auto is None:
            print("Multi mode did not open (no 'Auto register' button). Saved dis_1_multi.png. Stopping.")
            return
    else:
        print("The bag is already in multi mode.")

    click_found(win, auto, "Click 'Auto register'")
    img = shot(win, "dis_2_auto.png")
    ok, text = check_settings(img)
    print("Settings window:\n" + text)
    if not ok:
        print("\nSTOP: the settings are not what they should be. Nothing was dismantled.")
        print("Set them in the game: Normal + Advanced only, 'collection registrable items' UNCHECKED.")
        print("Then run this program again (multi mode may stay open; that is fine).")
        return

    dis = find(img, "DIS", BOTTOM)
    auto_again = find(img, "AUTO", BOTTOM)
    if dis is None or auto_again is None:
        print("Could not find the 'Dismantle' button next to 'Auto register'. Stopping.")
        return
    print("\nSettings are correct. Look at the bag: the marked items ('Dismantle' label) will be destroyed.")
    before = img
    click_found(win, dis, "Click 'Dismantle'  (THIS DESTROYS THE MARKED ITEMS)")
    img = shot(win, "dis_3_dismantle.png")
    if not dimmed(before, img):
        print("No confirm window yet (the first click may only have closed the settings window).")
        dis = find(img, "DIS", BOTTOM)
        if dis is None:
            print("Could not find the Dismantle button again. Stopping.")
            return
        click_found(win, dis, "Click 'Dismantle' once more")
        img = shot(win, "dis_3b_dismantle.png")
        if not dimmed(before, img):
            print("Still no confirm window. Stopping so that nothing unexpected happens.")
            return
    input(">> A confirm window is open. Enter = press SPACE to confirm ")
    focus_game(win)
    pyautogui.press("space")
    time.sleep(2.0)
    shot(win, "dis_4_reward.png")
    input(">> The reward screen should be visible. Enter = click the middle of the window to close it ")
    real_click(win, win.left + win.width // 2, win.top + win.height // 2)
    time.sleep(1.0)
    img = shot(win, "dis_5_after.png")
    dis = find(img, "DIS", BOTTOM)
    if dis is not None:
        x = dis["cx"] + X_OFFSET_FROM_DIS * dis["scale"]
        px, py = pos(win, x, dis["cy"])
        pyautogui.moveTo(px, py, duration=0.4)
        input(">> The mouse is on the X button (leaves multi mode). Enter = click ")
        real_click(win, px, py)
        time.sleep(1.0)
        shot(win, "dis_6_end.png")
    print("DONE.")


if __name__ == "__main__":
    main()
