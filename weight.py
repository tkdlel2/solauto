import json
import os
import time
import cv2
import numpy as np
from bot import find_game_window
from fav_cleanup import shot, click_n

# weight.py - reads the bag weight (the gold "62.23%" above the item grid of the bag window).
#   Digits are read with small pictures of every digit (weight_digits/d0.png ... d9.png) that are learned from the
#   game itself: `sample` saves the region + the cut-out glyphs (weight_samples/), a person (or Claude) names the digits
#   once, then read() works.  Until all ten digits are known read() returns None for unknown digits.

REGION = (915, 126, 1020, 152)        # x0, y0, x1, y1 of the weight text on the 1267x722 picture (bag window open)
BAG_ICON = (1162, 66)
CLOSE_X = (1218, 62)
DIGIT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "weight_digits")
SAMPLE_DIR = "weight_samples"
GW, GH = 8, 12                         # glyphs are compared at this size


def log(t):
    print(t)


def bag_is_open(img):
    """The bag window shows the weight text; look for gold text pixels in the region."""
    return len([g for g in glyphs(img) if g[2] >= 8 and g[1] <= 9]) >= 3


def gold_mask(reg):
    b, g, r = reg[:, :, 0].astype(int), reg[:, :, 1].astype(int), reg[:, :, 2].astype(int)
    gold = (r > 110) & (r - b > 40)
    green = (g > 110) & (g - b > 40) & (g - r > 15)      # the text turns green when the bag is light (< 50%)
    return (gold | green).astype(np.uint8)


def glyphs(img):
    """Cut the weight text into glyphs by empty columns. Returns list of (x, w, h, mask_crop), left to right.
    Only rows 8..22 of the region are used (the text line); the icon at the left is skipped (x < 18)."""
    x0, y0, x1, y1 = REGION
    reg = img[y0:y1, x0:x1]
    m = gold_mask(reg)
    m[:9, :] = 0
    m[22:, :] = 0
    m[:, :18] = 0
    cols = m.sum(axis=0) > 0
    out = []
    x = 0
    W = m.shape[1]
    while x < W:
        if cols[x]:
            s = x
            while x < W and cols[x]:
                x += 1
            sub = m[:, s:x]
            ys = np.where(sub.sum(axis=1) > 0)[0]
            if len(ys):
                crop = (sub[ys[0]:ys[-1] + 1] * 255).astype(np.uint8)
                # a lone background pixel above / below the digit (orange text on a bright ground) made it 10 rows high
                while crop.shape[0] > 3 and (crop[-1] > 0).sum() <= 1:
                    crop = crop[:-1]
                while crop.shape[0] > 3 and (crop[0] > 0).sum() <= 1:
                    crop = crop[1:]
                out.append((s, x - s, int(crop.shape[0]), crop))
        else:
            x += 1
    return out


def _templates():
    """{digit: [glyph pictures]} - several pictures per digit are allowed: d5.png, d5_1.png, d5_2.png ..."""
    t = {}
    if not os.path.isdir(DIGIT_DIR):
        return t
    for fn in sorted(os.listdir(DIGIT_DIR)):
        if fn.startswith("d") and fn.endswith(".png") and fn[1].isdigit():
            g = cv2.imread(os.path.join(DIGIT_DIR, fn), cv2.IMREAD_GRAYSCALE)
            if g is not None:
                t.setdefault(int(fn[1]), []).append(g)
    return t


def _norm(g):
    return cv2.resize(g, (GW, GH), interpolation=cv2.INTER_AREA).astype(np.float32)


