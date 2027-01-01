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
import subprocess
import sys
import threading
import time
import traceback
import tkinter as tk
import tkinter.messagebox
from tkinter import ttk

if sys.stdout is None:                              # windowed .exe has no console
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")
DEFAULT_EXE_NUMBER = "3679"          # the program starts as <number>.exe so that it is easy to find (changeable: "exe_name" in gui_settings.json)
_UK = b"SolAuto-key"
_UD = "OxsYMQZOQAIZBA59CAU1HQENWBgACzAAAjUQGhsDCAoUfBsHJRkRAx9EFhY/Dhk1GlsCTAIL"
UPDATE_DAT = "update.dat"                   # where this computer gets its updates from (not shown anywhere in the window)


def _deobf(t):
    import base64
    x = base64.b64decode(t.encode())
    return bytes(b ^ _UK[i % len(_UK)] for i, b in enumerate(x)).decode()


def _obf(url):
    import base64
    return base64.b64encode(bytes(b ^ _UK[i % len(_UK)] for i, b in enumerate(url.encode()))).decode()


def read_update_url():
    try:
        with open(os.path.join(BASE, UPDATE_DAT), "r", encoding="utf-8") as f:
            return _deobf(f.read().strip())
    except Exception:
        return ""


DEFAULT_UPDATE_URL = _deobf(_UD)
FROZEN = bool(getattr(sys, "frozen", False))       # True when run as the single .exe
BASE = os.path.dirname(sys.executable) if FROZEN else os.path.dirname(os.path.abspath(__file__))
CODE_DIR = os.path.join(BASE, "code") if FROZEN else BASE   # inside the .exe the program files are read from ./code
os.makedirs(CODE_DIR, exist_ok=True)
os.chdir(BASE)
sys.path.insert(0, CODE_DIR)
if FROZEN:
    # Inside the .exe an old built-in copy of a program file can win over the downloaded one in ./code.
    # Put the normal folder search first so the downloaded files are always the ones that run.
    try:
        import importlib.machinery as _im
        if _im.PathFinder in sys.meta_path:
            sys.meta_path.remove(_im.PathFinder)
        _pos = len(sys.meta_path)
        for _i, _f in enumerate(sys.meta_path):
            if "Frozen" in getattr(_f, "__name__", type(_f).__name__) or "Pyi" in type(_f).__name__:
                _pos = _i
                break
        sys.meta_path.insert(_pos, _im.PathFinder)
    except Exception:
        pass

import pyautogui  # noqa: E402
import cvfix  # noqa: E402,F401  (OpenCV picture files in folders with non-English names)

pyautogui.FAILSAFE = False


class StopNow(BaseException):
    """Raised inside the bot at its next mouse/keyboard action once the Delete key was pressed.
    (BaseException so that the bot's own 'except Exception' blocks cannot swallow it.)"""


STOP_FLAG = threading.Event()


def _install_stop_hooks():
    """Every mouse / keyboard action of the bot first checks STOP_FLAG. Releasing actions (keyUp / mouseUp) stay allowed."""
    for name in ("press", "moveTo", "moveRel", "click", "doubleClick", "rightClick", "keyDown", "mouseDown",
                 "scroll", "dragTo", "write", "typewrite", "hotkey", "screenshot"):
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


def _install_sleep_hook():
    """time.sleep inside job threads (name starts with "job") is cut into 0.2 s pieces and raises StopNow as soon as
    Delete / stop was pressed - so even long waits (18-25 s loading waits) end at once."""
    orig = time.sleep
    if getattr(orig, "_solauto_wrapped", False):
        return

    def sleep(sec):
        try:
            job = threading.current_thread().name.startswith("job")
        except Exception:
            job = False
        if not job:
            return orig(sec)
        end = time.time() + float(sec)
        while True:
            if STOP_FLAG.is_set():
                raise StopNow()
            left = end - time.time()
            if left <= 0:
                return
            orig(min(0.2, left))
    sleep._solauto_wrapped = True
    time.sleep = sleep


_install_sleep_hook()

MODULES = ["helpdesk", "register_all", "nav_test", "enhance_once",
           "enhance_loop", "dismantle_once", "revive", "round_runner"]
CONFIG = os.path.join(BASE, "config.json")
GUI_VERSION = "40"            # bump = every running control window restarts itself through the auto update
LOG = os.path.join(BASE, "bot_log.txt")
UI_SETTINGS = os.path.join(BASE, "gui_settings.json")
RESUME_FILE = os.path.join(BASE, "resume_after_restart.json")
LAST_JOB_FILE = os.path.join(BASE, "last_job.json")          # what was running (removed when the user pressed stop)
NO_INSERT_FILE = os.path.join(BASE, "no_insert.txt")           # exists = the Insert key does not start anything
NO_AUTOSTART_FILE = os.path.join(BASE, "no_autostart.txt")   # exists = Windows start-up launch switched off
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def set_autostart(on):
    """Windows start-up entry (current user, no admin needed): the program starts by itself after a reboot."""
    try:
        import winreg
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE)
        if on:
            winreg.SetValueEx(k, "SolAuto", 0, winreg.REG_SZ, '"%s" --boot' % sys.executable)
        else:
            try:
                winreg.DeleteValue(k, "SolAuto")
            except FileNotFoundError:
                pass
        winreg.CloseKey(k)
        return True
    except Exception:
        return False


def forget_last_job():
    try:
        os.remove(LAST_JOB_FILE)
    except Exception:
        pass


def recover_last_job_from_log(max_age_h=12):
    """last_job.json is missing (the hunt was started by an older program version that never wrote it). If bot_log.txt shows a hunt
    started within the last hours and no STOP line after it, the user never stopped it -> write last_job.json again so that the
    resume / safety net can continue it (v40: PC1-9 stayed idle for hours after update restarts)."""
    try:
        if os.path.exists(LAST_JOB_FILE):
            return None
        size = os.path.getsize(LOG)
        with open(LOG, "rb") as f:
            f.seek(max(0, size - 600000))
            data = f.read().decode("utf-8", "replace")
        mode, when, stopped = None, None, False
        for line in data.splitlines():
            m = re.match(r"\[(\d\d)-(\d\d) (\d\d):(\d\d):(\d\d)\] (.*)", line)
            if not m:
                continue
            txt = m.group(6)
            if txt.startswith("JOB MODE: "):
                mm = re.match(r"JOB MODE: (\w+) ", txt)
                if mm:
                    mode, stopped = mm.group(1), False
                    when = tuple(int(x) for x in m.groups()[:5])
            elif txt.startswith("STOP: "):
                stopped = True
        if not mode or stopped or mode not in ("run", "here", "collect", "tour", "quest"):
            return None
        now = time.time()
        lt = time.localtime(now)
        ts = time.mktime((lt.tm_year, when[0], when[1], when[2], when[3], when[4], 0, 0, -1))
        if ts > now + 86400:
            ts = time.mktime((lt.tm_year - 1, when[0], when[1], when[2], when[3], when[4], 0, 0, -1))
        if now - ts > max_age_h * 3600 or ts > now + 300:
            return None
        with open(LAST_JOB_FILE, "w", encoding="utf-8") as f:
            json.dump({"hunt": mode, "ts": now, "from_log": True}, f)
        try:
            with open(LOG, "a", encoding="utf-8") as f:
                f.write("[%s] last_job.json was missing -> restored '%s' from the log (hunt started %d min ago, no stop since)\n" % (
                    time.strftime("%m-%d %H:%M:%S"), mode, int((now - ts) / 60)))
        except Exception:
            pass
        return mode
    except Exception:
        return None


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
        for sub in ("keywords", "priority", "box_tpl", "weight_digits", "gold_digits2", "shop_tpl", "ground_rows"):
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

ALLOWED = re.compile(r"^(?:[A-Za-z0-9_]+\.py|priority_stats\.txt|(?:keywords|priority|box_tpl|weight_digits|gold_digits2|shop_tpl|ground_rows)/[A-Za-z0-9_\-]+\.png)$")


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


class _UiWriter:
    """Sends print() text of a test job into a text box of the window."""
    def __init__(self, app, box):
        self.app, self.box = app, box

    def write(self, text):
        if text:
            self.app.root.after(0, lambda t=text: self.app.tappend(self.box, t))

    def flush(self):
        pass


