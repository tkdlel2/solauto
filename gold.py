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
DIGIT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "gold_digits2")
SAMPLE_DIR = "gold_samples"
GW, GH = 8, 12


def _mask(img):
    x0, y0, x1, y1 = REGION
    g = cv2.cvtColor(img[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)
    return (g > 170).astype(np.uint8) * 255


def _segment(m):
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
        out.append((s, x - s, int(rows.min()), int(rows.max()) + 1))
    return out


def glyphs(img):
    """Cut-out digit glyphs (x, w, h, mask) from left to right. The coin icon at the left is dropped and the text is cut to the
    digit band (a comma tail touching a digit must not make it taller); commas and other short glyphs are dropped."""
    m = _mask(img)
    m[:, :18] = 0                      # the coin icon (its bright part can be any height): digits start right of x = 18
    first = _segment(m)
    digits = [p for p in first if 8 <= p[3] - p[2] <= 11]
    if not digits:
        return []
    top = min(p[2] for p in digits)
    bot = top + 9
    m2 = np.zeros_like(m)
    m2[top:bot, :] = m[top:bot, :]
    out = []
    for (s, w, r0, r1) in _segment(m2):
        piece = m2[r0:r1, s:s + w]
        out.append((s, w, piece.shape[0], piece))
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


def read_gold_range(img):
    """(low, high) of the Nine. Unreadable digits count as 0 for low and 9 for high; the number of digits is known from the
    glyph count (the thousands commas are dropped as short glyphs), so the size of the number is known even then.
    Returns None when no digit could be cut out."""
    return _read(img)


def read_gold(img):
    r = _read(img)
    return r[0] if r and r[0] == r[1] else None


def _read(img):
    tpl = _templates()
    gl = glyphs(img)
    if not gl or not tpl:
        return None
    digits, bad, unknown = [], False, []
    for x, w, h, m in gl:
        a = _norm(m)
        sc = {}
        for d, ts in tpl.items():
            for t in ts:
                c = float(np.corrcoef(a.ravel(), _norm(t).ravel())[0, 1])
                if c == c and c > sc.get(d, -1.0):
                    sc[d] = c
        ranked = sorted(((v, d) for d, v in sc.items()), reverse=True) or [(0.0, -1)]
        best = ranked[0]
        second = ranked[1][0] if len(ranked) > 1 else -1.0
        # sub-pixel jitter changes the pictures a little: accept a clear winner even when it is not a perfect copy
        ok = best[0] >= 0.7 or (best[0] >= 0.55 and best[0] - second >= 0.2)
        if not ok:
            bad = True
            unknown.append(len(digits))
            try:
                os.makedirs(SAMPLE_DIR, exist_ok=True)
                cv2.imwrite(os.path.join(SAMPLE_DIR, "unk_%s_%d.png" % (time.strftime("%H%M%S"), int(m.sum()) % 997)), m)
            except Exception:
                pass
        digits.append(best[1])
    if len(digits) < 4:
        return None
    lo = [0 if i in unknown else d for i, d in enumerate(digits)]
    hi = [9 if i in unknown else d for i, d in enumerate(digits)]
    return int("".join(map(str, lo))), int("".join(map(str, hi)))


def learn(win, value):
    """The Nine on the field screen are `value` right now: cuts the digit pictures and keeps them as templates."""
    txt = "".join(c for c in str(value) if c.isdigit() or c == "?")      # "?" = digit that may have changed meanwhile: not learned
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
        if d == "?":
            continue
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
