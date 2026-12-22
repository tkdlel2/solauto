import time
import cv2
import numpy as np
import pyautogui
from bot import find_game_window, capture_window

pyautogui.FAILSAFE = True   # move the mouse to the top-left corner of the screen to stop
pyautogui.PAUSE = 0.1

DRY_RUN = True          # True = only look and save pictures, never press "register". Set to False to really register.
MAX_REGISTER = 20       # stop after this many registrations in total (raise it later)
WHEEL_NOTCH = 120       # one notch of the mouse wheel
MAX_NOTCHES = 15        # biggest scroll step

# ---------- layout (measured on two window sizes: 919x525 and 1280x720) ----------
REF_WIDTH = 919.0
TITLE_BAR = 30                                      # height of the window title bar (pixels)
TAB_X = [0.081, 0.1887, 0.2974, 0.4059, 0.5146]     # all, unengraved, engraved, etc, favorites
TAB_Y = 0.1195
REG_X, REG_Y = 0.933, 0.930                         # the "register" button
EXPECTED_RATIO = 0.54                               # (height - 37) / (width - 14) of the game window
TABS_TO_WORK = [("Unengraved tab", 1), ("Engraved tab", 2)]


def scale(win):
    return win.width / REF_WIDTH


def px_x(win, frac):
    return int(round(frac * win.width))


def px_y(win, frac):
    return int(round(TITLE_BAR + frac * (win.height - 37)))


def window_shape_ok(win):
    ratio = (win.height - 37) / (win.width - 14)
    return abs(ratio - EXPECTED_RATIO) < 0.04


# ---------- tabs ----------

def tab_brightness(img, win, index):
    s = scale(win)
    x, y = px_x(win, TAB_X[index]), px_y(win, TAB_Y)
    hw, hh = int(28 * s), int(8 * s)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    return float(np.percentile(gray[y - hh: y + hh, x - hw: x + hw], 95))


def tab_is_active(img, win, index):
    mine = tab_brightness(img, win, index)
    others = [tab_brightness(img, win, i) for i in range(len(TAB_X)) if i != index]
    return mine > 180 and mine > max(others) + 40


def open_tab(win, index):
    """Click the tab and wait (up to about 4 seconds, two tries) until it really is the open one."""
    for attempt in (1, 2):
        pyautogui.moveTo(win.left + px_x(win, TAB_X[index]), win.top + px_y(win, TAB_Y), duration=0.2)
        time.sleep(0.3)
        pyautogui.click()
        for _ in range(8):
            time.sleep(0.5)
            if tab_is_active(capture_window(win), win, index):
                return True
    img = capture_window(win)
    cv2.imwrite("debug_tab.png", img)
    values = [round(tab_brightness(img, win, i)) for i in range(len(TAB_X))]
    print("Tab brightness (all, unengraved, engraved, etc, favorites):", values)
    print("Saved debug_tab.png")
    return False


# ---------- finding things on the screen ----------

def list_area(img):
    H, W = img.shape[:2]
    return img[int(H * 0.20): int(H * 0.90), int(W * 0.02): int(W * 0.72)]


def same_picture(img_a, img_b):
    a = list_area(img_a).astype(np.int16)
    b = list_area(img_b).astype(np.int16)
    return np.abs(a - b).mean() < 1.5


