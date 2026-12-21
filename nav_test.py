import base64
import time
import cv2
import numpy as np
import pyautogui
from bot import find_game_window, capture_window
from register_all import open_tab, tab_is_active, window_shape_ok

# nav_test.py  -  ONLY opens screens. It never registers, enhances or dismantles anything.
# Path: (game screen) -> menu button -> "Collection" -> Unengraved tab -> Engraved tab. Then it stops.
# Emergency stop: move the mouse to the top-left corner of the SCREEN.

REF_W = 1280.0
MENU_BTN = (47, 60)     # menu button: pixels from the window's RIGHT edge / from the window's top (at width 1280)
SWORD_B64 = "iVBORw0KGgoAAAANSUhEUgAAABoAAAAgCAIAAACDyf9SAAAFdUlEQVR4Xm1WC2wURRj+/5nZvev1oL0ell5pbVXAAiYSIxECvgBfGEzU1ARFEy2CJqgE0SgGfPGIscVESRAUMCY8QqIgBhEkMRCCKNEYQ3xEDCiplNLXlfbutrszv5mZvQetfzd7252Z7/++/3WHibFViIgAVZUVjCEgkjEgCIJg4rUNMyrd7Pl/UlHH4Sg4CsYCpXp9teVMV9qXDkIMqAbVBCbnRBGTqTHJRCUCEWjrS/dLqQhISVURj+/ftcn3g4efeK5/cJAxjAreGI88UFc5GvX+nKKd53r7c14K1Q1cNZcznDh5PABlMtlszgM0kAREJAO5Y/O7k5vGB74889ffC5a8yAVnzAgB4IjTrxo1r7qcA6Rz3hdnu6eQt7jCYTnP6+rp01gGKMQDmHvnjKmTJkUxEndjNzY13Tt7JgJZLACQRMc7+1873XGyL5d0eSxe7hOmA4VVNUkA0PsslnkgosD3Z8+85YO1q3/59Y8PP9157PsfhSMYYqgg3I4CqFpgqrysPjd4G+QwUZPEEXAApJRSgfztu69JUtOs+xzBkTMGIZz1TgAMIApUAdQYdVJDGRHSp5AXkGWqs42M3T7/sYa6WpvxEMnsLFGCAcAA4NnsUM6JMqvPeCVEfRnJ+k5Eb618QSEVFWohYfgKJgF8gMvI/vUDZjzpKiMqbNRY9p+qROWihc1FDMsqzFiYNwXom2sAuWYX7ta1V0ideYv43qbt1cmqYQAjTQEEgDlAlo9ZeKSkVLTad1a/1LppW+F8uFoogxIj0KAFdqUCdOTs9dmXh9avXGHDWYhAiZ7hxvIHixHWDZsXm05f3vvVYbNmkjPifGHJOgvZ6Uzkc1KURrBo4SPdvX15XgatwDxvNts66qjhNBYQOEIoRcrOk3Co0But7y9tWagJE+k1Xdz6w3FEfu5cQdmwM13VPP8evVdqSHtHxFun37x81TrtRmoccykZqIfuv4uU5ZkPkwkRJmuqiEBJeWjP1pznjYrHASCTzRJRxHU554EMAl8iAuccABQqAHCYuLv5Kc6Z6ZaCbBSFwkTA9W2bdT/lzff9QErHEY5wwGgtLL287GmjCfT2YtOA7lndhYif7Pr8xE8/IzPTWNLOj9smX3/d5u27GbBnnlxw+vc/H128nHHduUS0Z/9BNI0cxkoDaGchO0Tcf/hb7mg5oPQfETHGhOCCCdd1HDM7Odd4imDfgSP2K2GYGXYIDDHj5ewOxQgURIQTEW4sWlY8YI+jjocvpZk54SSyZUoAotCxJa6KMbLh1+qlzkBoJcEaRlAU55xd0rEJvQFALBoFgEBKnUTLYYRA+9YesrEr9qNpDgtoQmvYccaCPDudNztrh5keR6jFWhvRjwgSyqJR4OB5Q57n2R3/w86qMncDN8xbCTAXHJkWG3HdUseWYDji7fdBKFaRnV/D8670y1gkCgzi5TEheGF6hONON5l5LhlGLAiCynjctLautWJAzCPnuvK6enrbL1y8IlZmGoxLVUttuovN7xASh3dvHTsm+WDL0nPn25FxM6a0ZbzsQCYDSG7E9Yf8wUw27HjjU0nVWF+7ZcOa8+0Xjh7/Yd/BIwOZQcYZaxhXG41ENq5d1VBXK6W0EwoAhnzf8z3XdYQQbsSNRiJ2RpPSvzeuHpdqe/1Vz/PKY2Xz5tyxpfXtFc+2XFNfxyRJCaqxoW7bhnVzZ81QUk8iIOofGECGTsTJeZ6Ssr2jQxFJpddnTrup7c1XAhX09KYR0XXExa5uKVXnpS48enBHfX0KESOgc9efHVjTuunYyVOJ+OiPNq7p7uvzckNjEokly1ZdzmamNE14vuXxRMXoznSPrghJnZe6jp04tffAN9OnTW2/0PEfgRPYouJmK+AAAAAASUVORK5CYII="


