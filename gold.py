import os
import time
import cv2
import numpy as np
from bot import find_game_window
from fav_cleanup import shot

# gold.py - reads the Nine (the orange-crystal number at the top of the field screen, e.g. "2,110,334").
#   Digits are compared with small pictures gold_digits/d0.png ... d9.png (learned once from gold_samples/).
#   read_gold(img) returns an int, or None when the number cannot be read (unknown digit pictures are saved).

REGION = (640, 42, 740, 68)           # x0, y0, x1, y1 on the 1267x722 picture (tuned after the first samples)
DIGIT_DIR = "gold_digits"
SAMPLE_DIR = "gold_samples"
GW, GH = 8, 12


def _mask(img):
    x0, y0, x1, y1 = REGION
    g = cv2.cvtColor(img[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)
    return (g > 170).astype(np.uint8) * 255


def glyphs(img):
    """Cut-out digit glyphs (x, w, h, mask) from left to right; commas (short glyphs) are dropped."""
    m = _mask(img)
    cols = m.sum(axis=0) > 0
    out, x = [], 0
    W = m.shape[1]
    while x < W:
        if not cols[x]:
            x += 1
            continue
        s = x
        while x < W and cols[x]:
            x += 1
        piece = m[:, s:x]
        rows = np.where(piece.sum(axis=1) > 0)[0]
        if len(rows) == 0:
            continue
        piece = piece[rows.min():rows.max() + 1]
        out.append((s, piece.shape[1], piece.shape[0], piece))
    return [g for g in out if g[2] >= 7]


def _norm(m):
    return cv2.resize(m, (GW, GH), interpolation=cv2.INTER_AREA).astype(np.float32)


def _templates():
    t = {}
    if not os.path.isdir(DIGIT_DIR):
        return t
    for f in sorted(os.listdir(DIGIT_DIR)):
        if f.startswith("d") and f.endswith(".png"):
            im = cv2.imread(os.path.join(DIGIT_DIR, f), 0)
            if im is not None:
                t.setdefault(int(f[1]), []).append(im)
    return t


def read_gold(img):
    tpl = _templates()
    gl = glyphs(img)
    if not gl or not tpl:
        return None
    digits, bad = [], False
    for x, w, h, m in gl:
        a = _norm(m)
        best = max([(float(np.corrcoef(a.ravel(), _norm(t).ravel())[0, 1]), d) for d, ts in tpl.items() for t in ts] or [(0.0, -1)])
        if best[0] < 0.7:
            bad = True
            try:
                os.makedirs(SAMPLE_DIR, exist_ok=True)
                cv2.imwrite(os.path.join(SAMPLE_DIR, "unk_%s_%d.png" % (time.strftime("%H%M%S"), int(m.sum()) % 997)), m)
            except Exception:
                pass
        digits.append(best[1])
    if bad or len(digits) < 4:
        return None
    return int("".join(map(str, digits)))


def learn(win, value):
    """The Nine on the field screen are `value` right now: cuts the digit pictures and keeps them as templates."""
    txt = "".join(c for c in str(value) if c.isdigit())
    img = shot(win)
    gl = glyphs(img)
    print("glyphs found: %d, digits typed: %d (%s)" % (len(gl), len(txt), txt))
    if len(gl) != len(txt):
        sample(win)
        print("count differs -> nothing learned (picture saved in %s)" % SAMPLE_DIR)
        return False
    os.makedirs(DIGIT_DIR, exist_ok=True)
    tag = time.strftime("%H%M%S")
    for k, ((x, w, h, m), d) in enumerate(zip(gl, txt)):
        cv2.imwrite(os.path.join(DIGIT_DIR, "d%s_%s%d.png" % (d, tag, k)), m)
    have = sorted(set(f[1] for f in os.listdir(DIGIT_DIR) if f.startswith("d") and f.endswith(".png")))
    print("learned. digits known now: %s" % " ".join(have))
    return True


def sample(win):
    os.makedirs(SAMPLE_DIR, exist_ok=True)
    img = shot(win)
    ts = time.strftime("%H%M%S")
    x0, y0, x1, y1 = REGION
    cv2.imwrite(os.path.join(SAMPLE_DIR, "region_%s.png" % ts), img[y0:y1, x0:x1])
    cv2.imwrite(os.path.join(SAMPLE_DIR, "full_%s.png" % ts), img)
    for k, (x, w, h, m) in enumerate(glyphs(img)):
        cv2.imwrite(os.path.join(SAMPLE_DIR, "g_%s_%d.png" % (ts, k)), m)


def main(mode="read"):
    win = find_game_window()
    if win is None:
        return
    if mode == "sample":
        sample(win)
    elif str(mode).startswith("learn:"):
        learn(win, mode.split(":", 1)[1])
    else:
        print("Nine:", read_gold(shot(win)))