def find_list_dots(img, win, y_max=0.82):
    """Red dots on collection slots (not the ones on the tabs)."""
    s = scale(win)
    H, W = img.shape[:2]
    b = img[:, :, 0].astype(int)
    g = img[:, :, 1].astype(int)
    r = img[:, :, 2].astype(int)
    mask = ((r > 180) & (g < 70) & (b < 70)).astype(np.uint8)
    mask[:, : int(W * 0.02)] = 0
    mask[:, int(W * 0.72):] = 0
    mask[: int(H * 0.20), :] = 0
    mask[int(H * y_max):, :] = 0

    lo, hi, area_min = max(3, int(3.5 * s)), int(8.5 * s), int(14 * s * s)
    n, labels, stats, centers = cv2.connectedComponentsWithStats(mask)
    dots = []
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        if lo <= w <= hi and lo <= h <= hi and area >= area_min:
            dots.append((int(centers[i][0]), int(centers[i][1])))
    dots.sort(key=lambda d: (d[1] // int(20 * s), d[0]))   # top to bottom, left to right
    return dots


def register_button_ready(img, win):
    """The register button is gold-brown when ready, dark gray when not."""
    s = scale(win)
    x, y = px_x(win, REG_X), px_y(win, REG_Y)
    hw, hh = int(25 * s), int(8 * s)
    region = img[y - hh: y + hh, x - hw: x + hw]
    b, g, r = region.reshape(-1, 3).mean(axis=0)
    return r > 70 and (r - b) > 15


def dialog_open(before, after):
    """A pop-up dims the whole screen. Detect a big drop in brightness."""
    a = cv2.cvtColor(list_area(before), cv2.COLOR_BGR2GRAY).mean()
    b = cv2.cvtColor(list_area(after), cv2.COLOR_BGR2GRAY).mean()
    return b < a * 0.7


def measure_shift(before, after):
    """How many pixels did the list move up? None if the two pictures do not overlap."""
    a = list_area(before)
    b = list_area(after)
    top = int(a.shape[0] * 0.62)
    band = a[top: top + int(a.shape[0] * 0.19)]
    if band.std() < 6:
        return None
    result = cv2.matchTemplate(b, band, cv2.TM_CCOEFF_NORMED)
    _, score, _, loc = cv2.minMaxLoc(result)
    if score < 0.85:
        return None
    return top - loc[1]


# ---------- scrolling ----------

def scroll_list(win, notches):
    """Negative = down, positive = up."""
    pyautogui.moveTo(win.left + int(win.width * 0.40), win.top + int(win.height * 0.55))
    pyautogui.scroll(notches * WHEEL_NOTCH)
    time.sleep(0.6)


def go_to_top(win):
    for _ in range(100):
        before = capture_window(win)
        scroll_list(win, 10)
        if same_picture(before, capture_window(win)):
            return


def calibrate(win):
    """Scroll 2 notches, measure how far the list moves per notch, then scroll back."""
    before = capture_window(win)
    scroll_list(win, -2)
    after = capture_window(win)
    scroll_list(win, 2)
    dy = measure_shift(before, after)
    if dy is None or dy <= 0:
        return None
    return dy / 2


def confirm_bottom(win):
    """Really the bottom? Try two small scrolls; if the picture never changes, it is the bottom."""
    for _ in range(2):
        before = capture_window(win)
        scroll_list(win, -1)
        time.sleep(0.4)
        if not same_picture(before, capture_window(win)):
            return False
    return True


# ---------- registering ----------

def try_register(win, dot):
    """Returns 'ok', 'skip' or 'dialog'."""
    s = scale(win)
    x, y = dot
    sx = win.left + x + int(-17 * s)
    sy = win.top + y + int(18 * s)
    start = capture_window(win)

    pyautogui.moveTo(sx, sy, duration=0.2)
    time.sleep(0.2)
    pyautogui.click()
    time.sleep(0.8)

    img = capture_window(win)
    if dialog_open(start, img):
        return "dialog"
    if not register_button_ready(img, win):
        return "skip"

    bx = win.left + px_x(win, REG_X)
    by = win.top + px_y(win, REG_Y)
    pyautogui.moveTo(bx, by, duration=0.2)
    time.sleep(0.2)
    pyautogui.click()
    time.sleep(1.2)

    if dialog_open(start, capture_window(win)):
        return "dialog"
    return "ok"


def is_skipped(dot, skipped, win):
    t = 3 * scale(win)
    return any(abs(dot[0] - s[0]) <= t and abs(dot[1] - s[1]) <= t for s in skipped)


def save_plan(img, win, dots, tab_index, number):
    """Dry run: save a picture with a green circle around every slot that would be tried."""
    out = img.copy()
    for (x, y) in dots:
        cv2.circle(out, (x, y), int(16 * scale(win)), (0, 255, 0), 2)
    name = "dryrun_tab%d_%02d.png" % (tab_index, number)
    cv2.imwrite(name, out)
    return name


def work_on_list(win, registered, tab_index):
    """Register everything on the current tab. Returns (registered, must_stop)."""
    go_to_top(win)
    area_h = list_area(capture_window(win)).shape[0]
    per_notch = calibrate(win)
    if per_notch:
        n = max(1, min(MAX_NOTCHES, int(0.5 * area_h / per_notch)))
    else:
        n = 1
    print("Scroll step (notches):", n)

    skipped = []
    planned = 0
    pictures = 0
    while True:
        img = capture_window(win)
        dots = [d for d in find_list_dots(img, win) if not is_skipped(d, skipped, win)]

        if dots and DRY_RUN:
            pictures += 1
            name = save_plan(img, win, dots, tab_index, pictures)
            planned += len(dots)
            print("Dry run: %d slot(s) would be tried here. Saved %s" % (len(dots), name))
            skipped.extend(dots)
            continue

        if dots:
            result = try_register(win, dots[0])
            if result == "dialog":
                print("An unexpected pop-up appeared. Stopping. Please close it yourself.")
                return registered, True
            if result == "ok":
                registered += 1
                print("Registered:", registered)
                if registered >= MAX_REGISTER:
                    print("Reached MAX_REGISTER. Stopping.")
                    return registered, True
            else:
                skipped.append(dots[0])
                print("Could not register this one, skipping it.")
            continue

        # nothing to do on this screen: scroll down.
        # If a red dot sits at the very bottom edge, scroll only one notch so it comes into full view.
        edge = len(find_list_dots(img, win, y_max=0.90)) - len(find_list_dots(img, win))
        step = 1 if edge > 0 else n
        skipped = []
        scroll_list(win, -step)
        after = capture_window(win)

        if same_picture(img, after):
            if not confirm_bottom(win):
                n = max(1, n // 2)
                print("The list did not move. New scroll step:", n)
                continue
            print("Reached the bottom of this tab.")
            if edge > 0:
                print("Note:", edge, "red dot(s) at the very bottom edge could not be brought into view.")
            if DRY_RUN:
                print("Dry run total for this tab:", planned)
            return registered, False

        if step > 1 and measure_shift(img, after) is None:
            # the list may have jumped over some entries: go back and use smaller steps
            scroll_list(win, step)
            n = max(1, n // 2)
            print("Scroll step was too big. New step:", n)


def main():
    print("Starting in 5 seconds... click the game window to bring it to front")
    time.sleep(5)

    win = find_game_window()
    if win is None:
        print("Game window not found.")
        return

    print("Window size:", win.width, "x", win.height, "| scale:", round(scale(win), 2))
    print("Mode:", "DRY RUN (nothing will be registered)" if DRY_RUN else "REAL (items will be registered)")
    if not window_shape_ok(win):
        print("The window shape is different from what this program expects. Stopping to be safe.")
        return

    registered = 0
    for name, index in TABS_TO_WORK:
        print("====", name)
        if not open_tab(win, index):
            print("Could not confirm that this tab is open. Stopping to be safe.")
            break
        registered, must_stop = work_on_list(win, registered, index)
        if must_stop:
            break

    print("Finished. Registered:", registered)


if __name__ == "__main__":
    main()


# ---------- the daily "collection registration confirm" pop-up ----------
# "수집 등록 확인 / 거래 가능한 아이템을 등록합니다. 진행하시겠습니까?  [ ] 게임 종료 전까지 다시 묻지 않음  [취소] [확인]"
# It shows up once a day. We tick the box ("do not ask again") and press Confirm.
_CONFIRM_TITLE_B64 = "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"
_TITLE_CENTRE = (43, 10)                  # centre of the title text inside that picture
_CHECKBOX_OFF = (-72, 81)                 # offsets from the title centre (at scale 1.0)
_CONFIRM_OFF = (49, 124)


def _confirm_title_template():
    import base64
    data = np.frombuffer(base64.b64decode(_CONFIRM_TITLE_B64), dtype=np.uint8)
    return cv2.cvtColor(cv2.imdecode(data, cv2.IMREAD_COLOR), cv2.COLOR_BGR2GRAY)


def find_register_confirm(img):
    """Returns (title_x, title_y, scale) of the confirm pop-up, or None. Needs the title text AND a gold button."""
    tpl = _confirm_title_template()
    h, w = img.shape[:2]
    x0, y0, x1, y1 = int(w * 0.2), int(h * 0.15), int(w * 0.8), int(h * 0.65)
    reg = cv2.cvtColor(img[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)
    best = (0.0, 1.0, 0, 0)
    for k in np.arange(0.6, 1.71, 0.05):
        t = cv2.resize(tpl, None, fx=k, fy=k, interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC)
        if t.shape[0] >= reg.shape[0] or t.shape[1] >= reg.shape[1]:
            continue
        res = cv2.matchTemplate(reg, t, cv2.TM_CCOEFF_NORMED)
        _, sc, _, loc = cv2.minMaxLoc(res)
        if sc > best[0]:
            best = (float(sc), float(k), x0 + loc[0] + int(_TITLE_CENTRE[0] * k), y0 + loc[1] + int(_TITLE_CENTRE[1] * k))
    if best[0] < 0.62:
        return None
    k, cx, cy = best[1], best[2], best[3]
    bx, by = int(cx + _CONFIRM_OFF[0] * k), int(cy + _CONFIRM_OFF[1] * k)
    p = img[max(0, by - int(8 * k)): by + int(8 * k), max(0, bx - int(30 * k)): bx + int(30 * k)].reshape(-1, 3).astype(int)
    if p.size == 0:
        return None
    B, G, R = p.mean(0)
    if not (R > 95 and R - B > 22 and G > 75):         # the Confirm button is gold / tan
        return None
    return cx, cy, k


def handle_register_confirm(win, wait=2.5):
    """Call right after pressing 'Register'. Waits up to `wait` seconds for the confirm pop-up; if it shows,
    ticks 'do not ask again' and presses Confirm. Returns True if the pop-up was handled."""
    from nav_test import click_at
    end = time.time() + wait
    found = None
    while time.time() < end:
        found = find_register_confirm(capture_window(win))
        if found:
            break
        time.sleep(0.3)
    if not found:
        return False
    cx, cy, k = found
    print("  register confirm pop-up -> ticking 'do not ask again' and confirming")
    cbx, cby = int(cx + _CHECKBOX_OFF[0] * k), int(cy + _CHECKBOX_OFF[1] * k)
    r = max(4, int(8 * k))
    before = cv2.cvtColor(capture_window(win), cv2.COLOR_BGR2GRAY)[cby - r: cby + r, cbx - r: cbx + r].astype(int)
    click_at(win, cbx, cby)
    time.sleep(0.5)
    after = cv2.cvtColor(capture_window(win), cv2.COLOR_BGR2GRAY)[cby - r: cby + r, cbx - r: cbx + r].astype(int)
    if before.shape == after.shape and float(np.abs(after - before).mean()) < 6:
        click_at(win, cbx, cby)                     # the first click did not change the box -> try once more
        time.sleep(0.5)
    click_at(win, int(cx + _CONFIRM_OFF[0] * k), int(cy + _CONFIRM_OFF[1] * k))
    time.sleep(1.0)
    if find_register_confirm(capture_window(win)):
        pyautogui.press("space")                    # the button says "Space"
        time.sleep(1.0)
    return True