class App:
    def __init__(self, root):
        self.root = root
        # ttk buttons keep the keyboard focus after a click and then Space / Enter "press" them again: take the focus away
        def _drop_focus(e):
            try:
                e.widget.winfo_toplevel().focus_set()
            except Exception:
                pass
        for cls in ("TButton", "TCheckbutton", "TRadiobutton", "Button", "Checkbutton", "Radiobutton"):
            try:
                root.bind_class(cls, "<ButtonRelease-1>", _drop_focus, add="+")
            except Exception:
                pass

        def _nofocus(w):
            try:
                if w.winfo_class() in ("TButton", "TCheckbutton", "TRadiobutton", "Button", "Checkbutton", "Radiobutton"):
                    w.configure(takefocus=0)
            except Exception:
                pass
            for c in w.winfo_children():
                _nofocus(c)
        self._nofocus_all = lambda: _nofocus(root)
        root.after(1500, self._nofocus_all)
        root.after(6000, self._nofocus_all)
        for cls in ("Button", "Checkbutton", "Radiobutton"):      # Space / Enter must never "press" a button by itself
            try:
                root.option_add("*%s.takefocus" % cls, 0)
            except Exception:
                pass
        root.title("솔 인챈트 자동화")
        root.geometry("780x1130")
        root.resizable(False, False)
        s = {"collect": True, "dismantle": True, "leftover": False, "min": 3.0, "max": 3.0, "src": "", "url": "", "pos": "", "limit": 0, "auto": True, "lv_norm": 5, "lv_pri2": 5, "unstar_high": False}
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
        self.v_url = tk.StringVar(value=read_update_url() or (s.get("url", "") or "").strip() or DEFAULT_UPDATE_URL)
        try:                                       # keep the address in update.dat (scrambled), never in the readable settings
            with open(os.path.join(BASE, UPDATE_DAT), "w", encoding="utf-8") as _f:
                _f.write(_obf(self.v_url.get().strip()))
        except Exception:
            pass
        self.exe_name = str(s.get("exe_name", "") or DEFAULT_EXE_NUMBER)
        self.v_auto = tk.BooleanVar(value=True)      # automatic update + restart is always on (no question, no switch)
        self.v_lvn = tk.IntVar(value=5)      # fixed: everything is enhanced up to +5 at most
        self.v_lvp = tk.IntVar(value=5)
        self.v_unstar = tk.BooleanVar(value=bool(s.get("unstar_high", False)))
        self.v_farm_text = tk.StringVar(value=str(s.get("farm_grounds", "28, 29, 31, 32, 39")))
        self.v_low_man = tk.StringVar(value=str(s.get("nine_low_man", 10)))
        self.v_tgt_man = tk.StringVar(value=str(s.get("nine_target_man", 100)))
        self.v_heal_on = tk.BooleanVar(value=bool(s.get("heal_on", True)))
        self.v_heal_pct = tk.StringVar(value=str(s.get("heal_pct5070", "50-70")))
        self.v_heal_n = tk.StringVar(value=str(s.get("heal_presses", 3)))
        self.v_ret_grounds = tk.StringVar(value=str(s.get("return_grounds47", "47")))
        _rg = [x for x in str(s.get("return_grounds47", "47")).replace("번", " ").replace(",", " ").split() if x.isdigit()]
        self.v_ret_slots = [tk.StringVar(value=(_rg[i] if i < len(_rg) else "")) for i in range(5)]
        self.v_tour_a = tk.StringVar(value=str(s.get("tour_a", "")))
        self.v_tour_b = tk.StringVar(value=str(s.get("tour_b", "")))
        self.v_tour_min = tk.StringVar(value=str(s.get("tour_min", "15")))
        self.v_tour_max = tk.StringVar(value=str(s.get("tour_max", "25")))
        self.v_enh_lv = tk.IntVar(value=int(s.get("enh_lv", 5) or 5))
        self.v_enh_cnt = tk.IntVar(value=int(s.get("enh_cnt", 1) or 1))
        self.v_quest_row = tk.IntVar(value=int(s.get("quest_row", 1) or 1))
        self.v_main_fixed = tk.BooleanVar(value=bool(s.get("main_fixed", False)))
        self.v_hunt_lo = tk.StringVar(value=str(s.get("hunt_min", "3")))
        self.v_hunt_hi = tk.StringVar(value=str(s.get("hunt_max", "5")))
        _sg = [x for x in str(s.get("sub_ground47", "47")).replace("번", " ").replace(",", " ").split() if x.isdigit()]
        self.v_sub_slots = [tk.StringVar(value=(_sg[i] if i < len(_sg) else "")) for i in range(3)]
        self.v_sub_ground = tk.StringVar(value=", ".join(_sg))
        self.v_farm_dis = tk.BooleanVar(value=bool(s.get("farm_dis", True)))
        self.test_busy = False
        self._deadline_override = None
        self.restart_n = 0
        self.hunt_mode = None                      # "run" / "here" while a hunt-only job runs
        self.upd_state = ("확인중", time.time())      # shown left of the banner on the small bar: 최신 / 누락 / 실패
        self._user_stop = False                    # the user pressed stop / Delete
        self._rehunt = None                        # an update replaced job code: restart the job with this mode
        self._sub_wait = None                      # {"mode", "until"}: paused on purpose so the user can check the sub character
        self.resume = self.read_resume()
        self.pos = s.get("pos", "")
        self.running = False
        self.stop_event = threading.Event()
        self.thread = None
        self.status = tk.StringVar(value="멈춤")

        pad = {"padx": 14, "pady": 5}
        self.nb = ttk.Notebook(root)
        self.nb.pack(fill="both", expand=True)
        self.mini = None
        topbar = tk.Frame(root)
        topbar.pack(fill="x", before=self.nb)
        tk.Button(topbar, text="▼ 작게 보기 (눌러서 작은 버튼 창으로)", font=("맑은 고딕", 13, "bold"), bg="#455a64", fg="white",
                  height=2, command=self.go_mini).pack(side="left", fill="x", expand=True, padx=4, pady=3)
        tk.Button(topbar, text="📋 로그 복사", font=("맑은 고딕", 13, "bold"), bg="#ef6c00", fg="white",
                  height=2, command=self.copy_log).pack(side="left", padx=4, pady=3)
        self._lu_win = None
        self.v_ins = tk.BooleanVar(value=not os.path.exists(NO_INSERT_FILE))
        tk.Checkbutton(topbar, text="Insert 키로\n시작", variable=self.v_ins, command=self.toggle_ins,
                       font=("맑은 고딕", 10, "bold")).pack(side="left", padx=4, pady=3)
        self.v_boot = tk.BooleanVar(value=not os.path.exists(NO_AUTOSTART_FILE))
        tk.Checkbutton(topbar, text="윈도우 켜질 때\n자동 실행", variable=self.v_boot, command=self.toggle_boot,
                       font=("맑은 고딕", 10, "bold")).pack(side="left", padx=4, pady=3)
        tk.Button(topbar, text="📤 로그\n보내기", font=("맑은 고딕", 11, "bold"), bg="#00897b", fg="white",
                  command=self.log_send_now).pack(side="left", padx=4, pady=3)
        tk.Button(topbar, text="☁ 로그 올리기\n설정", font=("맑은 고딕", 10, "bold"), bg="#37474f", fg="white",
                  command=self.log_upload_setup).pack(side="left", padx=4, pady=3)
        try:
            import log_upload
            log_upload.start()
        except Exception:
            pass
        main = ttk.Frame(self.nb)
        self.nb.add(main, text="  고급: 메인  ")
        fp = ttk.LabelFrame(main, text="창 위치 (이 조작창을 화면 모서리로 옮김)")
        fp.pack(fill="x", **pad)
        rp = ttk.Frame(fp)
        rp.pack(anchor="w", padx=10, pady=4)
        for label, corner in (("왼쪽 위", "lt"), ("왼쪽 아래", "lb"), ("오른쪽 위", "rt"), ("오른쪽 아래", "rb")):
            ttk.Button(rp, text=label, width=11,
                       command=lambda c=corner: self.move_to(c)).pack(side="left", padx=(0, 6))

        f1 = ttk.LabelFrame(main, text="할 일 (체크하면 켜짐)")
        f1.pack(fill="x", **pad)
        ttk.Checkbutton(f1, text="수집  (등록 / 강화)", variable=self.v_collect,
                        command=self.save).pack(anchor="w", padx=10, pady=3)
        ttk.Checkbutton(f1, text="분해  (가방 다중 분해: 일반+고급만)", variable=self.v_dismantle,
                        command=self.save).pack(anchor="w", padx=10, pady=3)
        ttk.Checkbutton(f1, text="    분해만 할 때: 수집 등록 가능 아이템도 분해",
                        variable=self.v_leftover, command=self.save).pack(anchor="w", padx=10, pady=3)

        fl = ttk.LabelFrame(main, text="강화 한도 (+ 몇 강까지 올릴지)")
        fl.pack(fill="x", **pad)
        r1 = ttk.Frame(fl)
        r1.pack(anchor="w", padx=10, pady=(4, 0))
        ttk.Label(r1, text="일반 칸      ").pack(side="left")
        for n in (3, 4, 5):
            ttk.Radiobutton(r1, text="%d강" % n, value=n, variable=self.v_lvn,
                            command=self.on_levels).pack(side="left", padx=(0, 10))
        r2 = ttk.Frame(fl)
        r2.pack(anchor="w", padx=10, pady=(2, 0))
        ttk.Label(r2, text="중요 칸      ").pack(side="left")
        for n in (4, 5, 6, 7):
            ttk.Radiobutton(r2, text="%d강" % n, value=n, variable=self.v_lvp,
                            command=self.on_levels).pack(side="left", padx=(0, 10))
        ttk.Label(fl, text="중요 칸 = 대미지 리덕션 / 방어력 / 회복량 / 원거리 대미지 / 무기 대미지 / DEX / 회피.  (7강은 주문서가 아주 많이 들어요)",
                  foreground="#555", wraplength=490, justify="left").pack(anchor="w", padx=10, pady=(2, 6))

        f2 = ttk.LabelFrame(main, text="확인 간격 (분)")
        f2.pack(fill="x", **pad)
        row = ttk.Frame(f2)
        row.pack(anchor="w", padx=10, pady=6)
        ttk.Label(row, text="최소").pack(side="left")
        e1 = ttk.Entry(row, textvariable=self.v_min, width=6)
        e1.pack(side="left", padx=(4, 14))
        ttk.Label(row, text="최대").pack(side="left")
        e2 = ttk.Entry(row, textvariable=self.v_max, width=6)
        e2.pack(side="left", padx=(4, 14))
        e1.bind("<FocusOut>", lambda e: self.save())
        e2.bind("<FocusOut>", lambda e: self.save())

        row2 = ttk.Frame(f2)
        row2.pack(anchor="w", padx=10, pady=(0, 6))
        ttk.Label(row2, text="사용 시간 제한").pack(side="left")
        e5 = ttk.Entry(row2, textvariable=self.v_limit, width=6)
        e5.pack(side="left", padx=(4, 4))
        ttk.Label(row2, text="시간").pack(side="left")
        ttk.Label(f2, text="간격: 같게 쓰면 그 간격 그대로, 다르게 쓰면 그 사이 랜덤.   사용 시간 제한: 0 = 제한 없음, [시작]을 누른 때부터 계산해서 시간이 되면 자동으로 멈춤.",
                  foreground="#555", wraplength=490, justify="left").pack(anchor="w", padx=10, pady=(0, 6))
        e5.bind("<FocusOut>", lambda e: self.save())

        if FROZEN:
            f4 = ttk.LabelFrame(main, text="업데이트")
            f4.pack(fill="x", **pad)
            ttk.Checkbutton(f4, text="묻지 않고 자동으로 업데이트 받기 - 항상 켜짐 (조작창이 바뀌면 스스로 껐다 켜고 이어서 시작)",
                            variable=self.v_auto, state="disabled").pack(anchor="w", padx=10, pady=(0, 6))

        f3 = ttk.Frame(main)
        f3.pack(fill="x", **pad)
        self.btn = tk.Button(f3, text="시작", font=("맑은 고딕", 14, "bold"), bg="#2e7d32", fg="white",
                             height=2, command=self.toggle)
        self.btn.pack(side="left", fill="x", expand=True)
        tk.Button(f3, text="지금 한 번만", font=("맑은 고딕", 11), height=2,
                  command=self.once).pack(side="left", padx=(8, 0))
        tk.Button(f3, text="프로그램\n다운로드", font=("맑은 고딕", 10, "bold"), height=2, bg="#1565c0", fg="white",
                  command=self.manual_download).pack(side="left", padx=(8, 0))

        ttk.Label(main, textvariable=self.status, font=("맑은 고딕", 10, "bold")).pack(anchor="w", padx=14)
        self.logbox = tk.Text(main, height=10, state="disabled", font=("Consolas", 9), bg="#111", fg="#ddd")
        self.logbox.pack(fill="both", expand=True, padx=14, pady=(2, 10))
        ttk.Label(main, text="돌아가는 동안 마우스와 키보드를 건드리지 마세요.  (즉시 멈추기: 키보드 Delete)", foreground="#b71c1c").pack(pady=(0, 6))
        self.build_test_pages()
        threading.Thread(target=self.watch_delete_key, daemon=True).start()
        self.poll_log()
        if self.pos in ("lt", "lb", "rt", "rb"):          # restore last corner (clamped to this computer's screen)
            self.root.after(200, lambda: self.move_to(self.pos, warn=False))
        if FROZEN:
            self.root.after(500, self.do_update)
            self.root.after(2500, self.ensure_numbered_exe)
            self.root.after(3000, self.maybe_resume)
            self.root.after(4000, self.boot_start)
            threading.Thread(target=lambda: set_autostart(not os.path.exists(NO_AUTOSTART_FILE)), daemon=True).start()
            self.t0 = time.time()
            self.root.after(300000, self.idle_update)
            self.root.after(3000, self.idle_untop)

    def ensure_numbered_exe(self):
        """The .exe is started under a number name (default 3679.exe) so it is easy to find. A copy with that name is made next to
        the original (the original is not touched, so old shortcuts keep working) and the program restarts from the copy."""
        if not FROZEN:
            return False
        try:
            num = re.sub(r"\D", "", self.exe_name) or DEFAULT_EXE_NUMBER
            cur = os.path.abspath(sys.executable)
            target = os.path.join(os.path.dirname(cur), num + ".exe")
            if os.path.normcase(cur) == os.path.normcase(target):
                return False
            if not os.path.exists(target) or os.path.getsize(target) != os.path.getsize(cur):
                shutil.copy2(cur, target)
                self.ulog("numbered exe created: " + target)
            if self.running or self.test_busy:
                return False                      # later, when nothing is running
            self.status.set("프로그램 이름을 %s.exe 로 바꿔서 다시 켜는 중..." % num)
            return self.restart_app(resume_loop=False, exe=target)
        except Exception as e:
            self.ulog("numbered exe failed: %s" % e)
            return False

    def log_send_now(self):
        """The 'send log' button: uploads this computer's log right now so Claude can read it."""
        try:
            import log_upload
            if not log_upload.get_token():
                self.log_upload_setup()
                return
            self.status.set("로그를 보내는 중...")
            self.root.update_idletasks()
            r = log_upload.upload_once()
            if r == "ok":
                log_upload.upload_shot()
            self.status.set("로그 보내기: " + ("성공 (%s)" % log_upload.pc_id() if r == "ok" else r))
            tk.messagebox.showinfo("로그 보내기", ("보냈어요! (%s)\nClaude에게 \"로그 보냈어\"라고 말해 주세요." % log_upload.pc_id()) if r == "ok" else "결과: %s" % r)
        except Exception as e:
            tk.messagebox.showerror("로그 보내기", "실패: %r" % (e,))

    def log_upload_setup(self):
        """Paste the GitHub token once: from then on this computer uploads its log to the private log repository every 5 minutes."""
        try:
            import log_upload
        except Exception as e:
            try:
                tk.messagebox.showerror("로그 올리기", "기능을 불러오지 못했어요: %r\n(자동 업데이트가 끝난 뒤 다시 눌러 보세요)" % (e,))
            except Exception:
                pass
            return
        try:
            old = self._lu_win
            if old is not None and old.winfo_exists():
                old.lift()
                return
        except Exception:
            pass
        w = tk.Toplevel(self.root)
        self._lu_win = w
        w.title("로그 올리기 설정")
        w.geometry("560x300+200+200")
        try:
            w.attributes("-topmost", True)
        except Exception:
            pass
        have = bool(log_upload.get_token())
        tk.Label(w, text=("이미 토큰이 저장돼 있어요. 바꾸려면 새 토큰을 붙여넣으세요.\n" if have else "")
                 + "GitHub 토큰(github_pat_ 로 시작)을 아래 칸에 붙여넣고 [저장]을 누르세요.",
                 font=("맑은 고딕", 11), justify="left").pack(padx=14, pady=(14, 6), anchor="w")
        ent = tk.Entry(w, show="*", font=("맑은 고딕", 12))
        ent.pack(fill="x", padx=14, pady=6)
        tk.Label(w, text="이 컴퓨터 이름(번호) - 예: 3  (로그 파일 이름에 붙어요):", font=("맑은 고딕", 10)).pack(padx=14, anchor="w")
        ent_n = tk.Entry(w, font=("맑은 고딕", 12), width=12)
        ent_n.pack(padx=14, pady=4, anchor="w")
        ent_n.insert(0, log_upload.get_name())
        out = tk.Label(w, text="", font=("맑은 고딕", 11, "bold"), fg="#1565c0", wraplength=520, justify="left")
        out.pack(padx=14, pady=6, anchor="w")

        def paste_it(event=None):
            try:
                ent.insert("insert", w.clipboard_get().strip())
            except Exception:
                pass
            return "break"
        ent.bind("<Control-v>", paste_it)
        ent.bind("<Control-V>", paste_it)

        def save():
            t = ent.get().strip()
            try:
                log_upload.save_name(ent_n.get())
            except Exception:
                pass
            if not t:
                if have:
                    t = log_upload.get_token()
                else:
                    out.config(text="칸이 비어 있어요. 토큰을 붙여넣어 주세요.", fg="#c62828")
                    return
            out.config(text="저장하고 올려보는 중...", fg="#1565c0")
            w.update_idletasks()
            try:
                log_upload.save_token(t)
                r = log_upload.upload_once()
                log_upload.start()
            except Exception as e:
                r = "실패: %r" % (e,)
            if r == "ok":
                out.config(text="ok - 성공! 이후 5분마다 자동으로 올라가요. 이 창은 닫아도 돼요.", fg="#2e7d32")
            else:
                out.config(text="결과: %s" % r, fg="#c62828")
        tk.Button(w, text="저장", font=("맑은 고딕", 12, "bold"), bg="#2e7d32", fg="white", command=save).pack(pady=8, ipadx=24)
        ent.focus_set()

    def idle_update(self):
        """Every 5 minutes while NOTHING is running: fetch updates and restart by itself if this window changed.
        (While a round / test runs nothing is touched; the loop checks between its rounds.)"""
        try:
            if self._sub_wait:                          # paused on purpose for the sub-character check: do not restart now
                self.root.after(5 * 60 * 1000, self.idle_update)
                return
            if time.time() - self.t0 > 600:
                self.restart_n = 0                      # the last restart worked: allow the next update to restart again
            hm = getattr(self, "hunt_mode", None)
            if self.v_auto.get() and self.running and hm and not self._user_stop and not self._rehunt:
                # a hunt-only job is running: update anyway, then restart the program (or only the job) and continue it
                self.last_done = []
                if self.auto_update() == "restart":
                    self.status.set("업데이트돼서 다시 켜고 사냥을 이어 갑니다...")
                    STOP_FLAG.set()
                    self.stop_event.set()
                    if self.restart_app(resume_loop=False, hunt=hm):
                        return
                elif any(f.endswith(".py") or "/" in f for f in self.last_done):
                    self.ulog("auto update: job code changed -> restarting the hunting job")
                    self._rehunt = hm
                    self.status.set("업데이트돼서 사냥 작업을 다시 시작합니다...")
                    STOP_FLAG.set()
                    self.stop_event.set()
            elif self.v_auto.get() and not self.running and not self.test_busy:
                # safety net: nothing runs, but the user never pressed stop (last_job.json still exists) -> the hunt died or was
                # lost in an update restart: continue it now (this is what left every PC idle for hours)
                try:
                    if not self._user_stop and "--boot" not in sys.argv:
                        recover_last_job_from_log()
                    with open(LAST_JOB_FILE, "r", encoding="utf-8") as f:
                        lj = json.load(f)
                    lm = lj.get("hunt")
                    if isinstance(lm, str) and lm and "--boot" not in sys.argv and not self._user_stop and not getattr(self, "_sub_wait", False):
                        self.ulog("START REASON: safety net - nothing was running but the user never pressed stop (last job '%s') -> continuing it" % lm)
                        self.status.set("멈춰 있어서 사냥을 다시 시작합니다")
                        self.run_test(self.tlog_h, self._job_hunt, lm)
                        self.root.after(300000, self.idle_update)
                        return
                    if time.time() - getattr(self, "_idle_why_t", 0) > 1800:
                        self._idle_why_t = time.time()
                        self.ulog("idle: nothing runs and the safety net did not start it (last job '%s'; user_stop=%s; sub_wait=%s; boot=%s)" % (
                            lm, self._user_stop, bool(getattr(self, "_sub_wait", None)), "--boot" in sys.argv))
                except Exception as e:
                    # diagnosis (v39): say why the safety net did not start anything (at most every 30 min)
                    try:
                        if time.time() - getattr(self, "_idle_why_t", 0) > 1800:
                            self._idle_why_t = time.time()
                            self.ulog("idle: nothing runs and the safety net did not start it (last_job.json: %s; user_stop=%s; sub_wait=%s; boot=%s)" % (
                                "unreadable/missing (%s)" % type(e).__name__, self._user_stop, bool(getattr(self, "_sub_wait", None)), "--boot" in sys.argv))
                    except Exception:
                        pass
                if self.ensure_numbered_exe():
                    return
                if self.auto_update() == "restart":
                    self.status.set("조작창이 업데이트돼서 다시 켜는 중...")
                    if self.restart_app(resume_loop=False):
                        return
        except Exception:
            pass
        self.root.after(300000, self.idle_update)

    def learn_main_now(self):
        """The character that is in front right now becomes the MAIN character (the program switches back to it)."""
        try:
            import revive
            from bot import find_game_window
            w = find_game_window()
            if w is None:
                self.status.set("게임 창을 못 찾았어요")
                return
            revive.learn_main(w, lambda t: self.ulog(t), force=True)
            self.v_main_fixed.set(True)
            self.status.set("지금 앞에 있는 캐릭터를 메인으로 기억하고 고정했어요 (어떤 캐릭터에서 시작해도 이 캐릭터로 돌아가요)")
        except Exception as e:
            self.status.set("메인 캐릭터 기억 실패: %s" % e)

    def idle_untop(self):
        """While nothing runs (stopped): keep the game window and this program's windows from staying 'always on top'."""
        try:
            if not self.running and not self.test_busy:
                import keyfocus
                keyfocus.release_topmost()
                for w in (self.root, self.mini):
                    try:
                        if w is not None and w.winfo_exists():
                            w.attributes("-topmost", False)
                    except Exception:
                        pass
        except Exception:
            pass
        self.root.after(3000, self.idle_untop)

    def copy_log(self):
        """Copy the log of the tab that is in front (or the hunting log from the small bar) to the clipboard."""
        try:
            def texts(w, out):
                if isinstance(w, tk.Text):
                    out.append(w)
                for c in w.winfo_children():
                    texts(c, out)
            boxes = []
            if self.mini is not None and self.mini.winfo_exists() and self.mini.winfo_viewable():
                boxes = [self.tlog_h]
            else:
                texts(self.nb.nametowidget(self.nb.select()), boxes)
            parts = []
            for b in boxes:
                t = b.get("1.0", "end").strip()
                if t:
                    parts.append(t)
            txt = "\n".join(parts)
            lines = txt.splitlines()
            txt = "\n".join(lines[-400:])
            try:                                    # also the program's own record (why a job started, updates, boot ...)
                with open(LOG, "r", encoding="utf-8", errors="replace") as f:
                    rec = [l.rstrip() for l in f.read().splitlines() if "START REASON" in l or "boot:" in l or "auto update" in l
                           or "Insert" in l or "sub check" in l][-40:]
                if rec:
                    txt += "\n\n=== 프로그램 기록 (시작 이유 등) ===\n" + "\n".join(rec)
            except Exception:
                pass
            if not txt:
                self.status.set("복사할 로그가 없어요")
                return
            self.root.clipboard_clear()
            self.root.clipboard_append(txt)
            self.root.update()
            self.status.set("로그 %d줄을 복사했어요 - 붙여넣기(Ctrl+V) 하세요" % len(txt.splitlines()))
        except Exception as e:
            self.status.set("로그 복사 실패: %s" % e)

    def go_mini(self):
        """Hide the big window and show a small always-on-top bar: start / start here / stop / status / back to big."""
        try:
            self.root.update_idletasks()
            x, y = self.root.winfo_x(), self.root.winfo_y()
            if self.mini is None or not self.mini.winfo_exists():
                m = tk.Toplevel(self.root)
                m.title("솔 자동화 (작게)")
                m.resizable(False, False)
                topf = tk.Frame(m)
                topf.pack(fill="x", padx=6, pady=(6, 0))
                self.upd_box = tk.Label(topf, text="확인중", font=("맑은 고딕", 15, "bold"), bg="#757575", fg="white", width=6, justify="center")
                self.upd_box.pack(side="left", fill="y", padx=(0, 4))
                self.banner = tk.Label(topf, text="■ 정지됨", font=("맑은 고딕", 34, "bold"), bg="#b71c1c", fg="white", pady=6)
                self.banner.pack(side="left", fill="x", expand=True)
                self.banner_sub = tk.Label(m, text="", font=("맑은 고딕", 13, "bold"), bg="#b71c1c", fg="white")
                self.banner_sub.pack(fill="x", padx=6, pady=(0, 2))
                self.panel_img = tk.Label(m, bg="#111111")
                self.panel_img.pack(fill="x", padx=6, pady=(2, 0))
                self.panel_txt = tk.Label(m, text="캐릭터 화면 확인 중...", font=("맑은 고딕", 14, "bold"), bg="#455a64", fg="white")
                self.panel_txt.pack(fill="x", padx=6, pady=(0, 2))
                if not getattr(self, "_panel_on", False):
                    self._panel_on = True
                    self.root.after(800, self.panel_tick)
                if not getattr(self, "_banner_on", False):
                    self._banner_on = True
                    self.root.after(300, self.banner_tick)
                bf = tk.Frame(m)
                bf.pack(fill="x", padx=6, pady=(6, 2))
                F = ("맑은 고딕", 13, "bold")
                items = (
                    ("▶ 사냥 시작", "#2e7d32", lambda: self.run_test(self.tlog_h, self._job_hunt, "run")),
                    ("▶ 여기서 사냥", "#1565c0", lambda: self.run_test(self.tlog_h, self._job_hunt, "here")),
                    ("▶ 여기서 수집", "#00838f", lambda: self.run_test(self.tlog_h, self._job_hunt, "collect")),
                    ("▶ 순회 수집", "#6a1b9a", lambda: self.run_test(self.tlog_h, self._job_hunt, "tour")),
                    ("▶ 퀘스트 사냥", "#ef6c00", lambda: self.run_test(self.tlog_h, self._job_hunt, "quest")),
                    ("■ 중지", "#c62828", self.stop_now),
                    ("▲ 크게", "#455a64", self.go_big),
                )
                for k, (txt, col, cmd) in enumerate(items):
                    tk.Button(bf, text=txt, font=F, bg=col, fg="white", width=13, height=2,
                              command=cmd).grid(row=k // 3, column=k % 3, padx=3, pady=3, sticky="nsew")
                self.sub_btn = tk.Button(m, text="👁 부캐 확인 (5분 쉬기)", font=("맑은 고딕", 13, "bold"), bg="#1565c0", fg="white",
                                         height=2, command=self.sub_toggle)
                self.sub_btn.pack(fill="x", padx=9, pady=(0, 4))
                tk.Label(m, textvariable=self.status, font=("맑은 고딕", 11, "bold"), anchor="w", justify="left",
                         wraplength=520).pack(fill="x", padx=10, pady=(0, 6))
                mf = tk.Frame(m)
                mf.pack(fill="x", padx=9, pady=(0, 4))
                tk.Checkbutton(mf, text="🔒 메인 고정", variable=self.v_main_fixed, font=("맑은 고딕", 11, "bold"),
                               command=self.save).pack(side="left")
                tk.Button(mf, text="★ 지금 캐릭터 = 메인", font=("맑은 고딕", 11, "bold"), bg="#6a1b9a", fg="white",
                          command=self.learn_main_now).pack(side="left", fill="x", expand=True, padx=(8, 0))
                lf = tk.Frame(m)
                lf.pack(fill="x", padx=9, pady=(0, 8))
                tk.Button(lf, text="📤 로그 보내기 (Claude가 확인)", font=("맑은 고딕", 11, "bold"), bg="#00897b", fg="white",
                          command=self.log_send_now).pack(side="left", fill="x", expand=True, padx=(0, 4))
                tk.Button(lf, text="📋 로그 복사", font=("맑은 고딕", 11, "bold"), bg="#ef6c00", fg="white",
                          command=self.copy_log).pack(side="left", fill="x", expand=True)
                m.protocol("WM_DELETE_WINDOW", self.go_big)
                self.mini = m
            self.mini.geometry("+%d+%d" % (x, y))
            self.mini.deiconify()
            self.root.withdraw()
        except Exception as e:
            self.status.set("작게 보기 실패: %s" % e)
            try:
                self.root.deiconify()
            except Exception:
                pass

    def banner_tick(self):
        """Big colour banner on the small bar (readable even in a tiny thumbnail): orange = running, red = stopped."""
        try:
            if self.mini is None or not self.mini.winfo_exists():
                return
            run = bool(self.running or self.test_busy)
            sw = self._sub_wait
            if sw:
                left = int(sw["until"] - time.time())
                if left <= 0:
                    self.sub_resume()
                elif left > 3600:
                    self.banner.config(text="👁 부캐로 전환 중", bg="#1565c0")
                    self.banner_sub.config(text="작업을 멈추고 전환하고 있어요...", bg="#1565c0")
                    self.root.after(1000, self.banner_tick)
                    return
                else:
                    self.banner.config(text="👁 부캐 확인 중", bg="#1565c0")
                    self.banner_sub.config(text="남은 %d:%02d · 끝나면 메인으로 돌아가 사냥을 이어가요" % (left // 60, left % 60), bg="#1565c0")
                    self.sub_btn.config(text="▶ 지금 복귀 (메인으로)", bg="#2e7d32")
                    self.root.after(1000, self.banner_tick)
                    return
            try:
                self.sub_btn.config(text="👁 부캐 확인 (5분 쉬기)", bg="#1565c0")
            except Exception:
                pass
            try:
                st, ts = self.upd_state
                col_u = {"최신": "#2e7d32", "누락": "#c62828", "실패": "#ef6c00"}.get(st, "#757575")
                if st == "최신" and time.time() - ts > 900:           # no check for 15 minutes: do not claim "latest"
                    st, col_u = "확인지연", "#ef6c00"
                self.upd_box.config(text="%s\n%s" % (st, time.strftime("%H:%M", time.localtime(ts))), bg=col_u)
            except Exception:
                pass
            hm = getattr(self, "hunt_mode", None)
            name = {"run": "사냥", "here": "여기서 사냥", "collect": "여기서 수집", "tour": "순회 수집", "quest": "퀘스트 사냥"}.get(hm, "수집" if run and not hm else "")
            try:
                age = (time.time() - os.path.getmtime(os.path.join(BASE, "bot_log.txt"))) / 60.0
            except Exception:
                age = None
            if run and age is not None and age > 40:
                txt, col, sub = "⚠ 반응 없음", "#6a1b9a", "%s 중 · 마지막 기록 %d분 전" % (name or "작업", age)
            elif run:
                # the big banner names the mode in its own colour: orange = quest hunt, blue = hunt here, green = collect / tour
                txt, col = {"quest": ("▶ 퀘스트 사냥", "#ef6c00"), "here": ("▶ 여기서 사냥", "#1565c0"),
                            "run": ("▶ 여기서 사냥", "#1565c0"), "collect": ("▶ 여기서 수집", "#2e7d32"),
                            "tour": ("▶ 순회 수집", "#2e7d32")}.get(hm, ("▶ 돌아가는 중", "#ef6c00"))
                sub = "%s%s" % (name or "작업", (" · 마지막 활동 %d분 전" % age) if age is not None else "")
            else:
                txt, col, sub = "■ 정지됨", "#b71c1c", "시작하려면 아래 버튼 (Insert 키도 가능)"
            for w, t, f in ((self.banner, txt, 34), (self.banner_sub, sub, 13)):
                w.config(text=t, bg=col)
            self.banner_sub.config(bg=col)
        except Exception:
            pass
        try:
            self.root.after(1000, self.banner_tick)
        except Exception:
            pass

    def panel_tick(self):
        """The character panel (name / level / auto hunting) enlarged on the small bar + a dead / alive line."""
        try:
            if self.mini is not None and self.mini.winfo_exists() and self.mini.winfo_viewable():
                self._panel_update()
        except BaseException:
            pass
        try:
            self.root.after(3000, self.panel_tick)
        except Exception:
            pass

    def _panel_update(self):
        import base64
        import cv2
        import numpy as np
        from PIL import ImageGrab
        from bot import find_game_window
        import revive
        win = find_game_window()
        if win is None:
            self.panel_txt.config(text="게임 창을 못 찾았어요", bg="#455a64")
            return
        if getattr(win, "isMinimized", False) or win.left < -1000:
            self.panel_txt.config(text="게임 창이 최소화돼 있어요", bg="#455a64")
            return
        if not (self.running or self.test_busy) and not getattr(win, "isActive", False):
            return                                   # stopped and the game is behind other windows: keep the last picture
        g = ImageGrab.grab(bbox=(win.left, win.top, win.left + win.width, win.top + win.height))
        img = cv2.cvtColor(np.array(g), cv2.COLOR_RGB2BGR)
        n = cv2.resize(img, (1267, 722))
        crop = n[158:208, 95:500]
        big = cv2.resize(crop, (610, int(crop.shape[0] * 610 / crop.shape[1])), interpolation=cv2.INTER_CUBIC)
        ok, png = cv2.imencode(".png", big)
        if ok:
            self._panel_photo = tk.PhotoImage(data=base64.b64encode(png.tobytes()))
            self.panel_img.config(image=self._panel_photo)
        if revive.dead_screen(n):
            self.panel_txt.config(text="⚠ 지금 캐릭터가 죽어 있어요", bg="#b71c1c")
        elif revive.companion_dead(n):
            self.panel_txt.config(text="⚠ 보조 캐릭터가 죽어 있어요", bg="#b71c1c")
        else:
            self.panel_txt.config(text="사망 없음 (정상)", bg="#2e7d32")

    def sub_toggle(self):
        """One button: pause the hunt, switch to the sub character for 5 minutes so the user can look / do things,
        then come back to the main character and continue the same hunt (press again = come back right now)."""
        if self._sub_wait:
            self.sub_resume()
            return
        mode = getattr(self, "hunt_mode", None)
        if not (self.running or self.test_busy) or not mode:
            self.status.set("사냥(사냥/여기서 사냥/여기서 수집)이 돌고 있을 때만 쓸 수 있어요")
            return
        self._sub_wait = {"mode": mode, "until": time.time() + 24 * 3600}     # real end time is set once the switch is done
        self._user_stop = True
        self._rehunt = None
        STOP_FLAG.set()
        self.stop_event.set()
        self.status.set("부캐 확인: 작업을 잠깐 멈추고 부캐로 전환하는 중...")
        threading.Thread(target=self._sub_switch, name="subcheck", daemon=True).start()

    def _sub_switch(self):
        sw = self._sub_wait
        try:
            t0 = time.time()
            while (self.running or self.test_busy) and time.time() - t0 < 40:
                time.sleep(0.3)
            if self._sub_wait is not sw:
                return                                          # cancelled (Delete / stop)
            STOP_FLAG.clear()
            self.stop_event.clear()
            from bot import find_game_window
            import revive
            win = find_game_window()
            if win is not None:
                if revive.switch_character(win, self.ulog):
                    time.sleep(2.5)
                    revive.learn_other(win, self.ulog)             # first time: remember how the sub looks
            if self._sub_wait is sw:
                sw["until"] = time.time() + 5 * 60
                self.root.after(0, lambda: self.status.set("부캐 확인 시간이에요 (5분). 끝나면 자동으로 메인으로 돌아가요"))
        except BaseException as e:
            self.ulog("sub check failed: %s" % e)
            if self._sub_wait is sw:
                sw["until"] = time.time() + 5 * 60

    def sub_resume(self):
        sw, self._sub_wait = self._sub_wait, None
        if not sw:
            return
        self.status.set("메인으로 돌아가는 중...")
        threading.Thread(target=self._sub_back, args=(sw,), name="subcheck", daemon=True).start()

    def _sub_back(self, sw):
        """Main character in front again (if it is not clear which one is in front: one switch), then the same hunt."""
        try:
            STOP_FLAG.clear()
            from bot import find_game_window
            import revive
            from PIL import ImageGrab
            import cv2
            import numpy as np
            win = find_game_window()
            if win is not None:
                g = ImageGrab.grab(bbox=(win.left, win.top, win.left + win.width, win.top + win.height))
                n = cv2.resize(cv2.cvtColor(np.array(g), cv2.COLOR_RGB2BGR), (1267, 722))
                if revive.is_main(n) is not True:
                    revive.switch_character(win, self.ulog)
                    time.sleep(2.5)
        except BaseException as e:
            self.ulog("sub check: switching back failed: %s" % e)
        self._user_stop = False
        self.ulog("START REASON: the sub-character check time ended -> back to the main character and the hunt continues (%s)" % sw["mode"])
        self.root.after(0, lambda: self.run_test(self.tlog_h, self._job_hunt, sw["mode"]))

    def auto_mini(self):
        """A job started: shrink to the small bar by itself (the big window is only for setting things up)."""
        try:
            if self.root.state() == "normal" and (self.mini is None or not self.mini.winfo_viewable()):
                self.go_mini()
        except Exception:
            pass

    def go_big(self):
        try:
            if self.mini is not None and self.mini.winfo_exists():
                x, y = self.mini.winfo_x(), self.mini.winfo_y()
                self.mini.withdraw()
                self.root.geometry("+%d+%d" % (x, y))
            self.root.deiconify()
            self.root.lift()
        except Exception:
            pass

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

    # ------------------------------------------------------------ automatic update / restart
    def read_resume(self):
        """After an automatic restart: remember what to continue (and how many restarts happened in a row)."""
        try:
            with open(RESUME_FILE, "r", encoding="utf-8") as f:
                d = json.load(f)
            os.remove(RESUME_FILE)
        except Exception:
            return None
        age = time.time() - float(d.get("ts", 0))
        if age > 900:                                   # (was 180 s: a slow PC could start later than that and lose the hunt)
            self.ulog("resume: the restart note is %d s old -> NOT continuing the job" % int(age))
            return None
        self.restart_n = int(d.get("n", 1))
        return d

    def maybe_resume(self):
        d, self.resume = self.resume, None
        if not d:
            self.ulog("resume: nothing to continue after start (no usable restart note)")
        if not (d and (d.get("hunt") or d.get("loop"))) and not self.running and "--boot" not in sys.argv:
            # the restart note was lost or carried no job (chained restarts) but a hunt was running and the user never pressed stop
            try:
                if not getattr(self, "_user_stop", False):
                    recover_last_job_from_log()
                with open(LAST_JOB_FILE, "r", encoding="utf-8") as f:
                    lj = json.load(f)
                lm = lj.get("hunt")
                if isinstance(lm, str) and lm:
                    self.ulog("resume: no job in the restart note, but last_job.json says '%s' ran and was not stopped -> continuing it" % lm)
                    d = dict(d or {})
                    d["hunt"] = lm
            except Exception as e:
                self.ulog("resume: no job in the restart note and last_job.json could not be read (%s) -> nothing to continue" % type(e).__name__)
        if d and d.get("hunt") and not self.running:
            self.status.set("업데이트 후 다시 켜졌어요 - 사냥을 이어서 시작합니다")
            self.ulog("START REASON: the program was restarted by an update while a hunt ran -> continuing it (%s)" % d.get("hunt"))
            self.run_test(self.tlog_h, self._job_hunt, d.get("hunt"))
            return
        if d and d.get("loop") and not self.running:
            self._deadline_override = d.get("deadline")
            self.status.set("업데이트 후 다시 켜졌어요 - 이어서 시작합니다")
            self.start(loop=True)

    def toggle_ins(self):
        try:
            if self.v_ins.get():
                if os.path.exists(NO_INSERT_FILE):
                    os.remove(NO_INSERT_FILE)
            else:
                open(NO_INSERT_FILE, "w").write("off")
        except Exception:
            pass
        self.status.set("Insert 키로 시작: " + ("켬 (한 번 누르기)" if self.v_ins.get() else "끔"))

    def toggle_boot(self):
        on = bool(self.v_boot.get())
        try:
            if on:
                if os.path.exists(NO_AUTOSTART_FILE):
                    os.remove(NO_AUTOSTART_FILE)
            else:
                open(NO_AUTOSTART_FILE, "w").write("off")
        except Exception:
            pass
        ok = set_autostart(on) if FROZEN else True
        self.status.set(("윈도우 켜질 때 자동 실행: 켬" if on else "윈도우 켜질 때 자동 실행: 끔") + ("" if ok else " (설정 실패)"))

    def boot_start(self):
        """Started by Windows after a reboot (--boot): wait for the game window, then continue the last hunting job."""
        if "--boot" not in sys.argv or self.resume or self.running:
            return
        # the program only opens by itself after a reboot; the user presses start (the game may need things done first)
        self.status.set("부팅 후 자동으로 켜졌어요 - 게임 준비가 끝나면 시작 버튼을 눌러 주세요")
        self.ulog("boot: program opened by Windows -> waiting for the user to press start")
        return
        try:
            with open(LAST_JOB_FILE, "r", encoding="utf-8") as f:
                d = json.load(f)
        except Exception:
            d = {"hunt": "run"}                           # stopped by the user (or no record): start the normal hunt anyway
            self.ulog("boot: no running job recorded -> starting the normal hunt after the game window appears")
        self._boot_try = 0
        self.status.set("부팅 후 자동 실행 - 게임 창을 기다리는 중...")
        self._boot_wait(d.get("hunt") or "run")

    def _boot_wait(self, mode):
        if self.running or self.test_busy:
            return
        self._boot_try += 1
        try:
            from bot import find_game_window
            win = find_game_window()
        except Exception:
            win = None
        if win is None:
            if self._boot_try < 180:                      # up to 15 minutes (login / launcher takes time)
                self.root.after(5000, lambda: self._boot_wait(mode))
            else:
                self.ulog("boot: the game window did not appear in 15 minutes -> not starting")
            return
        if getattr(self, "_boot_seen", None) is None:     # window found: give the game 40 s to finish loading
            self._boot_seen = time.time()
            self.root.after(5000, lambda: self._boot_wait(mode))
            return
        if time.time() - self._boot_seen < 40:
            self.root.after(5000, lambda: self._boot_wait(mode))
            return
        self.ulog("boot: game window found -> continuing the last job (%s)" % mode)
        self.status.set("부팅 후 사냥을 이어서 시작합니다")
        self.run_test(self.tlog_h, self._job_hunt, "run" if mode in ("here", "collect") else mode)

    def ulog(self, text):
        try:
            with open(LOG, "a", encoding="utf-8") as f:
                f.write("[%s] %s\n" % (time.strftime("%m-%d %H:%M:%S"), text))
        except Exception:
            pass

    def auto_update(self):
        """No questions asked. Downloads changed files. Returns 'restart' when this control window itself was replaced."""
        url = self.v_url.get().strip()
        if not (FROZEN and url):
            return None
        changed, err = url_check(url)
        if err:
            self.ulog("auto update: " + err)
            self.upd_state = ("실패", time.time())
            return None
        if not changed:
            self.upd_state = ("최신", time.time())
            return None
        self.upd_state = ("누락", time.time())
        done, bad = url_apply(url, changed)
        if not bad:
            self.upd_state = ("최신", time.time())
        self.last_done = list(done)
        self.ulog("auto update: %d file(s) updated%s" % (len(done), (" / failed: " + ", ".join(bad)) if bad else ""))
        self.set_status("자동 업데이트 완료: %d개%s" % (len(done), (" / 실패 %d개" % len(bad)) if bad else ""))
        if "sol_gui.py" in done:
            if self.restart_n >= 3:
                self.ulog("auto update: too many restarts in a row -> not restarting (restart by hand)")
                return None
            return "restart"
        return None

    def manual_download(self):
        """Blue button: download every changed program file from GitHub right now and show exactly what happened."""
        if getattr(self, "_dl_busy", False):
            return
        self._dl_busy = True
        self.set_status("프로그램 다운로드 중...")

        def work():
            msg, restart = "", False
            try:
                url = self.v_url.get().strip() or DEFAULT_UPDATE_URL
                changed, err = url_check(url)
                if err:
                    msg = "다운로드 실패: " + err
                elif not changed:
                    self.upd_state = ("최신", time.time())
                    msg = "이미 최신입니다 (받을 파일 없음)"
                else:
                    done, bad = url_apply(url, changed)
                    msg = "다운로드 완료: %d개%s" % (len(done), (" / 실패 %d개: %s" % (len(bad), ", ".join(bad[:3]))) if bad else "")
                    restart = "sol_gui.py" in done
                    self.ulog("manual download: " + ", ".join(done[:10]) + (" ..." if len(done) > 10 else ""))
            except Exception as e:
                msg = "다운로드 실패: %r" % (e,)
            self._dl_busy = False

            def fin():
                self.set_status(msg)
                self.ulog("manual download: " + msg)
                if restart:
                    if FROZEN and not self.running and not self.test_busy:
                        self.status.set("조작창이 업데이트돼서 다시 켜는 중...")
                        self.restart_app(resume_loop=False)
                    else:
                        self.set_status(msg + " - 프로그램을 껐다 켜 주세요")
            self.root.after(0, fin)
        threading.Thread(target=work, daemon=True).start()

    def restart_app(self, resume_loop=False, deadline=None, exe=None, hunt=None):
        """Start a fresh copy of this program, then close this one."""
        pend = getattr(self, "resume", None)
        if pend and not hunt and not resume_loop:       # restarted again before the job was continued: pass the note on
            hunt = pend.get("hunt")
            resume_loop = bool(pend.get("loop"))
            deadline = deadline or pend.get("deadline")
        try:
            with open(RESUME_FILE, "w", encoding="utf-8") as f:
                json.dump({"ts": time.time(), "loop": bool(resume_loop), "deadline": deadline, "hunt": hunt, "v": 2, "n": self.restart_n + 1}, f)
            env = dict(os.environ)
            env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"      # the new copy must unpack itself (not reuse this one's temp folder)
            env.pop("_MEIPASS2", None)
            subprocess.Popen([exe or sys.executable], env=env, cwd=BASE, close_fds=True,
                             creationflags=0x00000008 | 0x00000200)   # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        except Exception as e:
            try:
                os.remove(RESUME_FILE)
            except Exception:
                pass
            self.status.set("자동으로 다시 켜지 못했어요 (%s). 직접 껐다 켜 주세요" % (e,))
            return False
        self.ulog("auto update: restarting the program")
        self.root.after(800, lambda: os._exit(0))
        return True

    def do_update(self, resume_loop=False):
        """Auto mode: download without asking and restart by itself if needed (returns True when restarting).
        Otherwise: folder source = copy silently, internet source = ask 'update now?'."""
        if not FROZEN:
            return False
        url = self.v_url.get().strip()
        if not url:
            url = DEFAULT_UPDATE_URL
            self.v_url.set(url)
        if self.auto_update() == "restart":
            self.status.set("조작창이 업데이트돼서 다시 켜는 중...")
            return self.restart_app(resume_loop=resume_loop)
        return False

    # ------------------------------------------------------------ settings
    # ------------------------------------------------------------ test pages (tabs 1 and 2)
    def build_test_pages(self):
        pad = {"padx": 12, "pady": 5}
        # ---- tab 1: favorites cleanup
        p1 = ttk.Frame(self.nb)
        self.nb.add(p1, text="  고급: 즐겨찾기 정리  ")
        ttk.Label(p1, justify="left", wraplength=500, text=(
            "수집 화면의 [즐겨찾기] 탭에서 별표를 정리합니다.\n"
            "- 획득처가 40번 이상 사냥터뿐인 칸, +7 아이템이 있는 칸 = 별표 해제 대상\n"
            "- 맵 번호를 확실히 못 읽은 칸은 절대 해제하지 않습니다.\n"
            "먼저 [시험 돌리기]로 결과만 보고, 맞으면 [실제로 해제]를 쓰세요.")).pack(anchor="w", **pad)
        self.v_fav_real = tk.BooleanVar(value=False)
        b1 = ttk.Frame(p1)
        b1.pack(anchor="w", **pad)
        ttk.Button(b1, text="시험 돌리기 (별표는 안 건드림)", command=lambda: self.run_test(self.tlog1, self._job_fav, True)).pack(side="left")
        ttk.Button(b1, text="결과 폴더 열기", command=self.open_base).pack(side="left", padx=(8, 0))
        b2 = ttk.Frame(p1)
        b2.pack(anchor="w", **pad)
        ttk.Checkbutton(b2, text="정말로 별표를 해제해도 됩니다", variable=self.v_fav_real).pack(side="left")
        ttk.Button(b2, text="실제로 해제", command=self.fav_real).pack(side="left", padx=(8, 0))
        ttk.Label(p1, text="결과: fav_report.txt 와 fav_check 폴더(읽은 번호가 적힌 사진)가 만들어집니다.", foreground="#555").pack(anchor="w", padx=12)
        self.tlog1 = tk.Text(p1, height=18, state="disabled", font=("Consolas", 9), bg="#111", fg="#ddd")
        self.tlog1.pack(fill="both", expand=True, padx=12, pady=8)
        # ---- tab 2: screen check
        p2 = ttk.Frame(self.nb)
        self.nb.add(p2, text="  고급: 화면 점검  ")
        ttk.Label(p2, justify="left", wraplength=500, text=(
            "게임 창을 제대로 찾는지, 수집 화면과 [즐겨찾기] 탭이 열리는지 확인합니다.\n"
            "아무것도 바꾸지 않고 화면만 열어 봅니다.")).pack(anchor="w", **pad)
        ttk.Button(p2, text="화면 점검", command=lambda: self.run_test(self.tlog2, self._job_probe, None)).pack(anchor="w", **pad)
        self.tlog2 = tk.Text(p2, height=22, state="disabled", font=("Consolas", 9), bg="#111", fg="#ddd")
        self.tlog2.pack(fill="both", expand=True, padx=12, pady=8)
        ttk.Label(p2, text="돌아가는 동안 마우스를 건드리지 마세요.  (즉시 멈추기: 키보드 Delete)", foreground="#b71c1c").pack(pady=(0, 6))
        # ---- tab 3: game settings
        p3 = ttk.Frame(self.nb)
        self.nb.add(p3, text="  고급: 시험  ")
        ttk.Label(p3, justify="left", wraplength=500, text=(
            "컬렉션 작업에 필요한 게임 설정을 확인하고 맞춰 줍니다.\n"
            "- 장비 자동 획득: ALL (흰색/초록도 자동으로 주워야 컬렉션을 채울 수 있어요)\n"
            "- 자동 획득 무게 제한: 85% 미만,  물약 자동 사용: ON\n"
            "바꾸기 전의 값은 game_settings_backup.json 에 저장되고, [원래대로]로 되돌릴 수 있어요.")).pack(anchor="w", **pad)
        self.v_set_ok = tk.BooleanVar(value=False)
        c1 = ttk.Frame(p3)
        c1.pack(anchor="w", **pad)
        ttk.Button(c1, text="현재 설정 읽기 (안 바꿈)", command=lambda: self.run_test(self.tlog3, self._job_settings, "check")).pack(side="left")
        c2 = ttk.Frame(p3)
        c2.pack(anchor="w", **pad)
        ttk.Checkbutton(c2, text="게임 설정을 바꿔도 됩니다", variable=self.v_set_ok).pack(side="left")
        ttk.Button(c2, text="권장값으로 맞추기", command=lambda: self.settings_change("set")).pack(side="left", padx=(8, 0))
        ttk.Button(c2, text="원래대로", command=lambda: self.settings_change("restore")).pack(side="left", padx=(8, 0))
        c3 = ttk.Frame(p3)
        c3.pack(anchor="w", **pad)
        ttk.Button(c3, text="사냥터 목록 배우기", command=lambda: self.run_test(self.tlog3, self._job_nav, "learn:0")).pack(side="left")
        self.v_goto = tk.StringVar(value="15")
        ttk.Entry(c3, textvariable=self.v_goto, width=4).pack(side="left", padx=(12, 2))
        ttk.Button(c3, text="번 사냥터 고르기만", command=lambda: self.run_test(self.tlog3, self._job_nav, "select:" + self.v_goto.get())).pack(side="left")
        ttk.Button(c3, text="번 사냥터로 이동", command=lambda: self.run_test(self.tlog3, self._job_nav, "goto:" + self.v_goto.get())).pack(side="left", padx=(6, 0))
        c4 = ttk.Frame(p3)
        c4.pack(anchor="w", **pad)
        ttk.Label(c4, text="사냥터(계획 또는 번호):").pack(side="left")
        self.v_ac_grounds = tk.StringVar(value="계획")
        ttk.Entry(c4, textvariable=self.v_ac_grounds, width=12).pack(side="left", padx=(4, 8))
        ttk.Label(c4, text="한 곳 분:").pack(side="left")
        self.v_ac_min = tk.StringVar(value="15")
        ttk.Entry(c4, textvariable=self.v_ac_min, width=4).pack(side="left", padx=(4, 8))
        ttk.Label(c4, text="라운드 간격 분:").pack(side="left")
        self.v_ac_round = tk.StringVar(value="5")
        ttk.Entry(c4, textvariable=self.v_ac_round, width=4).pack(side="left", padx=(4, 0))
        c0 = ttk.Frame(p3)
        c0.pack(fill="x", **pad)
        ttk.Label(c0, text="순서: 1) 메인 탭에서 일반/중요 칸 강화 단계 고르기  2) 아래 큰 버튼 한 번 누르기  (멈춤: Delete 키 / 이어서 시작: Insert 키)",
                  foreground="#044").pack(anchor="w")
        ttk.Button(c0, text="▶ 자동 사냥 순환 시작 (즐겨찾기 수집 채우기)", command=lambda: self.run_test(self.tlog3, self._job_auto, "run")).pack(fill="x", pady=4, ipady=8)
        c5 = ttk.Frame(p3)
        c5.pack(anchor="w", **pad)
        ttk.Button(c5, text="HP 읽기 시험", command=lambda: self.run_test(self.tlog3, self._job_auto, "hp")).pack(side="left")
        ttk.Button(c5, text="계획만 만들기", command=lambda: self.run_test(self.tlog3, self._job_auto, "plan")).pack(side="left", padx=(8, 0))
        ttk.Button(c5, text="상자 열기", command=lambda: self.run_test(self.tlog3, self._job_auto, "boxes")).pack(side="left", padx=(8, 0))
        ttk.Button(c5, text="무게 읽기", command=lambda: self.run_test(self.tlog3, self._job_auto, "wread")).pack(side="left", padx=(8, 0))
        self.v_gold = tk.StringVar()
        ttk.Entry(c5, textvariable=self.v_gold, width=11).pack(side="left", padx=(14, 0))
        ttk.Button(c5, text="나인 숫자 배우기", command=lambda: self.run_test(self.tlog3, self._job_auto, "gold:" + self.v_gold.get())).pack(side="left", padx=(4, 0))
        ttk.Button(c5, text="나인 읽기", command=lambda: self.run_test(self.tlog3, self._job_auto, "goldread")).pack(side="left", padx=(4, 0))
        ttk.Button(c5, text="무게 글자 저장", command=lambda: self.run_test(self.tlog3, self._job_auto, "wsample")).pack(side="left", padx=(8, 0))
        self.tlog3 = tk.Text(p3, height=18, state="disabled", font=("Consolas", 9), bg="#111", fg="#ddd")
        self.tlog3.pack(fill="both", expand=True, padx=12, pady=8)

        # ---- return-scroll tab (HP protection)
        ph = ttk.Frame(self.nb)
        self.nb.insert(1, ph, text="  귀환(HP 보호)  ")
        BIGH = ("Malgun Gothic", 11)
        ttk.Label(ph, text="HP가 줄면 귀환 (F5)", font=("Malgun Gothic", 13, "bold")).pack(anchor="w", padx=14, pady=(14, 2))
        ttk.Label(ph, text="캐릭터가 자꾸 죽을 때를 위한 안전장치예요. 수집이 돌아가는 동안 빨간 HP 게이지를 0.5초마다 보다가, "
                           "정해 둔 % 아래로 줄면 귀환(F5)을 여러 번 누릅니다. 마을에 도착하면 귀환 주문서를 다시 사고, 하던 사냥터로 돌아가요.",
                  font=BIGH, foreground="#333", wraplength=720, justify="left").pack(anchor="w", padx=14, pady=(0, 10))
        hf = ttk.Frame(ph); hf.pack(anchor="w", padx=14, pady=6)
        ttk.Checkbutton(hf, text="사용하기:  HP가 ", variable=self.v_heal_on, command=self.save).pack(side="left")
        ttk.Entry(hf, textvariable=self.v_heal_pct, width=7, font=BIGH).pack(side="left")
        ttk.Label(hf, text="% 아래로 줄면 귀환(F5)을 ", font=BIGH).pack(side="left")
        ttk.Entry(hf, textvariable=self.v_heal_n, width=3, font=BIGH).pack(side="left")
        ttk.Label(hf, text="번 누르기", font=BIGH).pack(side="left")
        rg = ttk.Frame(ph); rg.pack(anchor="w", padx=14, pady=6)
        ttk.Label(rg, text="귀환 뒤 돌아갈 사냥터 번호 (1~60, 월드맵 목록 번호):", font=BIGH).pack(anchor="w")
        rrow = ttk.Frame(rg); rrow.pack(anchor="w", pady=2)
        for i, var in enumerate(self.v_ret_slots):
            ttk.Label(rrow, text="%d번째" % (i + 1), font=BIGH).pack(side="left", padx=(0 if i == 0 else 10, 2))
            ttk.Entry(rrow, textvariable=var, width=4, font=BIGH, justify="center").pack(side="left")
        ttk.Label(rg, text="번호만 적으세요 (빈 칸은 쓰지 않아요). 적힌 번호 중 하나를 랜덤으로 골라 이동합니다.", font=("Malgun Gothic", 9), foreground="#555").pack(anchor="w")
        sg = ttk.Frame(ph); sg.pack(anchor="w", padx=14, pady=6)
        ttk.Label(sg, text="두 번째 캐릭터(전환 버튼의 캐릭터)가 죽었다 살아난 뒤 갈 사냥터 번호 (1~60, 이 중 하나를 랜덤으로 고름):", font=BIGH).pack(anchor="w")
        srow = ttk.Frame(sg); srow.pack(anchor="w", pady=2)
        for i, var in enumerate(self.v_sub_slots):
            ttk.Label(srow, text="%d번째" % (i + 1), font=BIGH).pack(side="left", padx=(0 if i == 0 else 10, 2))
            ttk.Entry(srow, textvariable=var, width=4, font=BIGH, justify="center").pack(side="left")
        ttk.Button(ph, text="저장", command=self.save).pack(anchor="w", padx=14, pady=(4, 8), ipadx=24, ipady=6)
        hb = ttk.LabelFrame(ph, text="  수집 없이 '사냥 + 분해'만 하기 (죽음 대비 포함)  ")
        hb.pack(fill="x", padx=14, pady=(6, 4))
        ttk.Label(hb, text="위의 '귀환 뒤 돌아갈 사냥터 번호' 중 하나로 가서 자동 사냥(Y)을 켜 두고, 가방이 무거워지거나 정해 둔 간격(최소~최대 분)마다 분해만 합니다.\n"
                           "HP가 줄면 귀환(F5), 죽으면 부활·복구·상점 구매, 두 번째 캐릭터 대기/사망 처리도 함께 돌아갑니다.",
                  font=("Malgun Gothic", 10), foreground="#333", justify="left", wraplength=700).pack(anchor="w", padx=8, pady=4)
        hi_ = ttk.Frame(hb); hi_.pack(anchor="w", padx=8, pady=(2, 0))
        ttk.Label(hi_, text="분해 간격 (가방이 가벼워도):  최소", font=("Malgun Gothic", 10)).pack(side="left")
        ttk.Entry(hi_, textvariable=self.v_hunt_lo, width=4, justify="center").pack(side="left", padx=4)
        ttk.Label(hi_, text="분  ~  최대", font=("Malgun Gothic", 10)).pack(side="left")
        ttk.Entry(hi_, textvariable=self.v_hunt_hi, width=4, justify="center").pack(side="left", padx=4)
        ttk.Label(hi_, text="분 사이에서 매번 랜덤  (가방 49% 넘으면 바로 분해)", font=("Malgun Gothic", 10)).pack(side="left")
        hr = ttk.Frame(hb); hr.pack(anchor="w", padx=8, pady=4)
        ttk.Button(hr, text="▶ 시작", command=lambda: self.run_test(self.tlog_h, self._job_hunt, "run")).pack(side="left", ipadx=24, ipady=8)
        ttk.Button(hr, text="▶ 지금 이 사냥터에서 바로 시작", command=lambda: self.run_test(self.tlog_h, self._job_hunt, "here")).pack(side="left", padx=(10, 0), ipadx=10, ipady=8)
        ttk.Button(hr, text="★ 지금 캐릭터를 메인으로 기억", command=self.learn_main_now).pack(side="left", padx=(10, 0), ipadx=6, ipady=8)
        ttk.Checkbutton(hr, text="🔒 메인 고정 (어떤 캐릭터에서 시작해도 기억한 메인으로)", variable=self.v_main_fixed).pack(side="left", padx=(10, 0))
        ttk.Button(hr, text="▶ 여기서 수집 (비각인/각인)", command=lambda: self.run_test(self.tlog_h, self._job_hunt, "collect")).pack(side="left", padx=(10, 0), ipadx=6, ipady=8)
        tk.Label(hr, text="퀘스트 줄:", font=("맑은 고딕", 10, "bold")).pack(side="left", padx=(14, 2))
        for _n in (1, 2, 3):
            tk.Radiobutton(hr, text="%d번째" % _n, value=_n, variable=self.v_quest_row, font=("맑은 고딕", 10, "bold")).pack(side="left")
        ttk.Button(hr, text="▶ 퀘스트 사냥", command=lambda: self.run_test(self.tlog_h, self._job_hunt, "quest")).pack(side="left", padx=(10, 0), ipadx=6, ipady=8)
        ttk.Button(hr, text="■ 중지 (Delete 키)", command=self.stop_now).pack(side="left", padx=(10, 0), ipadx=12, ipady=8)
        ttk.Label(hr, text="  이어서 시작: Insert 키 (이 탭을 보고 있을 때)", font=("Malgun Gothic", 10), foreground="#044").pack(side="left")
        self.tlog_h = tk.Text(ph, height=9, state="disabled", font=("Consolas", 9), bg="#111", fg="#ddd")
        self.fold_pack(ph, self.tlog_h, folded=True, padx=14, pady=(2, 6))
        ttk.Label(ph, text="• 70% = 빨간 게이지가 3분의 1쯤 줄었을 때 (기본값)\n• 값을 바꾼 뒤 '저장'을 누르고, 시작을 다시 눌러야 적용돼요\n"
                           "• 가방/강화창 같은 창이 열려 있을 때는 누르지 않아요\n• 귀환 주문서가 떨어지면 귀환이 안 돼요 (상점 구매가 필요)",
                  font=BIGH, foreground="#333", justify="left").pack(anchor="w", padx=14, pady=6)

        # ---- simple start tab (first tab)
        p0 = ttk.Frame(self.nb)
        self.nb.insert(0, p0, text="  ▶ 시작  ")
        self.v_items = tk.IntVar(value=1)
        ttk.Label(p0, text="즐겨찾기 수집 자동 채우기", font=("Malgun Gothic", 13, "bold")).pack(anchor="w", padx=14, pady=(12, 2))
        ttk.Label(p0, text="게임 화면을 켜 두고, 아래 설정을 고른 뒤 시작 버튼을 한 번 누르세요. 멈춤은 키보드 Delete 키, 이어서 시작은 Insert 키.",
                  font=("Malgun Gothic", 10), foreground="#444", wraplength=730, justify="left").pack(anchor="w", padx=14)
        g0 = ttk.LabelFrame(p0, text="설정")
        g0.pack(fill="x", padx=14, pady=8)
        BIG = ("Malgun Gothic", 11)
        ttk.Label(g0, text="강화는 모든 칸을 +5강까지만 합니다. (6강 이상은 주문서가 너무 많이 들어서 하지 않아요)",
                  font=("Malgun Gothic", 11, "bold"), wraplength=720, justify="left").pack(anchor="w", padx=10, pady=(8, 2))
        ttk.Label(g0, text="• 일반 칸 = 보통 옵션 줄 (근거리/마법 대미지 +1 같은 것)\n"
                           "• 중요 칸 = 대미지 리덕션, 방어력, 회복량, 원거리/무기 대미지(PVE 포함), DEX, 회피 줄\n"
                           "• PVP 줄은 강화하지 않습니다.",
                  font=BIG, foreground="#333", wraplength=720, justify="left").pack(anchor="w", padx=10, pady=(0, 6))
        ttk.Label(g0, text="별표 자동 해제 규칙 (즐겨찾기)", font=("Malgun Gothic", 11, "bold")).pack(anchor="w", padx=10, pady=(4, 0))
        ttk.Label(g0, text="• 항상 해제: 7강 이상이 필요한 줄 / 신의 탑 / 하늘섬 / 절망의 던전 / 영웅의 안식처 / 먼 사냥터(39번 초과, 다른 대륙)",
                  font=BIG, foreground="#333", wraplength=720, justify="left").pack(anchor="w", padx=10, pady=(0, 2))
        ttk.Checkbutton(g0, text="  6강이 필요한 줄도 별표 해제  (끄면 별표는 두고, 그 칸만 건너뛰어요)",
                        variable=self.v_unstar, command=self.save).pack(anchor="w", padx=10, pady=(2, 8))
        ttk.Label(g0, text="나인 모으기 (나인이 모자랄 때)", font=("Malgun Gothic", 11, "bold")).pack(anchor="w", padx=10, pady=(4, 0))
        fm = ttk.Frame(g0); fm.pack(anchor="w", padx=10, pady=(2, 0))
        ttk.Label(fm, text="나인이 ", font=BIG).pack(side="left")
        ttk.Entry(fm, textvariable=self.v_low_man, width=6, font=BIG).pack(side="left")
        ttk.Label(fm, text="만 미만이면 사냥터로 가서, ", font=BIG).pack(side="left")
        ttk.Entry(fm, textvariable=self.v_tgt_man, width=6, font=BIG).pack(side="left")
        ttk.Label(fm, text="만 이상 될 때까지 모읍니다", font=BIG).pack(side="left")
        ff = ttk.Frame(g0); ff.pack(anchor="w", padx=10, pady=(4, 0), fill="x")
        lbf = ttk.Frame(ff); lbf.pack(side="left")
        ttk.Label(lbf, text="나인 사냥터 고르기\n(스크롤해서 클릭, Ctrl+클릭으로 여러 개)", font=("Malgun Gothic", 9), justify="left").pack(anchor="w")
        sb = ttk.Scrollbar(lbf, orient="vertical")
        self.lb_farm = tk.Listbox(lbf, selectmode="extended", height=6, width=16, exportselection=False, yscrollcommand=sb.set, font=BIG)
        sb.config(command=self.lb_farm.yview)
        for n in range(1, 40):
            self.lb_farm.insert("end", "%d번 사냥터" % n)
        self.lb_farm.pack(side="left"); sb.pack(side="left", fill="y")
        self.lb_farm.bind("<<ListboxSelect>>", self.on_farm_pick)
        rf = ttk.Frame(ff); rf.pack(side="left", padx=14, anchor="n")
        ttk.Label(rf, text="고른 사냥터 번호 (직접 써도 됩니다):", font=("Malgun Gothic", 9)).pack(anchor="w", pady=(14, 0))
        ttk.Entry(rf, textvariable=self.v_farm_text, width=28, font=BIG).pack(anchor="w")
        ttk.Button(rf, text="저장", command=self.on_farm_save).pack(anchor="w", pady=(4, 0), ipadx=18, ipady=4)
        self.v_farm_msg = tk.StringVar(value="")
        ttk.Label(rf, textvariable=self.v_farm_msg, foreground="#070", font=("Malgun Gothic", 9)).pack(anchor="w")
        ttk.Checkbutton(g0, text="  나인을 모을 때는 '분해만' 합니다 (수집/강화는 쉬고 사냥터 이동 후 분해만)",
                        variable=self.v_farm_dis, command=self.save).pack(anchor="w", padx=10, pady=(4, 8))
        self.sync_farm_list()
        q3 = ttk.Frame(g0); q3.pack(anchor="w", padx=10, pady=(2, 8))
        ttk.Label(q3, text="5강 한 번에 시도할 개수  ", font=BIG).pack(side="left", padx=(0, 8))
        for n in (1, 2, 3, 4):
            ttk.Radiobutton(q3, text="%d개" % n, value=n, variable=self.v_items).pack(side="left", padx=(0, 10))
        ttk.Button(p0, text="① 사냥 계획 만들기  (처음 한 번 / 즐겨찾기가 바뀌었을 때, 약 15분)",
                   command=lambda: self.run_test(self.tlog0, self._job_auto, "plan")).pack(fill="x", padx=14, pady=(6, 4), ipady=14)
        ttk.Button(p0, text="▶ ② 시작  (즐겨찾기 수집 채우기)",
                   command=lambda: self.run_test(self.tlog0, self._job_auto, "run")).pack(fill="x", padx=14, pady=6, ipady=26)
        ttk.Button(p0, text="■ 중지  (Delete 키)    이어서 시작: Insert 키", command=self.stop_now).pack(fill="x", padx=14, pady=(0, 4), ipady=8)
        self.tlog0 = tk.Text(p0, height=14, state="disabled", font=("Consolas", 10), bg="#111", fg="#ddd")
        self.tlog0.pack(fill="both", expand=True, padx=14, pady=8)
        self.build_tour_tab()
        for t in (p0, p1):                              # favorites collection / favorites cleanup: hidden (kept, not deleted)
            try:
                self.nb.hide(t)
            except Exception:
                pass

    def fold_pack(self, parent, tw, folded=True, **kw):
        """Pack a log box with a button above it that folds / unfolds it (folded = the window stays short)."""
        state = {"open": not folded}
        btn = tk.Button(parent, font=("맑은 고딕", 10, "bold"), bg="#455a64", fg="white", anchor="w")

        def sync():
            btn.config(text=("▼ 로그 접기" if state["open"] else "▶ 로그 펼치기 (눌러서 열기)"))
            if state["open"]:
                tw.pack(fill="both", expand=True, after=btn, **kw)
            else:
                tw.pack_forget()

        def toggle():
            state["open"] = not state["open"]
            sync()
        btn.config(command=toggle)
        btn.pack(fill="x", padx=kw.get("padx", 12), pady=(4, 0))
        sync()

    def build_tour_tab(self):
        pt = ttk.Frame(self.nb)
        self.nb.insert(0, pt, text="  ★ 순회 수집  ")
        self.nb.select(pt)
        HUGE = ("Malgun Gothic", 22, "bold")
        BIGF = ("Malgun Gothic", 13, "bold")
        box = tk.Frame(pt, bg="#fff3e0", highlightbackground="#ef6c00", highlightthickness=3)
        box.pack(fill="x", padx=14, pady=(12, 8))
        tk.Label(box, text="사냥터 순회 범위", font=BIGF, bg="#fff3e0", fg="#bf360c").pack(anchor="w", padx=12, pady=(8, 0))
        r1 = tk.Frame(box, bg="#fff3e0")
        r1.pack(anchor="w", padx=12, pady=6)
        tk.Entry(r1, textvariable=self.v_tour_a, width=3, font=HUGE, justify="center").pack(side="left")
        tk.Label(r1, text=" 번 부터  ", font=HUGE, bg="#fff3e0").pack(side="left")
        tk.Entry(r1, textvariable=self.v_tour_b, width=3, font=HUGE, justify="center").pack(side="left")
        tk.Label(r1, text=" 번 까지 차례로", font=HUGE, bg="#fff3e0").pack(side="left")
        tk.Label(box, text="(14번·23번 던전은 범위에 있어도 건너뜁니다. 끝 번호까지 가면 처음으로 돌아가 계속 돕니다)",
                 font=("Malgun Gothic", 10), bg="#fff3e0", fg="#555").pack(anchor="w", padx=12, pady=(0, 8))
        b2 = tk.Frame(pt, bg="#e3f2fd", highlightbackground="#1565c0", highlightthickness=2)
        b2.pack(fill="x", padx=14, pady=6)
        tk.Label(b2, text="한 사냥터에서 머무는 시간 (매번 최소~최대 사이에서 랜덤)", font=BIGF, bg="#e3f2fd", fg="#0d47a1").pack(anchor="w", padx=12, pady=(8, 0))
        r2 = tk.Frame(b2, bg="#e3f2fd")
        r2.pack(anchor="w", padx=12, pady=8)
        tk.Label(r2, text="최소", font=BIGF, bg="#e3f2fd").pack(side="left")
        tk.Entry(r2, textvariable=self.v_tour_min, width=4, font=HUGE, justify="center").pack(side="left", padx=6)
        tk.Label(r2, text="분  ~  최대", font=BIGF, bg="#e3f2fd").pack(side="left")
        tk.Entry(r2, textvariable=self.v_tour_max, width=4, font=HUGE, justify="center").pack(side="left", padx=6)
        tk.Label(r2, text="분", font=BIGF, bg="#e3f2fd").pack(side="left")
        b3 = tk.Frame(pt, bg="#e8f5e9", highlightbackground="#2e7d32", highlightthickness=2)
        b3.pack(fill="x", padx=14, pady=6)
        tk.Label(b3, text="강화", font=BIGF, bg="#e8f5e9", fg="#1b5e20").pack(anchor="w", padx=12, pady=(8, 0))
        r3 = tk.Frame(b3, bg="#e8f5e9")
        r3.pack(anchor="w", padx=12, pady=(4, 2))
        tk.Label(r3, text="몇 강까지:", font=BIGF, bg="#e8f5e9").pack(side="left", padx=(0, 8))
        for n in range(1, 10):
            tk.Radiobutton(r3, text="%d강" % n, value=n, variable=self.v_enh_lv, indicatoron=0, width=4, font=BIGF,
                           selectcolor="#2e7d32", bg="#c8e6c9", command=self.save).pack(side="left", padx=2)
        r4 = tk.Frame(b3, bg="#e8f5e9")
        r4.pack(anchor="w", padx=12, pady=(4, 10))
        tk.Label(r4, text="한 번에 강화할 개수:", font=BIGF, bg="#e8f5e9").pack(side="left", padx=(0, 8))
        for n in range(1, 5):
            tk.Radiobutton(r4, text="%d개" % n, value=n, variable=self.v_enh_cnt, indicatoron=0, width=4, font=BIGF,
                           selectcolor="#2e7d32", bg="#c8e6c9", command=self.save).pack(side="left", padx=2)
        tk.Button(pt, text="▶ 순회 수집 시작", font=("Malgun Gothic", 18, "bold"), bg="#ef6c00", fg="white", height=2,
                  command=lambda: self.run_test(self.tlog_t, self._job_hunt, "tour")).pack(fill="x", padx=14, pady=8)
        tk.Button(pt, text="■ 중지  (Delete 키)", font=("Malgun Gothic", 13, "bold"), bg="#b71c1c", fg="white",
                  command=self.stop_now).pack(fill="x", padx=14, pady=(0, 6))
        self.tlog_t = tk.Text(pt, height=8, state="disabled", font=("Consolas", 9), bg="#111", fg="#ddd")
        self.fold_pack(pt, self.tlog_t, folded=True, padx=14, pady=(2, 8))

    def settings_change(self, mode):
        if not self.v_set_ok.get():
            self.status.set("먼저 '게임 설정을 바꿔도 됩니다'에 체크하세요")
            return
        self.v_set_ok.set(False)
        self.run_test(self.tlog3, self._job_settings, mode)

    def _job_settings(self, mode):
        reload_all()
        import importlib as _il
        G = sys.modules.get("game_settings")
        G = _il.reload(G) if G else _il.import_module("game_settings")
        G.main(mode)
        print("\n끝.")

    def _job_nav(self, arg):
        reload_all()
        import importlib as _il
        N = sys.modules.get("ground_nav")
        N = _il.reload(N) if N else _il.import_module("ground_nav")
        mode, _, num = arg.partition(":")
        N.main(mode, num)
        print("\n끝.")

    def _job_hunt(self, mode):
        reload_all()
        import importlib as _il
        A = sys.modules.get("auto_collect")
        A = _il.reload(A) if A else _il.import_module("auto_collect")
        c = self.make_cfg()
        c["fresh_start"] = bool(getattr(self, "_fresh_start", False))
        self._fresh_start = False
        self.hunt_mode = mode
        try:
            self.ulog("JOB MODE: %s (%s)" % (mode, {"run": "walk to a ground and hunt", "here": "hunt here, walk back to the return grounds after a return",
                                                  "collect": "hunt here + collect", "tour": "tour collect", "quest": "QUEST hunt: click the quest line after a return"}.get(mode, "?")))
        except Exception:
            pass
        try:
            with open(LAST_JOB_FILE, "w", encoding="utf-8") as f:
                json.dump({"hunt": mode, "ts": time.time()}, f)
        except Exception:
            pass
        c["start_here"] = mode in ("here", "collect", "quest")
        c["quest_mode"] = (mode == "quest")
        c["quest_row"] = int(self.v_quest_row.get())
        c["main_fixed"] = bool(self.v_main_fixed.get())
        c["collect_here"] = (mode in ("collect", "tour"))
        c["tour_on"] = (mode == "tour")           # True: do not walk anywhere first, hunt right where the character stands
        A.main("hunt", None, c)

    def stop_now(self):
        """The stop buttons: the same as the Delete key."""
        try:
            import keyfocus
            keyfocus.release_topmost()
        except Exception:
            pass
        alive = [t for t in threading.enumerate() if t.name.startswith("job")]
        if self._sub_wait:
            self._sub_wait = None
            self.status.set("부캐 확인 대기를 취소했어요")
        if self.running or alive:
            self._user_stop = True
            self._rehunt = None
            forget_last_job()
            self.ulog("STOP: the stop button was pressed -> the hunt will not be continued by itself")
            STOP_FLAG.set()
            self.stop_event.set()
            self.status.set("모두 멈추는 중...")

    def _job_auto(self, mode):
        reload_all()
        import importlib as _il
        A = sys.modules.get("auto_collect")
        A = _il.reload(A) if A else _il.import_module("auto_collect")
        if mode == "run":
            gs = [x.strip() for x in self.v_ac_grounds.get().replace(" ", ",").split(",") if x.strip().isdigit()]
            raw = self.v_ac_grounds.get().strip().lower()
            gs = ["plan"] if raw in ("", "plan", "p", "계획", "0") else gs
            try:
                import collect_plan as _CP
                os.environ['SOL_MAX_PLUS'] = str(max(int(self.v_lvn.get()), int(self.v_lvp.get())))
                _CP.MAX_PLUS = int(os.environ['SOL_MAX_PLUS'])
                os.environ['SOL_UNSTAR_HIGH'] = '1' if self.v_unstar.get() else '0'
                _CP.UNSTAR_HIGH = bool(self.v_unstar.get())
            except Exception:
                pass
            arg = (gs or ["39"], float(self.v_ac_min.get() or 15), float(self.v_ac_round.get() or 5))
            A.main("run", arg, self.make_cfg())
        elif mode == "plan":
            import collect_plan as CP
            CP = _il.reload(CP)
            os.environ['SOL_MAX_PLUS'] = str(max(int(self.v_lvn.get()), int(self.v_lvp.get())))
            CP.MAX_PLUS = int(os.environ['SOL_MAX_PLUS'])
            os.environ['SOL_UNSTAR_HIGH'] = '1' if self.v_unstar.get() else '0'
            CP.UNSTAR_HIGH = bool(self.v_unstar.get())
            CP.main("build", 60)
        elif mode in ("boxes", "boxscan"):
            import open_boxes as OBX
            OBX = _il.reload(OBX)
            OBX.main("scan" if mode == "boxscan" else "run")
        elif mode in ("wread", "wsample"):
            import weight as WT
            WT = _il.reload(WT)
            WT.main("sample" if mode == "wsample" else "read")
        elif mode in ("goldread", "goldsample") or str(mode).startswith("gold:"):
            import gold as GD
            GD = _il.reload(GD)
            GD.main("sample" if mode == "goldsample" else ("learn:" + mode[5:] if mode.startswith("gold:") else "read"))
        elif mode == "rows":
            import collect_plan as CP
            CP = _il.reload(CP)
            CP.main("rows")
        else:
            A.main("hp")
        print("\n끝.")

    def tappend(self, box, text):
        try:
            box.config(state="normal")
            box.insert("end", text)
            box.see("end")
            box.config(state="disabled")
        except Exception:
            pass

    def open_base(self):
        try:
            os.startfile(BASE)
        except Exception as e:
            self.status.set("폴더를 열지 못했어요: %s" % e)

    def fav_real(self):
        if not self.v_fav_real.get():
            self.status.set("먼저 '정말로 별표를 해제해도 됩니다'에 체크하세요")
            return
        self.v_fav_real.set(False)
        self.run_test(self.tlog1, self._job_fav, False)

    def _who_started(self, what):
        """Write WHO started a job (call chain + key states) to the program record: finds mysterious auto starts."""
        try:
            import traceback
            import ctypes
            st = ctypes.windll.user32.GetAsyncKeyState
            keys = "Insert=%d Space=%d O=%d Enter=%d" % tuple(int(bool(st(k) & 0x8000)) for k in (0x2D, 0x20, 0x4F, 0x0D))
            chain = " <- ".join(f.name for f in reversed(traceback.extract_stack(limit=7)[:-1]))
            self._fresh_start = not any(n in chain for n in ("maybe_resume", "callit", "_watchdog", "sub_resume", "_boot_wait"))   # started by a button = the user chose this character
            try:
                foc = str(self.root.focus_get())
            except Exception:
                foc = "?"
            self.ulog("JOB START (%s) via: %s | keys now: %s | focus: %s" % (what, chain, keys, foc))
        except Exception:
            pass

    def run_test(self, box, fn, arg):
        if self.running or self.test_busy:
            self.status.set("다른 작업이 돌고 있어요. 끝난 뒤에 눌러 주세요")
            return
        self._who_started("run_test %s" % getattr(fn, "__name__", fn))
        self.test_busy = True
        self._user_stop = False
        self.hunt_mode = None
        self.running = True                                 # lets the Delete key stop test jobs too
        self.stop_event.clear()
        STOP_FLAG.clear()
        self.btn.config(state="disabled")
        box.config(state="normal")
        box.delete("1.0", "end")
        box.config(state="disabled")
        self.status.set("시험 작업 진행 중... (멈추려면 Delete)")
        self.root.after(1500, self.auto_mini)
        threading.Thread(target=self._test_thread, args=(box, fn, arg), daemon=True, name="job-test").start()

    def _test_thread(self, box, fn, arg):
        old = sys.stdout
        sys.stdout = _UiWriter(self, box)
        wd_why = ""
        try:
            fn(arg)
            wd_why = "the job returned by itself"
            self.ulog("JOB END: the job returned by itself (mode %s)" % (getattr(self, "hunt_mode", None),))
        except StopNow:
            print("\n=== Delete 키로 즉시 멈췄어요 ===")
            self.release_inputs()
            self.ulog("JOB END: stopped by a stop request (user_stop=%s, rehunt=%s, sub_wait=%s, mode %s)" % (self._user_stop, bool(self._rehunt), bool(self._sub_wait), getattr(self, "hunt_mode", None)))
        except Exception:
            wd_why = "error: " + traceback.format_exc().strip().splitlines()[-1][:120]
            print("\n오류가 났어요 (이 내용을 보내 주세요):\n" + traceback.format_exc())
        finally:
            sys.stdout = old
            wd_mode = getattr(self, "hunt_mode", None)          # still set here; _test_done clears it
            self.root.after(0, self._test_done)
            if wd_mode and wd_why:
                self.root.after(100, lambda: self._watchdog(wd_mode, wd_why))

    def _test_done(self):
        try:
            import keyfocus
            keyfocus.release_topmost()
        except Exception:
            pass
        self.test_busy = False
        self.running = False
        self.hunt_mode = None
        self.btn.config(state="normal")
        self.status.set("시험 작업이 끝났어요")
        rh, self._rehunt = self._rehunt, None
        if rh and not self._user_stop:
            self.ulog("START REASON: the job code was updated -> restarting the hunting job (%s)" % rh)
            self.root.after(2500, lambda: self.run_test(self.tlog_h, self._job_hunt, rh))

    def _watchdog(self, mode, why):
        """A hunting job ended although nobody stopped it (error / returned): start it again after 45 s.
        Gives up after 4 restarts within 30 minutes (then something is really wrong)."""
        try:
            if self._user_stop or self._sub_wait or self._rehunt:
                return
            now = time.time()
            self._wd = [t for t in getattr(self, "_wd", []) if now - t < 1800]
            if len(self._wd) >= 4:
                self.ulog("watchdog: the %s job ended 5 times in 30 min (%s) -> NOT restarting again" % (mode, why))
                self.status.set("⚠ 사냥이 자꾸 멈춰서 자동 재시작을 그만뒀어요 - 로그를 확인해 주세요")
                return
            self._wd.append(now)
            self.ulog("START REASON: watchdog - the %s job ended by itself (%s) -> starting it again in 45 s" % (mode, why))
            self.status.set("사냥이 저절로 멈췄어요 - 45초 뒤 다시 시작합니다")

            def again():
                if self._user_stop or self._sub_wait or self.running or self.test_busy:
                    return
                self.run_test(self.tlog_h, self._job_hunt, mode)
            self.root.after(45000, again)
        except Exception:
            pass

    def _job_fav(self, dry):
        reload_all()
        F = sys.modules.get("fav_cleanup")
        F = importlib.reload(F) if F else importlib.import_module("fav_cleanup")
        F.DRY_RUN = bool(dry)
        F.main()
        print("\n끝. fav_report.txt 와 fav_check 폴더를 확인하세요.")

    def _job_probe(self, _arg):
        reload_all()
        from bot import find_game_window
        ra = sys.modules["register_all"]
        eo = sys.modules["enhance_once"]
        win = find_game_window()
        if win is None:
            print("X 게임 창을 찾지 못했어요 (창 이름이 'SOL: enchant' 인지 확인)")
            return
        print("OK 게임 창 찾음: %d x %d, 위치 (%d, %d)" % (win.width, win.height, win.left, win.top))
        print(("OK" if ra.window_shape_ok(win) else "X ") + " 창 비율 " + ("정상" if ra.window_shape_ok(win) else "이상 - 창 크기를 1280x720 쪽으로 맞춰 주세요"))
        if eo.open_collection(win):
            print("OK 수집 화면이 열렸어요")
            if ra.open_tab(win, 4):
                print("OK [즐겨찾기] 탭이 열렸어요")
            else:
                print("X  [즐겨찾기] 탭을 열지 못했어요 (debug_tab.png 확인)")
        else:
            print("X  수집 화면을 열지 못했어요 (debug_menu.png 확인)")

    @staticmethod
    def _clamp(v, lo, hi, default):
        try:
            return max(lo, min(hi, int(v)))
        except (TypeError, ValueError):
            return default

    def farm_numbers(self):
        out = []
        for x in self.v_farm_text.get().replace("번", " ").replace(",", " ").split():
            if x.isdigit() and 1 <= int(x) <= 39 and int(x) not in out:
                out.append(int(x))
        return out

    def sync_farm_list(self):
        try:
            self.lb_farm.selection_clear(0, "end")
            for n in self.farm_numbers():
                self.lb_farm.selection_set(n - 1)
            nums = self.farm_numbers()
            if nums:
                self.lb_farm.see(nums[0] - 1)
        except Exception:
            pass

    def on_farm_pick(self, _e=None):
        self.v_farm_text.set(", ".join(str(i + 1) for i in self.lb_farm.curselection()))

    def on_farm_save(self):
        nums = self.farm_numbers()
        if not nums:
            self.v_farm_msg.set("번호를 하나 이상 고르세요")
            return
        self.v_farm_text.set(", ".join(str(n) for n in nums))
        self.sync_farm_list()
        self.save()
        self.v_farm_msg.set("저장됨: %s번" % ", ".join(str(n) for n in nums))

    def on_levels(self):
        """The important-slot limit is never lower than the normal-slot limit."""
        if self.v_lvp.get() < self.v_lvn.get():
            self.v_lvp.set(self.v_lvn.get())
        self.save()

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
        nums = []
        for v in self.v_ret_slots:
            t = "".join(ch for ch in v.get() if ch.isdigit())
            if t and 1 <= int(t) <= 60 and t not in nums:
                nums.append(str(int(t)))
        self.v_ret_grounds.set(", ".join(nums))
        subs = []
        for v in self.v_sub_slots:
            t = "".join(ch for ch in v.get() if ch.isdigit())
            if t and 1 <= int(t) <= 60 and str(int(t)) not in subs:
                subs.append(str(int(t)))
        self.v_sub_ground.set(", ".join(subs))
        lo, hi = self.numbers()
        try:
            with open(UI_SETTINGS, "w", encoding="utf-8") as f:
                json.dump({"collect": self.v_collect.get(), "dismantle": self.v_dismantle.get(),
                           "leftover": self.v_leftover.get(), "min": lo, "max": hi, "src": self.v_src.get(), "url": "",
                           "pos": getattr(self, "pos", ""), "limit": self.limit_hours(), "auto": bool(self.v_auto.get()),
                           "lv_norm": int(self.v_lvn.get()), "lv_pri2": int(self.v_lvp.get()), "unstar_high": bool(self.v_unstar.get()),
                           "exe_name": self.exe_name, "heal_on": bool(self.v_heal_on.get()), "heal_pct5070": self.v_heal_pct.get(), "heal_presses": self.v_heal_n.get(),
                           "return_grounds47": self.v_ret_grounds.get(), "hunt_min": self.v_hunt_lo.get(), "hunt_max": self.v_hunt_hi.get(),
                           "tour_a": self.v_tour_a.get(), "tour_b": self.v_tour_b.get(), "tour_min": self.v_tour_min.get(), "tour_max": self.v_tour_max.get(), "enh_lv": int(self.v_enh_lv.get()), "enh_cnt": int(self.v_enh_cnt.get()), "quest_row": int(self.v_quest_row.get()), "main_fixed": bool(self.v_main_fixed.get()), "sub_ground47": self.v_sub_ground.get(), "farm_grounds": self.v_farm_text.get(), "nine_low_man": self.v_low_man.get(), "nine_target_man": self.v_tgt_man.get(),
                           "farm_dis": bool(self.v_farm_dis.get())}, f)
        except Exception:
            pass

    def make_cfg(self):
        cfg = load_cfg()
        self.save()
        collect, dismantle = self.v_collect.get(), self.v_dismantle.get()
        lvn = int(self.v_lvn.get())
        cfg["max_enhance_level"] = lvn
        cfg["priority_enhance_level"] = max(lvn, int(self.v_lvp.get()))
        cfg["farm_grounds"] = self.farm_numbers() or [28, 29, 31, 32, 39]
        try:
            cfg["nine_low"] = int(float(self.v_low_man.get().replace(",", ".")) * 10000)
            cfg["nine_target"] = int(float(self.v_tgt_man.get().replace(",", ".")) * 10000)
        except ValueError:
            cfg["nine_low"], cfg["nine_target"] = 100000, 1000000
        try:
            cfg["heal_on"] = bool(self.v_heal_on.get())
            cfg["heal_pct"] = self.v_heal_pct.get().strip() or "50-70"      # "50-70" = a value inside this range, re-picked every minute
            cfg["heal_presses"] = int(float(self.v_heal_n.get()))
        except ValueError:
            cfg["heal_pct"], cfg["heal_presses"] = "50-70", 3
        cfg["return_grounds"] = [int(x) for x in self.v_ret_grounds.get().replace("번", " ").replace(",", " ").split() if x.isdigit() and 1 <= int(x) <= 60]
        try:
            a = float(self.v_hunt_lo.get().replace(",", "."))
            b = float(self.v_hunt_hi.get().replace(",", "."))
        except ValueError:
            a, b = 3.0, 5.0
        a = max(0.5, a)
        cfg["hunt_min_min"], cfg["hunt_min_max"] = a, max(a, b)
        try:
            ta, tb = int(float(self.v_tour_a.get())), int(float(self.v_tour_b.get()))
            if ta > tb:
                ta, tb = tb, ta
            cfg["tour"] = [g for g in range(max(1, ta), min(60, tb) + 1) if g not in (14, 23)]   # dungeons 14 / 23 are never visited
        except ValueError:
            cfg["tour"] = []
        try:
            lo = max(3.0, float(self.v_tour_min.get().replace(",", ".")))
            hi = max(lo, float(self.v_tour_max.get().replace(",", ".")))
        except ValueError:
            lo, hi = 15.0, 25.0
        cfg["tour_min_lo"], cfg["tour_min_hi"] = lo, hi
        try:                                           # "up to +N" and "N items per try" from the tour tab
            self.v_lvn.set(int(self.v_enh_lv.get()))
            self.v_lvp.set(int(self.v_enh_lv.get()))
            self.v_items.set(int(self.v_enh_cnt.get()))
            cfg["max_enhance_level"] = cfg["priority_enhance_level"] = int(self.v_enh_lv.get())
            cfg["bulk_items"] = int(self.v_enh_cnt.get())
        except Exception:
            pass
        cfg["sub_grounds"] = [int(x) for x in self.v_sub_ground.get().replace(",", " ").split() if x.isdigit() and 1 <= int(x) <= 60] or [47]
        cfg["farm_dismantle_only"] = bool(self.v_farm_dis.get())
        cfg["bulk_items"] = int(self.v_enh_cnt.get())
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
        self._who_started("start loop=%s" % loop)
        self.save()
        if self.do_update(resume_loop=loop):
            return                                  # the program restarts itself after an update of this window
        self.stop_event.clear()
        STOP_FLAG.clear()
        self.running = True
        self.btn.config(text="정지", bg="#c62828", state="normal")
        self.thread = threading.Thread(target=self.worker, args=(loop,), daemon=True, name="job-main")
        self.thread.start()
        self.root.after(1500, self.auto_mini)

    def finish(self):
        try:
            import keyfocus
            keyfocus.release_topmost()
        except Exception:
            pass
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
        if loop and self._deadline_override:                 # restarted after an update: keep the original end time
            t_end = float(self._deadline_override)
            hours = max(0.0, (t_end - time.time()) / 3600.0)
        self._deadline_override = None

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
                if FROZEN and self.v_auto.get() and not self.stop_event.is_set():
                    try:
                        if self.auto_update() == "restart":
                            self.set_status("조작창이 업데이트돼서 다시 켜는 중...")
                            self.root.after(0, lambda: self.restart_app(resume_loop=True, deadline=t_end))
                            time.sleep(5)
                            break
                    except Exception:
                        pass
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
        was_ins = False
        while True:
            try:
                down = bool(get_state(0x2E) & 0x8000)         # VK_DELETE
                if down and not was_down:
                    alive = [t for t in threading.enumerate() if t.name.startswith("job")]
                    self._sub_wait = None
                    if self.running or alive:             # also stops left-over job / guard threads
                        self._user_stop = True
                        self._rehunt = None
                        forget_last_job()
                        self.ulog("STOP: the Delete key was pressed -> the hunt will not be continued by itself")
                        STOP_FLAG.set()
                        self.stop_event.set()
                        self.set_status("Delete 키 눌림 - 모두 멈추는 중...")
                    try:
                        import keyfocus
                        keyfocus.release_topmost()
                    except Exception:
                        pass
                was_down = down
                ins = bool(get_state(0x2D) & 0x8000)          # VK_INSERT: start / continue the auto loop
                if ins and not was_ins and not self.running and not self.test_busy and not os.path.exists(NO_INSERT_FILE):
                    self.set_status("Insert 키 눌림 - 이어서 시작")
                    self.root.after(0, self.insert_pressed)
                was_ins = ins
            except Exception:
                pass
            time.sleep(0.03)

    def insert_pressed(self):
        """Insert resumes the job of the tab that is in front (hunt-only tab or the collection tab)."""
        try:
            cur = self.nb.tab(self.nb.select(), "text")
        except Exception:
            cur = ""
        self.ulog("START REASON: the Insert key was pressed (tab: %s)" % cur)
        if "귀환" in cur:
            self.run_test(self.tlog_h, self._job_hunt, "run")
        else:
            self.run_test(self.tlog0, self._job_auto, "run")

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