def load_template():
    data = np.frombuffer(base64.b64decode(SWORD_B64), dtype=np.uint8)
    return cv2.imdecode(data, cv2.IMREAD_COLOR)


def find_collection_icon(img, win):
    """Look for the sword icon of the Collection entry inside the opened menu. Returns (x, y, score)."""
    tpl = load_template()
    h, w = img.shape[:2]
    x0, y0 = int(w * 0.55), int(h * 0.10)
    region = img[y0: int(h * 0.65), x0:]
    base = win.width / REF_W
    best = (0, 0, 0.0)
    for k in (0.85, 0.92, 1.0, 1.08, 1.17):
        s = base * k
        t = cv2.resize(tpl, None, fx=s, fy=s, interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)
        if t.shape[0] >= region.shape[0] or t.shape[1] >= region.shape[1]:
            continue
        res = cv2.matchTemplate(region, t, cv2.TM_CCOEFF_NORMED)
        _, score, _, loc = cv2.minMaxLoc(res)
        if score > best[2]:
            best = (x0 + loc[0] + t.shape[1] // 2, y0 + loc[1] + t.shape[0] // 2, float(score))
    return best


def collection_is_open(win):
    """True only on the collection screen. The enhance screen has a tab row at the same place (single / bulk /
    RESTORE) that looks like the first three collection tabs, so the 4th and 5th tab labels (which only the
    collection has) must be visible too."""
    img = capture_window(win)
    if not any(tab_is_active(img, win, i) for i in range(5)):
        return False
    from register_all import tab_brightness
    return tab_brightness(img, win, 3) > 90 and tab_brightness(img, win, 4) > 90


def click_at(win, x, y):
    pyautogui.moveTo(win.left + x, win.top + y, duration=0.25)
    time.sleep(0.3)
    pyautogui.click()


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
    if not window_shape_ok(win):
        print("The window shape is unexpected (%dx%d). Stop." % (win.width, win.height))
        return
    print("Window: %dx%d" % (win.width, win.height))

    if collection_is_open(win):
        print("The Collection screen is already open. Skipping the menu.")
    else:
        base = win.width / REF_W
        mx = int(win.width - MENU_BTN[0] * base)
        my = int(MENU_BTN[1] * base)
        print("Step 1: clicking the menu button at", (mx, my))
        click_at(win, mx, my)
        found = None
        for _ in range(6):
            time.sleep(0.5)
            img = capture_window(win)
            x, y, score = find_collection_icon(img, win)
            if score >= 0.70:
                found = (x, y, score)
                break
        if not found:
            cv2.imwrite("debug_menu.png", capture_window(win))
            print("The menu did not open or the Collection icon was not found (best score %.2f)." % score)
            print("Saved debug_menu.png - please send it to me. Stopping, nothing else was clicked.")
            return
        print("Step 2: Collection icon found (score %.2f). Clicking it." % found[2])
        click_at(win, found[0], found[1])
        for _ in range(10):
            time.sleep(0.5)
            if collection_is_open(win):
                break
        else:
            cv2.imwrite("debug_collection.png", capture_window(win))
            print("The Collection screen did not open. Saved debug_collection.png. Stopping.")
            return
        print("Collection screen is open.")

    print("Step 3: Unengraved tab")
    if not open_tab(win, 1):
        print("Could not open the Unengraved tab. Stopping.")
        return
    print("Unengraved tab is open.")
    time.sleep(1)
    print("Step 4: Engraved tab")
    if not open_tab(win, 2):
        print("Could not open the Engraved tab. Stopping.")
        return
    print("Engraved tab is open.")
    print("DONE. Nothing was registered, enhanced or dismantled.")


if __name__ == "__main__":
    main()
