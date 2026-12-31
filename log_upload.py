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
    sha = None
    try:
        sha = _api("GET", path, tok).get("sha")
    except urllib.error.HTTPError as e:
        if e.code not in (404, 409):          # 409 = the log repository is still empty (no file yet)
            return "http %s" % e.code
    body = {"message": "log " + pc_id(), "content": base64.b64encode(data.encode("utf-8")).decode()}
    if sha:
        body["sha"] = sha
    try:
        _api("PUT", path, tok, body)
    except urllib.error.HTTPError as e:
        try:
            msg = e.read().decode("utf-8", "ignore")[:150]
        except Exception:
            msg = ""
        return "http %s %s" % (e.code, msg)
    return "ok"


def _loop():
    last = None
    while True:
        try:
            p = os.path.join(_base(), "bot_log.txt")
            sig = os.path.getmtime(p) if os.path.exists(p) else None
            if get_token() and sig != last:
                if upload_once() == "ok":
                    last = sig
        except Exception:
            pass
        time.sleep(300)


def start():
    if _started[0]:
        return
    _started[0] = True
    threading.Thread(target=_loop, daemon=True, name="logup").start()
