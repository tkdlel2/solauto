"""솔 인챈트 자동화 - 작은 조작창 (이 파일 자체도 업데이트로 바뀝니다. exe 는 이 파일을 code 폴더에서 읽어 실행).
켜면 창이 하나 뜹니다. 수집 / 분해를 체크하고, 확인 간격(분)을 정하고, [시작]을 누르면 됩니다.
 - 수집만 체크: 수집 등록/강화만 합니다.
 - 분해만 체크: 가방 다중 분해만 합니다.
 - 둘 다 체크: 수집을 먼저 하고 마지막에 분해합니다.
멈추기: [정지] 버튼 (현재 하던 동작이 끝난 뒤 멈춥니다).
"""
import importlib
import json
import os
import random
import sys
import threading
import time
import traceback
import tkinter as tk
from tkinter import ttk

if sys.stdout is None:                              # windowed .exe has no console
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")
FROZEN = bool(getattr(sys, "frozen", False))       # True when run as the single .exe
BASE = os.path.dirname(sys.executable) if FROZEN else os.path.dirname(os.path.abspath(__file__))
CODE_DIR = os.path.join(BASE, "code") if FROZEN else BASE   # inside the .exe the program files are read from ./code
os.makedirs(CODE_DIR, exist_ok=True)
os.chdir(BASE)
sys.path.insert(0, CODE_DIR)

import pyautogui  # noqa: E402

pyautogui.FAILSAFE = False


class StopNow(BaseException):
    """Raised inside the bot at its next mouse/keyboard action once the Delete key was pressed.
    (BaseException so that the bot's own 'except Exception' blocks cannot swallow it.)"""


STOP_FLAG = threading.Event()


def _install_stop_hooks():
    """Every mouse / keyboard action of the bot first checks STOP_FLAG. Releasing actions (keyUp / mouseUp) stay allowed."""
    for name in ("press", "moveTo", "moveRel", "click", "doubleClick", "rightClick", "keyDown", "mouseDown",
                 "scroll", "dragTo", "write", "typewrite", "hotkey"):
        orig = getattr(pyautogui, name, None)
        if orig is None or getattr(orig, "_solauto_wrapped", False):
            continue

        def make(o):
            def wrapper(*a, **k):
                if STOP_FLAG.is_set():
                    raise StopNow()
                return o(*a, **k)
            wrapper._solauto_wrapped = True
            return wrapper
        setattr(pyautogui, name, make(orig))


_install_stop_hooks()

MODULES = ["helpdesk", "register_all", "nav_test", "enhance_once",
           "enhance_loop", "dismantle_once", "round_runner"]
CONFIG = os.path.join(BASE, "config.json")
LOG = os.path.join(BASE, "bot_log.txt")
UI_SETTINGS = os.path.join(BASE, "gui_settings.json")


def load_cfg():
    cfg = {"max_actions_per_round": 40, "max_enhance_level": 5, "confirm_enhance": False,
           "question_timeout_sec": 5, "buy_amount": 20}
    try:
        with open(CONFIG, "r", encoding="utf-8") as f:
            cfg.update(json.load(f))
    except Exception:
        pass
    return cfg


def reload_all():
    for name in MODULES:
        if name in sys.modules:
            importlib.reload(sys.modules[name])
        else:
            importlib.import_module(name)
    if FROZEN:
        # inside the .exe the program files live in a temp folder: keep logs/status next to the .exe instead
        sys.modules["helpdesk"].BASE = BASE
    return sys.modules["round_runner"]


import re
import shutil

SAFE_PY = re.compile(r"^[A-Za-z0-9_]+\.py$")


