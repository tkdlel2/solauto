"""updater.py - optional download of newer program files.
Set "update_url" in config.json to a web folder that contains manifest.json:
   {"files": {"round_runner.py": "<sha256>", ...}}
Only plain .py files with simple names are accepted, every file is checked against its sha256,
the old file is copied to the 'backup' folder first. Nothing is downloaded when update_url is empty."""
import hashlib
import os
import re
import shutil
import time
import urllib.request
import json

import helpdesk as H

SAFE_NAME = re.compile(r"^[A-Za-z0-9_]+\.py$")


def _get(url):
    with urllib.request.urlopen(url, timeout=20) as r:
        return r.read()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def check_and_apply(cfg):
    url = (cfg.get("update_url") or "").rstrip("/")
    if not url:
        return []
    try:
        manifest = json.loads(_get(url + "/manifest.json").decode("utf-8"))
    except Exception as e:
        H.log("update check failed: %s" % e)
        return []
    changed = []
    for name, digest in manifest.get("files", {}).items():
        if not SAFE_NAME.match(name):
            continue
        path = H.p(name)
        local = sha(open(path, "rb").read()) if os.path.exists(path) else ""
        if local != digest:
            changed.append((name, digest))
    if not changed:
        return []
    names = [n for n, _ in changed]
    if not cfg.get("auto_apply_updates", False):
        H.log("updates available (auto_apply_updates is false): %s" % ", ".join(names))
        return []
    applied = []
    os.makedirs(H.p("backup"), exist_ok=True)
    for name, digest in changed:
        try:
            data = _get(url + "/" + name)
            if sha(data) != digest:
                H.log("update skipped (checksum mismatch): %s" % name)
                continue
            compile(data, name, "exec")           # must at least be valid Python
            if os.path.exists(H.p(name)):
                shutil.copy2(H.p(name), H.p("backup/%s.%d" % (name, int(time.time()))))
            with open(H.p(name), "wb") as f:
                f.write(data)
            applied.append(name)
        except Exception as e:
            H.log("update failed for %s: %s" % (name, e))
    if applied:
        H.log("updated files: %s" % ", ".join(applied))
    return applied
