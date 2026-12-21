"""launcher.py - start this one. It rarely changes.
Before EVERY round it reloads all other program files and config.json, so any edit (also files that were
replaced while the program runs) is picked up automatically, and it can download updates (see updater.py).
Stop: create an empty file named STOP.txt in this folder (or press Ctrl+C, or move the mouse to the
top-left corner of the screen)."""
import importlib
import json
import os
import sys
import random
import time
import traceback

BASE = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE)
sys.path.insert(0, BASE)

import pyautogui                      # noqa: E402
from bot import find_game_window      # noqa: E402
import helpdesk as H                  # noqa: E402

MODULES = ["helpdesk", "updater", "register_all", "nav_test", "enhance_once",
           "enhance_loop", "dismantle_once", "round_runner"]

DEFAULT_CONFIG = {
    "interval_minutes": 10,
    "max_actions_per_round": 40,
    "max_enhance_level": 5,
    "confirm_enhance": False,
    "enhance": True,
    "dismantle": True,
    "question_timeout_sec": 120,
    "update_url": "",
    "auto_apply_updates": False,
    "max_rounds": 0,
}


def load_config():
    cfg = dict(DEFAULT_CONFIG)
    try:
        with open(os.path.join(BASE, "config.json"), "r", encoding="utf-8") as f:
            cfg.update(json.load(f))
    except Exception as e:
        H.log("config.json not readable (%s), using defaults" % e)
    return cfg


def reload_all():
    for name in MODULES:
        if name in sys.modules:
            importlib.reload(sys.modules[name])
        else:
            importlib.import_module(name)
    return sys.modules["round_runner"], sys.modules["updater"]


def stop_requested():
    return os.path.exists(os.path.join(BASE, "STOP.txt"))


def wait(minutes):
    end = time.time() + minutes * 60
    while time.time() < end:
        if stop_requested():
            return
        time.sleep(2)


def main():
    once = "--once" in sys.argv
    H.log("launcher started (stop: create STOP.txt / Ctrl+C / mouse to the top-left corner)")
    try:
        os.remove(os.path.join(BASE, "STOP.txt"))
    except OSError:
        pass
    rounds = 0
    while not stop_requested():
        cfg = load_config()
        pyautogui.FAILSAFE = bool(cfg.get("failsafe", False))   # corner-stop off by default (user request); STOP.txt / Ctrl+C still stop
        try:
            runner, updater = reload_all()
            updater.check_and_apply(cfg)
            win = find_game_window()
            if win is None:
                H.log("game window not found; trying again in 1 minute")
                wait(1)
                continue
            if not RA_ok(win):
                H.log("window shape unexpected; trying again in 1 minute")
                wait(1)
                continue
            result = runner.run_round(win, cfg)
            if result == "stop":
                H.log("round asked to stop")
                break
        except KeyboardInterrupt:
            H.log("stopped with Ctrl+C")
            break
        except pyautogui.FailSafeException:
            H.log("mouse was in the top-left corner (ignored, continuing)")
            pyautogui.FAILSAFE = False
        except Exception:
            H.log("ERROR in the round:\n" + traceback.format_exc())
            try:
                import cv2
                import bot
                w = find_game_window()
                img = bot.capture_window(w) if w else None
                choice = H.ask("round_error", "The round crashed (see bot_log.txt). What should I do?",
                               {"A": "try again next round", "B": "stop the program"}, "A", img=img,
                               timeout=int(cfg.get("question_timeout_sec", 120)))
                if choice == "B":
                    break
            except Exception:
                pass
        rounds += 1
        if once or (cfg["max_rounds"] and rounds >= cfg["max_rounds"]):
            break
        lo = cfg.get("interval_min_minutes")
        hi = cfg.get("interval_max_minutes")
        if lo and hi:
            minutes = random.uniform(float(lo), float(hi))      # random wait, e.g. 2-3 minutes
        else:
            minutes = float(cfg["interval_minutes"])
        H.status("waiting %.1f minutes for the next round" % minutes)
        wait(minutes)
    H.log("launcher finished")
    H.status("stopped")


def RA_ok(win):
    return sys.modules["register_all"].window_shape_ok(win)


if __name__ == "__main__":
    main()
