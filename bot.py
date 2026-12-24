import time
import cv2
import numpy as np
import pyautogui
import cvfix  # noqa: F401  (pictures in folders with non-English names)
import keyfocus  # noqa: F401  (key presses always go to the game window)
import pygetwindow as gw

pyautogui.FAILSAFE = True   # move the mouse to the top-left corner of the screen to stop
pyautogui.PAUSE = 0.3       # short pause after every mouse action

SLOT_OFFSET = (-22, 22)     # from the red dot to the center of the item slot


def find_game_window():
    wins = [w for w in gw.getAllWindows() if w.title.strip().startswith("SOL: enchant")]
    if not wins:
        return None
    return wins[0]


_ALIGN_FILE = "game_size.json"


def align_game(win):
    """While the program works: game window to the top-left corner at its usual size (the first size seen is remembered)."""
    import json as _j
    try:
        if getattr(win, "isMinimized", False) or win.left < -1000 or win.width < 400 or win.height < 300:
            return False
        try:
            with open(_ALIGN_FILE, "r", encoding="utf-8") as f:
                d = _j.load(f)
            w, h = int(d["w"]), int(d["h"])
        except Exception:
            w, h = int(win.width), int(win.height)
            try:
                with open(_ALIGN_FILE, "w", encoding="utf-8") as f:
                    _j.dump({"w": w, "h": h}, f)
            except Exception:
                pass
        moved = False
        if abs(win.width - w) > 4 or abs(win.height - h) > 4:
            win.resizeTo(w, h)
            moved = True
        if abs(win.left) > 2 or abs(win.top) > 2:
            win.moveTo(0, 0)
            moved = True
        if moved:
            import time as _t
            _t.sleep(0.6)
        return moved
    except Exception:
        return False


def focus_game(win):
    """Bring the game window to the front (restore if minimized) so clicks and keys reach it."""
    import time as _t
    try:
        if getattr(win, "isMinimized", False):
            win.restore()
            _t.sleep(0.5)
    except Exception:
        pass
    try:
        win.activate()
    except Exception:
        pass
    _t.sleep(0.4)
    align_game(win)
    try:   # fallback: a click on the title bar always brings it forward (safe spot)
        pyautogui.click(win.left + win.width // 2, win.top + 10)
    except Exception:
        pass
    _t.sleep(0.4)


def capture_window(win):
    shot = pyautogui.screenshot(region=(win.left, win.top, win.width, win.height))
    return cv2.cvtColor(np.array(shot), cv2.COLOR_RGB2BGR)


def find_red_dots(img):
    H, W = img.shape[:2]
    b = img[:, :, 0].astype(int)
    g = img[:, :, 1].astype(int)
    r = img[:, :, 2].astype(int)
    mask = ((r > 180) & (g < 70) & (b < 70)).astype(np.uint8)
    mask[:, : int(W * 0.65)] = 0
    mask[: int(H * 0.2), :] = 0
    mask[int(H * 0.85):, :] = 0

    n, labels, stats, centers = cv2.connectedComponentsWithStats(mask)
    dots = []
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        if 4 <= w <= 7 and 4 <= h <= 7 and area >= 15:
            dots.append((int(centers[i][0]), int(centers[i][1])))
    dots.sort(key=lambda d: (d[1] // 20, d[0]))   # top to bottom, left to right
    return dots


def main():
    print("Starting in 5 seconds... click the game window to bring it to front")
    time.sleep(5)

    win = find_game_window()
    if win is None:
        print("Game window not found. Is the game open and not minimized?")
        return

    img = capture_window(win)
    dots = find_red_dots(img)
    print("Red dots found:", len(dots))

    for (x, y) in dots:
        cx = win.left + x + SLOT_OFFSET[0]
        cy = win.top + y + SLOT_OFFSET[1]
        print("Moving mouse to item slot:", (cx, cy))
        pyautogui.moveTo(cx, cy, duration=0.5)
        time.sleep(1.5)

    print("Done")


if __name__ == "__main__":
    main()