def sync_code(src):
    """Copies the program files (*.py, keywords/, priority/, priority_stats.txt) from the update folder `src`
    (for example a cloud-synced folder that the main computer edits) into ./code. Returns a short message."""
    if not FROZEN:
        return "소스 폴더에서 바로 실행 중 (복사 필요 없음)"
    src = (src or "").strip().strip('"')
    if not src:
        return "업데이트 폴더가 비어 있음 (현재 코드 그대로 사용)"
    if not os.path.isdir(src):
        return "업데이트 폴더를 찾을 수 없음: " + src
    changed = []
    try:
        backup = os.path.join(BASE, "backup")
        for name in os.listdir(src):
            full = os.path.join(src, name)
            if os.path.isfile(full) and (SAFE_PY.match(name) or name == "priority_stats.txt"):
                if name in ("sol_auto_gui.pyw",):
                    continue
                dst = os.path.join(CODE_DIR, name)
                data = open(full, "rb").read()
                if SAFE_PY.match(name):
                    compile(data, name, "exec")      # refuse files that are not valid Python
                if not os.path.exists(dst) or open(dst, "rb").read() != data:
                    if os.path.exists(dst):
                        os.makedirs(backup, exist_ok=True)
                        shutil.copy2(dst, os.path.join(backup, "%s.%d" % (name, int(time.time()))))
                    with open(dst, "wb") as f:
                        f.write(data)
                    changed.append(name)
        for sub in ("keywords", "priority"):
            d = os.path.join(src, sub)
            if os.path.isdir(d):
                out = os.path.join(CODE_DIR, sub)
                os.makedirs(out, exist_ok=True)
                for fn in os.listdir(d):
                    if fn.lower().endswith(".png"):
                        data = open(os.path.join(d, fn), "rb").read()
                        dst = os.path.join(out, fn)
                        if not os.path.exists(dst) or open(dst, "rb").read() != data:
                            with open(dst, "wb") as f:
                                f.write(data)
                            changed.append(sub + "/" + fn)
    except Exception as e:
        return "업데이트 중 오류: %r" % (e,)
    return ("업데이트됨: " + ", ".join(changed)) if changed else "최신 상태"


import hashlib
import urllib.request

ALLOWED = re.compile(r"^(?:[A-Za-z0-9_]+\.py|priority_stats\.txt|(?:keywords|priority)/[A-Za-z0-9_\-]+\.png)$")


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "SolAuto"})
    with urllib.request.urlopen(req, timeout=25) as r:
        return r.read()


def url_check(base_url):
    """Returns (list of (name, sha) that differ from the local copy, error text)."""
    base_url = (base_url or "").strip().rstrip("/")
    if not base_url:
        return [], ""
    try:
        manifest = json.loads(_get(base_url + "/manifest.json").decode("utf-8"))
    except Exception as e:
        return [], "업데이트 확인 실패: %s" % (e,)
    changed = []
    for name, digest in manifest.get("files", {}).items():
        if not ALLOWED.match(name):
            continue
        path = os.path.join(CODE_DIR, *name.split("/"))
        local = hashlib.sha256(open(path, "rb").read()).hexdigest() if os.path.exists(path) else ""
        if local != digest:
            changed.append((name, digest))
    return changed, ""


def url_apply(base_url, changed):
    base_url = base_url.strip().rstrip("/")
    done, bad = [], []
    backup = os.path.join(BASE, "backup")
    for name, digest in changed:
        try:
            data = _get(base_url + "/" + name)
            if hashlib.sha256(data).hexdigest() != digest:
                bad.append(name + "(검사값 불일치)")
                continue
            if name.endswith(".py"):
                compile(data, name, "exec")
            dst = os.path.join(CODE_DIR, *name.split("/"))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if os.path.exists(dst):
                os.makedirs(backup, exist_ok=True)
                shutil.copy2(dst, os.path.join(backup, "%s.%d" % (name.replace("/", "_"), int(time.time()))))
            with open(dst, "wb") as f:
                f.write(data)
            done.append(name)
        except Exception as e:
            bad.append("%s(%s)" % (name, e))
    return done, bad


