"""keyfocus.py - key presses (F5, Y, Space, ESC ...) go to whichever window is in front.
Importing this file makes every pyautogui.press() first bring the game window to the front if something else
(File Explorer, this control window ...) has taken the focus."""
import time
import pyautogui

if not getattr(pyautogui, "_solauto_keyfocus", False):
    _orig_press = pyautogui.press
    _state = {"hwnd": 0, "t": 0.0}

    def _find_hwnd():
        try:
            import ctypes
            import pygetwindow as gw
            u = ctypes.windll.user32
            if _state["hwnd"] and u.IsWindow(_state["hwnd"]):
                return _state["hwnd"]
            for w in gw.getAllWindows():
                if w.title.strip().startswith("SOL: enchant"):
                    _state["hwnd"] = int(w._hWnd)
                    return _state["hwnd"]
        except Exception:
            pass
        return 0

    def ensure_front():
        try:
            import ctypes
            from ctypes import wintypes
            u = ctypes.windll.user32
            hwnd = _find_hwnd()
            if not hwnd or u.GetForegroundWindow() == hwnd:
                return
            if u.IsIconic(hwnd):
                u.ShowWindow(hwnd, 9)               # SW_RESTORE
                time.sleep(0.4)
            u.keybd_event(0x12, 0, 0, 0)            # a tapped Alt key lets SetForegroundWindow through
            u.SetForegroundWindow(hwnd)
            u.keybd_event(0x12, 0, 2, 0)
            time.sleep(0.25)
            if u.GetForegroundWindow() != hwnd:      # fallback: a click on the title bar always brings it forward
                r = wintypes.RECT()
                u.GetWindowRect(hwnd, ctypes.byref(r))
                pyautogui.click((r.left + r.right) // 2, r.top + 10)
                time.sleep(0.3)
        except Exception:
            pass

    def press(keys, *a, **k):
        ensure_front()
        return _orig_press(keys, *a, **k)

    pyautogui.press = press
    pyautogui._solauto_keyfocus = True


def release_topmost():
    """Stop / job end: the game window must not stay 'always on top' (other work is blocked otherwise). Clears the topmost flag
    of the game window and lets the control window come forward."""
    try:
        import ctypes
        u = ctypes.windll.user32
        import pygetwindow as gw
        for w in gw.getAllWindows():
            if w.title.strip().startswith("SOL: enchant"):
                hwnd = int(w._hWnd)
                # HWND_NOTOPMOST = -2 ; SWP_NOSIZE|SWP_NOMOVE|SWP_NOACTIVATE = 0x0001|0x0002|0x0010
                u.SetWindowPos(hwnd, ctypes.c_void_p(-2), 0, 0, 0, 0, 0x0013)
    except Exception:
        pass