def read(img):
    """Weight in percent (float) or None. Digits are the tall glyphs (height >= 9); the dot and the % sign are ignored."""
    tpl = _templates()
    gl = [g for g in glyphs(img) if g[2] >= 8 and g[1] <= 9]
    if not gl:
        return None
    if not tpl:
        tpl = {}
    digits = []
    bad = False
    for x, w, h, m in gl:
        a = _norm(m)
        best = max([(float(np.corrcoef(a.ravel(), _norm(t).ravel())[0, 1]), d) for d, ts in tpl.items() for t in ts] or [(0.0, -1)])
        if best[0] < 0.7:
            bad = True
            _save_unknown(m)
        digits.append(best[1])
    if bad:
        _save_region(img)
        return None
    # the text is "NN.NN%" (the % sign is wide / low, so it is not a digit glyph): the first two digits are the integer part
    if len(digits) < 3:
        return None
    ip = digits[:-2] if len(digits) >= 4 else digits[:1]
    frac = digits[-2:] if len(digits) >= 4 else digits[1:]
    return float("".join(map(str, ip)) + "." + "".join(map(str, frac)))


def _save_region(img):
    try:
        os.makedirs(SAMPLE_DIR, exist_ok=True)
        x0, y0, x1, y1 = REGION
        cv2.imwrite(os.path.join(SAMPLE_DIR, "reg_%s.png" % time.strftime("%H%M%S")), img[y0:y1, x0:x1])
    except Exception:
        pass


def _save_unknown(m):
    """Keeps pictures of digits that are not learned yet, so they can be named later (weight_samples/unk_*.png)."""
    try:
        os.makedirs(SAMPLE_DIR, exist_ok=True)
        cv2.imwrite(os.path.join(SAMPLE_DIR, "unk_%s_%d.png" % (time.strftime("%H%M%S"), int(m.sum()) % 997)), m)
    except Exception:
        pass


def open_bag(win):
    img = shot(win)
    if bag_is_open(img):
        return img
    click_n(win, BAG_ICON[0], BAG_ICON[1], 1.5)
    return shot(win)


def close_bag(win):
    if bag_is_open(shot(win)):
        click_n(win, CLOSE_X[0], CLOSE_X[1], 1.0)


LAST_FULL = False          # True when the bag's slot counter (top right, e.g. 100/100) is red = every slot is used


def bag_full(img):
    """The slot counter 'N/100' above the item grid turns red when the bag is full."""
    try:
        r = img[124:152, 1100:1190].astype(int)
        b, g, rr = r[:, :, 0], r[:, :, 1], r[:, :, 2]
        return int(((rr > 120) & (rr - g > 50) & (rr - b > 50)).sum()) >= 40
    except Exception:
        return False


def weight_now(win):
    """Opens the bag, reads the weight (and whether all slots are used -> LAST_FULL), closes the bag. None when unreadable."""
    global LAST_FULL
    img = open_bag(win)
    w = read(img)
    LAST_FULL = bag_full(img)
    if LAST_FULL:
        log("bag slots are full (counter is red)")
    close_bag(win)
    return w


def sample(win):
    """Saves what the program sees (for naming the digits once)."""
    os.makedirs(SAMPLE_DIR, exist_ok=True)
    ts = time.strftime("%H%M%S")
    try:
        import gold as GD
        GD.sample(win)                         # also saves the field screen + the Nine number pictures (gold_samples/)
    except Exception as e:
        log("gold sample failed: %s" % e)
    img = open_bag(win)
    x0, y0, x1, y1 = REGION
    cv2.imwrite(os.path.join(SAMPLE_DIR, "region_%s.png" % ts), img[y0:y1, x0:x1])
    gl = glyphs(img)
    log("found %d glyphs: %s" % (len(gl), [(g[0], g[1], g[2]) for g in gl]))
    for k, (x, w, h, m) in enumerate(gl):
        cv2.imwrite(os.path.join(SAMPLE_DIR, "g_%s_%d.png" % (ts, k)), m)
    close_bag(win)


def main(mode="read"):
    win = find_game_window()
    if win is None:
        log("game window not found")
        return
    if mode == "sample":
        sample(win)
    else:
        w = weight_now(win)
        log("bag weight: %s" % ("unreadable (digits not learned yet?)" if w is None else "%.2f%%" % w))