class App:
    def __init__(self, root):
        self.root = root
        root.title("솔 인챈트 자동화")
        root.geometry("520x635")
        root.resizable(False, False)
        s = {"collect": True, "dismantle": True, "leftover": False, "min": 3.0, "max": 3.0, "src": "", "url": "", "pos": "", "limit": 0}
        try:
            with open(UI_SETTINGS, "r", encoding="utf-8") as f:
                s.update(json.load(f))
        except Exception:
            pass
        self.v_collect = tk.BooleanVar(value=s["collect"])
        self.v_dismantle = tk.BooleanVar(value=s["dismantle"])
        self.v_leftover = tk.BooleanVar(value=s["leftover"])
        self.v_min = tk.StringVar(value=str(s["min"]))
        self.v_max = tk.StringVar(value=str(s["max"]))
        self.v_limit = tk.StringVar(value=str(s.get("limit", 0)))
        self.v_src = tk.StringVar(value=s.get("src", ""))
        self.v_url = tk.StringVar(value=s.get("url", ""))
        self.pos = s.get("pos", "")
        self.running = False
        self.stop_event = threading.Event()
        self.thread = None
        self.status = tk.StringVar(value="멈춤")

        pad = {"padx": 14, "pady": 5}
        fp = ttk.LabelFrame(root, text="창 위치 (이 조작창을 화면 모서리로 옮김)")
        fp.pack(fill="x", **pad)
        rp = ttk.Frame(fp)
        rp.pack(anchor="w", padx=10, pady=4)
        for label, corner in (("왼쪽 위", "lt"), ("왼쪽 아래", "lb"), ("오른쪽 위", "rt"), ("오른쪽 아래", "rb")):
            ttk.Button(rp, text=label, width=11,
                       command=lambda c=corner: self.move_to(c)).pack(side="left", padx=(0, 6))

        f1 = ttk.LabelFrame(root, text="할 일 (체크하면 켜짐)")
        f1.pack(fill="x", **pad)
        ttk.Checkbutton(f1, text="수집  (등록 / 강화)", variable=self.v_collect,
                        command=self.save).pack(anchor="w", padx=10, pady=3)
        ttk.Checkbutton(f1, text="분해  (가방 다중 분해: 일반+고급만)", variable=self.v_dismantle,
                        command=self.save).pack(anchor="w", padx=10, pady=3)
        ttk.Checkbutton(f1, text="    분해만 할 때: 수집 등록 가능 아이템도 분해",
                        variable=self.v_leftover, command=self.save).pack(anchor="w", padx=10, pady=3)

        f2 = ttk.LabelFrame(root, text="확인 간격 (분)")
        f2.pack(fill="x", **pad)
        row = ttk.Frame(f2)
        row.pack(anchor="w", padx=10, pady=6)
        ttk.Label(row, text="최소").pack(side="left")
        e1 = ttk.Entry(row, textvariable=self.v_min, width=6)
        e1.pack(side="left", padx=(4, 14))
        ttk.Label(row, text="최대").pack(side="left")
        e2 = ttk.Entry(row, textvariable=self.v_max, width=6)
        e2.pack(side="left", padx=(4, 14))
        ttk.Label(row, text="(같게 쓰면 그 간격 그대로, 다르게 쓰면 그 사이 랜덤)").pack(side="left")
        e1.bind("<FocusOut>", lambda e: self.save())
        e2.bind("<FocusOut>", lambda e: self.save())

        row2 = ttk.Frame(f2)
        row2.pack(anchor="w", padx=10, pady=(0, 6))
        ttk.Label(row2, text="사용 시간 제한").pack(side="left")
        e5 = ttk.Entry(row2, textvariable=self.v_limit, width=6)
        e5.pack(side="left", padx=(4, 4))
        ttk.Label(row2, text="시간   (0 = 제한 없음. [시작]을 누른 때부터 계산해서, 시간이 되면 자동으로 멈춤)").pack(side="left")
        e5.bind("<FocusOut>", lambda e: self.save())

        if FROZEN:
            f4 = ttk.LabelFrame(root, text="업데이트 받을 곳")
            f4.pack(fill="x", **pad)
            ttk.Label(f4, text="인터넷 주소 (예: https://raw.githubusercontent.com/아이디/저장소/main)").pack(anchor="w", padx=10)
            e4 = ttk.Entry(f4, textvariable=self.v_url)
            e4.pack(fill="x", padx=10, pady=(0, 4))
            e4.bind("<FocusOut>", lambda e: self.save())
            ttk.Label(f4, text="또는 공유 폴더 경로 (인터넷 주소가 비어 있을 때)").pack(anchor="w", padx=10)
            e3 = ttk.Entry(f4, textvariable=self.v_src)
            e3.pack(fill="x", padx=10, pady=(0, 6))
            e3.bind("<FocusOut>", lambda e: self.save())

        f3 = ttk.Frame(root)
        f3.pack(fill="x", **pad)
        self.btn = tk.Button(f3, text="시작", font=("맑은 고딕", 14, "bold"), bg="#2e7d32", fg="white",
                             height=2, command=self.toggle)
        self.btn.pack(side="left", fill="x", expand=True)
        tk.Button(f3, text="지금 한 번만", font=("맑은 고딕", 11), height=2,
                  command=self.once).pack(side="left", padx=(8, 0))

        ttk.Label(root, textvariable=self.status, font=("맑은 고딕", 10, "bold")).pack(anchor="w", padx=14)
        self.logbox = tk.Text(root, height=10, state="disabled", font=("Consolas", 9), bg="#111", fg="#ddd")
        self.logbox.pack(fill="both", expand=True, padx=14, pady=(2, 10))
        ttk.Label(root, text="돌아가는 동안 마우스와 키보드를 건드리지 마세요.  (즉시 멈추기: 키보드 Delete)", foreground="#b71c1c").pack(pady=(0, 6))
        threading.Thread(target=self.watch_delete_key, daemon=True).start()
        self.poll_log()
        if self.pos in ("lt", "lb", "rt", "rb"):          # restore last corner (clamped to this computer's screen)
            self.root.after(200, lambda: self.move_to(self.pos, warn=False))
        if FROZEN:
            self.root.after(500, self.do_update)

    def work_area(self):
        """Usable area of the main screen (excludes the taskbar, wherever it is). Falls back to the full screen."""
        try:
            import ctypes
            from ctypes import wintypes
            r = wintypes.RECT()
            if ctypes.windll.user32.SystemParametersInfoW(48, 0, ctypes.byref(r), 0):   # SPI_GETWORKAREA
                return r.left, r.top, r.right, r.bottom
        except Exception:
            pass
        return 0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight() - 60

    def move_to(self, corner, warn=True):
        """Move this control window to a corner of the usable screen area, then warn if it covers the game."""
        try:
            self.root.update_idletasks()
            w, h = self.root.winfo_width(), self.root.winfo_height()
            l, t, r, b = self.work_area()
            x = l if corner[0] == "l" else r - w
            y = t if corner[1] == "t" else b - h
            x, y = max(l, min(x, r - w)), max(t, min(y, b - h))      # never off-screen
            self.root.geometry("+%d+%d" % (x, y))
            self.pos = corner
            self.save()
            if warn:
                self.root.after(300, lambda: self.check_overlap(x, y, w, h))
        except Exception as e:
            self.status.set("창 이동 실패: %s" % e)

    def check_overlap(self, x, y, w, h):
        """If this window covers the game window, say so (clicks would hit this window instead)."""
        try:
            from bot import find_game_window
            win = find_game_window()
            if win is None:
                return
            gx, gy, gw, gh = win.left, win.top, win.width, win.height
            if x < gx + gw and gx < x + w and y < gy + gh and gy < y + h:
                self.status.set("주의: 조작창이 게임 화면을 가리고 있어요. 다른 모서리로 옮기세요")
            else:
                self.status.set("창 이동 완료")
        except Exception:
            pass

    def do_update(self):
        """Folder source: copy silently. Internet source: ask 'update now?' and download after Yes."""
        if not FROZEN:
            return
        url = self.v_url.get().strip()
        if url:
            changed, err = url_check(url)
            if err:
                self.status.set(err)
                return
            if not changed:
                self.status.set("최신 버전입니다")
                return
            from tkinter import messagebox
            names = ", ".join(n for n, _ in changed)
            if messagebox.askyesno("업데이트", "새 업데이트가 있어요.\n\n바뀐 파일: %s\n\n지금 받을까요?" % names):
                done, bad = url_apply(url, changed)
                self.status.set("업데이트 완료: %d개%s" % (len(done), (" / 실패: " + ", ".join(bad)) if bad else ""))
                if "sol_gui.py" in done:
                    messagebox.showinfo("업데이트", "조작창 화면이 새로 바뀌었어요.\n프로그램을 껐다가 다시 켜면 적용돼요.")
            else:
                self.status.set("업데이트를 건너뛰었어요")
        else:
            self.status.set(sync_code(self.v_src.get()))

    # ------------------------------------------------------------ settings
    def limit_hours(self):
        try:
            return max(0.0, float(self.v_limit.get().replace(",", ".")))
        except ValueError:
            return 0.0

    def numbers(self):
        try:
            lo = max(0.2, float(self.v_min.get().replace(",", ".")))
            hi = max(lo, float(self.v_max.get().replace(",", ".")))
        except ValueError:
            lo = hi = 3.0
        return lo, hi

    def save(self):
        lo, hi = self.numbers()
        try:
            with open(UI_SETTINGS, "w", encoding="utf-8") as f:
                json.dump({"collect": self.v_collect.get(), "dismantle": self.v_dismantle.get(),
                           "leftover": self.v_leftover.get(), "min": lo, "max": hi, "src": self.v_src.get(), "url": self.v_url.get(),
                           "pos": getattr(self, "pos", ""), "limit": self.limit_hours()}, f)
        except Exception:
            pass

    def make_cfg(self):
        cfg = load_cfg()
        collect, dismantle = self.v_collect.get(), self.v_dismantle.get()
        cfg["enhance"] = bool(collect)
        cfg["dismantle"] = bool(dismantle)
        # collection + dismantle: leftovers may be dismantled after the collection pass.
        # dismantle only: follow the checkbox (default OFF = collection-registrable items are kept).
        cfg["dismantle_leftovers"] = True if collect else bool(self.v_leftover.get())
        return cfg

    # ------------------------------------------------------------ running
    def toggle(self):
        if self.running:
            self.stop_event.set()
            self.status.set("정지하는 중... (하던 동작이 끝나면 멈춥니다)")
            self.btn.config(state="disabled")
        else:
            self.start(loop=True)

    def once(self):
        if not self.running:
            self.start(loop=False)

    def start(self, loop):
        if not (self.v_collect.get() or self.v_dismantle.get()):
            self.status.set("수집이나 분해 중 하나는 체크해야 해요")
            return
        self.save()
        self.do_update()
        self.stop_event.clear()
        STOP_FLAG.clear()
        self.running = True
        self.btn.config(text="정지", bg="#c62828", state="normal")
        self.thread = threading.Thread(target=self.worker, args=(loop,), daemon=True)
        self.thread.start()

    def finish(self):
        self.running = False
        self.btn.config(text="시작", bg="#2e7d32", state="normal")
        self.status.set("멈춤")

    def worker(self, loop):
        try:
            import helpdesk as H
        except Exception:
            H = None
        hours = self.limit_hours() if loop else 0.0
        t_end = (time.time() + hours * 3600) if hours > 0 else None

        def time_is_up():
            return t_end is not None and time.time() >= t_end

        try:
            while not self.stop_event.is_set():
                if time_is_up():
                    try:
                        sys.modules["helpdesk"].log("=== time limit (%.2f h) reached -> stopped ===" % hours)
                    except Exception:
                        pass
                    self.set_status("정한 사용 시간(%s시간)이 지나서 멈췄어요" % ("%g" % hours))
                    break
                try:
                    runner = reload_all()
                    from bot import find_game_window
                    win = find_game_window()
                    ra = sys.modules["register_all"]
                    if win is None or not ra.window_shape_ok(win):
                        self.set_status("게임 창을 찾지 못함 - 1분 뒤 다시 확인")
                        self.sleep(60)
                        continue
                    cfg = self.make_cfg()
                    self.set_status("한 라운드 진행 중...")
                    res = runner.run_round(win, cfg)
                    if res == "stop":
                        break
                except StopNow:
                    try:
                        sys.modules["helpdesk"].log("=== STOPPED at once by the Delete key ===")
                    except Exception:
                        pass
                    self.release_inputs()
                    self.set_status("Delete 키로 즉시 멈췄어요")
                    break
                except Exception:
                    try:
                        sys.modules["helpdesk"].log("ERROR in the round:\n" + traceback.format_exc())
                    except Exception:
                        pass
                if not loop:
                    break
                lo, hi = self.numbers()
                wait_min = random.uniform(lo, hi)
                end = time.time() + wait_min * 60
                while time.time() < end and not self.stop_event.is_set() and not time_is_up():
                    left = int(end - time.time())
                    msg = "다음 라운드까지 %d분 %02d초" % (left // 60, left % 60)
                    if t_end is not None:
                        rest = max(0, int(t_end - time.time()))
                        msg += "   (남은 사용 시간 %d:%02d:%02d)" % (rest // 3600, rest % 3600 // 60, rest % 60)
                    self.set_status(msg)
                    time.sleep(1)
        finally:
            self.root.after(0, self.finish)

    def release_inputs(self):
        """After an abrupt stop make sure no mouse button or key stays pressed."""
        for fn, arg in ((pyautogui.mouseUp, None), (pyautogui.keyUp, "i")):
            try:
                fn() if arg is None else fn(arg)
            except BaseException:
                pass

    def watch_delete_key(self):
        """Global hotkey: pressing Delete (also while the game has the focus) stops the program at once."""
        try:
            import ctypes
            get_state = ctypes.windll.user32.GetAsyncKeyState
        except Exception:
            return                                            # not Windows: no hotkey
        was_down = False
        while True:
            try:
                down = bool(get_state(0x2E) & 0x8000)         # VK_DELETE
                if down and not was_down and self.running:
                    STOP_FLAG.set()
                    self.stop_event.set()
                    self.set_status("Delete 키 눌림 - 멈추는 중...")
                was_down = down
            except Exception:
                pass
            time.sleep(0.03)

    def sleep(self, sec):
        end = time.time() + sec
        while time.time() < end and not self.stop_event.is_set():
            time.sleep(1)

    def set_status(self, text):
        self.root.after(0, lambda: self.status.set(text))

    # ------------------------------------------------------------ log view
    def poll_log(self):
        try:
            if os.path.exists(LOG):
                with open(LOG, "r", encoding="utf-8", errors="replace") as f:
                    f.seek(0, 2)
                    size = f.tell()
                    f.seek(max(0, size - 4000))
                    lines = [l.rstrip() for l in f.read().splitlines() if l.strip() and not l.startswith("    |")]
                text = "\n".join(lines[-12:])
                self.logbox.config(state="normal")
                self.logbox.delete("1.0", "end")
                self.logbox.insert("end", text)
                self.logbox.see("end")
                self.logbox.config(state="disabled")
        except Exception:
            pass
        self.root.after(3000, self.poll_log)


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
