"""helpdesk.py - log, status and 'leave a question for the user' helpers (no game logic here)."""
import datetime
import json
import os
import re
import time

import cv2

BASE = os.path.dirname(os.path.abspath(__file__))


def p(name):
    return os.path.join(BASE, name)


def now():
    return datetime.datetime.now().strftime("%m-%d %H:%M:%S")


def log(msg):
    line = "[%s] %s" % (now(), msg)
    print(line, flush=True)
    try:
        with open(p("bot_log.txt"), "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def status(text):
    try:
        with open(p("status.txt"), "w", encoding="utf-8") as f:
            f.write("[%s] %s\n" % (now(), text))
    except Exception:
        pass


def _load(name, default):
    try:
        with open(p(name), "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _save(name, data):
    with open(p(name), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def ask(qid, text, options, default, img=None, timeout=120):
    """Leave a question in questions.txt (with a picture) and wait for an answer in answers.txt.
    options: {"A": "meaning", "B": "meaning"}; default: key used when nobody answers in time.
    An answer written as 'Q5: B*' (with a star) is remembered for the same qid in rules.json."""
    rules = _load("rules.json", {})
    if qid in rules and rules[qid] in options:
        log("rule: %s -> %s (remembered)" % (qid, rules[qid]))
        return rules[qid]

    state = _load("state.json", {"q": 0})
    state["q"] += 1
    n = state["q"]
    _save("state.json", state)

    pic = ""
    if img is not None:
        pic = "question_%d.png" % n
        cv2.imwrite(p(pic), img)
    with open(p("questions.txt"), "a", encoding="utf-8") as f:
        f.write("\n[Q%d] %s  (%s)\n%s\n" % (n, now(), qid, text))
        for k, v in options.items():
            f.write("   %s) %s%s\n" % (k, v, "   <- default" if k == default else ""))
        if pic:
            f.write("   picture: %s\n" % pic)
        f.write("   Answer: write a line like  Q%d: %s  in answers.txt  (add * to remember it: Q%d: %s*)\n"
                % (n, default, n, default))
        f.write("   If nobody answers within %d seconds, '%s' is chosen.\n" % (timeout, default))
    log("QUESTION Q%d (%s): %s -> waiting %ds for answers.txt, default %s" % (n, qid, text, timeout, default))
    status("waiting for your answer to Q%d (see questions.txt)" % n)

    end = time.time() + timeout
    pat = re.compile(r"^\s*Q%d\s*[:=]\s*([A-Za-z0-9_]+)(\*?)" % n, re.M)
    while time.time() < end:
        try:
            with open(p("answers.txt"), "r", encoding="utf-8") as f:
                m = pat.findall(f.read())
        except Exception:
            m = []
        if m:
            key, star = m[-1]
            if key in options:
                log("answer to Q%d: %s%s" % (n, key, " (remembered)" if star else ""))
                if star:
                    rules[qid] = key
                    _save("rules.json", rules)
                return key
        time.sleep(3)
    log("no answer to Q%d -> default %s" % (n, default))
    return default
