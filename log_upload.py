import base64, hashlib, json, os, re, socket, threading, time, urllib.request, urllib.error

# log_upload.py - every 5 minutes the last part of bot_log.txt goes to a PRIVATE GitHub repository (logs/PC-xxxxxx.txt)
# so that Claude can read the logs of every computer.  The token stays on this computer only (log_token.dat, never uploaded).
REPO = "tkdlel2/solauto-logs"
LINES = 500
BASE = os.path.dirname(os.path.abspath(__file__))
_started = [False]


def _base():
    try:
        import sys
        if getattr(sys, "frozen", False):
            return os.path.dirname(sys.executable)
    except Exception:
        pass
    return BASE


def token_file():
    return os.path.join(_base(), "log_token.dat")


def get_token():
    try:
        with open(token_file(), "r", encoding="utf-8") as f:
            return f.read().strip()
    except Exception:
        return ""


def save_token(t):
    with open(token_file(), "w", encoding="utf-8") as f:
        f.write((t or "").strip())


def name_file():
    return os.path.join(_base(), "log_name.txt")


def get_name():
    try:
        with open(name_file(), "r", encoding="utf-8") as f:
            return re.sub(r"[^0-9A-Za-z가-힣_-]", "", f.read().strip())[:12]
    except Exception:
        return ""


def save_name(n):
    with open(name_file(), "w", encoding="utf-8") as f:
        f.write(re.sub(r"[^0-9A-Za-z가-힣_-]", "", (n or "").strip())[:12])


def pc_id():
    h = hashlib.sha1(socket.gethostname().encode("utf-8", "ignore")).hexdigest()[:6]
    nm = get_name()
    return ("PC%s-%s" % (nm, h)) if nm else ("PC-" + h)


def _clean(text):
    text = re.sub(r"(?i)([A-Z]:\\Users\\)[^\\/\s]+", r"\1*", text)      # no user-folder names
    return text


def _api(method, path, token, body=None):
    req = urllib.request.Request("https://api.github.com/repos/%s/contents/%s" % (REPO, path),
                                 data=None if body is None else json.dumps(body).encode(),
                                 method=method,
                                 headers={"Authorization": "Bearer " + token, "User-Agent": "SolAuto",
                                          "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


import threading as _th
_LOCK = _th.Lock()


def _put_retry(path, tok, body):
    """PUT with the current sha; a 409 ('is at X but expected Y') means another upload changed the file in between -> fetch the sha again and retry."""
    last = None
    for _ in range(4):
        sha = None
        try:
            sha = _api("GET", path, tok).get("sha")
        except urllib.error.HTTPError as e:
            if e.code not in (404, 409):
                return "http %s" % e.code
        b = dict(body)
        if sha:
            b["sha"] = sha
        try:
            _api("PUT", path, tok, b)
            return "ok"
        except urllib.error.HTTPError as e:
            try:
                msg = e.read().decode("utf-8", "ignore")[:150]
            except Exception:
                msg = ""
            last = "http %s %s" % (e.code, msg)
            if e.code not in (409, 422):
                return last
            time.sleep(1.5)
    return last


def upload_shot():
    """The latest picture of the GAME window only (never the whole desktop) -> logs/<pc>.jpg"""
    tok = get_token()
    if not tok:
        return "no token"
    try:
        import io
        import pygetwindow as gw
        from PIL import ImageGrab
        ws = [w for w in gw.getWindowsWithTitle("SOL") if "enchant" in (w.title or "").lower() and w.width > 300]
        if not ws:
            return "no game window"
        w = ws[0]
        im = ImageGrab.grab(bbox=(max(0, w.left), max(0, w.top), w.left + w.width, w.top + w.height)).convert("RGB")
        if im.width > 1000:
            im = im.resize((1000, int(im.height * 1000 / im.width)))
        bio = io.BytesIO()
        im.save(bio, "JPEG", quality=70)
        path = "logs/%s.jpg" % pc_id()
        body = {"message": "shot " + pc_id(), "content": base64.b64encode(bio.getvalue()).decode()}
        with _LOCK:
            return _put_retry(path, tok, body)
    except Exception as e:
        return "shot failed: %r" % (e,)


ERR_WORDS = ("Traceback", "error", "failed", "실패", "did not start", "could not", "screen grab failed", "returned to town",
             "died", "stuck", "no sign of hunting", "still nothing")


def upload_once():
    tok = get_token()
    if not tok:
        return "no token"
    src = os.path.join(_base(), "bot_log.txt")
    if not os.path.exists(src):
        return "no log"
    with open(src, "r", encoding="utf-8", errors="replace") as f:
        lines = f.read().splitlines()[-LINES:]
    head = "# %s | uploaded %s | lines %d\n" % (pc_id(), time.strftime("%Y-%m-%d %H:%M:%S"), len(lines))
    data = _clean(head + "\n".join(lines) + "\n")
    path = "logs/%s.txt" % pc_id()
    body = {"message": "log " + pc_id(), "content": base64.b64encode(data.encode("utf-8")).decode()}
    with _LOCK:
        return _put_retry(path, tok, body)


def _loop():
    """Every minute: new error-like lines in the log -> send log + game picture right away (at most every 10 min);
    otherwise the log goes up every 5 minutes while it changes."""
    last_sig = None
    last_n = None
    last_up = 0.0
    last_err = 0.0
    while True:
        try:
            p = os.path.join(_base(), "bot_log.txt")
            if get_token() and os.path.exists(p):
                sig = os.path.getmtime(p)
                if sig != last_sig:
                    with open(p, "r", encoding="utf-8", errors="replace") as f:
                        lines = f.read().splitlines()
                    n = len(lines)
                    new = lines[last_n:] if last_n is not None and n >= last_n else []
                    bad = [x for x in new if any(w in x for w in ERR_WORDS) and "returned to town" not in x]
                    now = time.time()
                    if bad and now - last_err > 600:
                        if upload_once() == "ok":
                            upload_shot()
                            last_err = last_up = now
                            last_sig, last_n = sig, n
                    elif now - last_up > 300:
                        if upload_once() == "ok":
                            last_up = now
                            last_sig, last_n = sig, n
                    else:
                        pass
                    if last_n is None:
                        last_n = n
                elif time.time() - last_up > 1800:
                    # heartbeat: the log did not change for 30 min (idle / stopped hunt) -> still refresh the upload time,
                    # so 'program alive but idle' can be told apart from 'computer off / program dead'
                    if upload_once() == "ok":
                        last_up = time.time()
        except Exception:
            pass
        time.sleep(60)


def start():
    if _started[0]:
        return
    _started[0] = True
    threading.Thread(target=_loop, daemon=True, name="logup").start()
