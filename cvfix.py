"""cvfix.py - OpenCV cannot read or write picture files whose folder path has non-English letters (e.g. C:\\Users\\<name>\\...).
Importing this file replaces cv2.imread / cv2.imwrite with versions that work with any path."""
import os
import cv2
import numpy as np

if not getattr(cv2, "_solauto_patched", False):
    _read, _write = cv2.imread, cv2.imwrite

    def imread(path, flags=cv2.IMREAD_COLOR):
        try:
            data = np.fromfile(path, dtype=np.uint8)
            if data.size:
                img = cv2.imdecode(data, flags)
                if img is not None:
                    return img
        except Exception:
            pass
        try:
            return _read(path, flags)
        except Exception:
            return None

    def imwrite(path, img, params=None):
        try:
            ext = os.path.splitext(str(path))[1] or ".png"
            ok, buf = cv2.imencode(ext, img, params if params is not None else [])
            if ok:
                d = os.path.dirname(str(path))
                if d:
                    os.makedirs(d, exist_ok=True)
                buf.tofile(str(path))
                return True
        except Exception:
            pass
        try:
            return _write(path, img) if params is None else _write(path, img, params)
        except Exception:
            return False

    cv2.imread, cv2.imwrite = imread, imwrite
    cv2._solauto_patched = True
