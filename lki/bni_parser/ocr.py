import re
import cv2
import numpy as np
import pytesseract
from . import config  # noqa: F401

WHITELIST = "0123456789,.+-"

LEVELS = [
    [(0, 2, 7)],
    [(0, 3, 7), (0, 4, 7), (-35, 3, 7)],
    [(0, 3, 8), (-35, 2, 7), (-70, 3, 7), (0, 5, 7), (-35, 4, 8)],
]


def load_gray(img_path):
    gray = cv2.imread(img_path, cv2.IMREAD_GRAYSCALE)
    if gray is None:
        raise FileNotFoundError(img_path)
    if np.bincount(gray.ravel(), minlength=256).argmax() < 128:
        gray = 255 - gray
    return gray


def auto_threshold(gray, margin=40):
    bg = int(np.bincount(gray.ravel(), minlength=256).argmax())
    return int(min(max(bg - margin, 120), 245))


def binarize(gray, thresh):
    return cv2.threshold(gray, thresh, 255, cv2.THRESH_BINARY)[1]


def ocr_words(bw, psm=6):
    df = pytesseract.image_to_data(
        bw, lang="ind+eng", config=f"--psm {psm}",
        output_type=pytesseract.Output.DATAFRAME)
    df = df.dropna(subset=["text"])
    df["text"] = df["text"].astype(str).str.strip()
    df = df[(df.text != "") & (df.conf > 0)].copy()
    df["cy"] = df.top + df.height / 2
    df["right"] = df.left + df.width
    return df[["left", "top", "width", "height", "right", "cy", "conf", "text"]].reset_index(drop=True)


def ocr_page(img_path, psm=6, thresh=None, debug_path=None):
    gray = load_gray(img_path)
    bw = binarize(gray, thresh or auto_threshold(gray))
    if debug_path:
        cv2.imwrite(debug_path, bw)
    return ocr_words(bw, psm)


def _right_group(bw, gap):
    xs = np.where((bw < 128).any(axis=0))[0]
    if len(xs) == 0:
        return None
    right = int(xs[-1])
    left = right
    for x in xs[::-1][1:]:
        if left - x > gap:
            break
        left = int(x)
    return left, right + 1


def baca_angka(gray_cell, thresh, scale=2, psm=7, gap=14):
    bw = binarize(gray_cell, thresh)
    garis = (bw < 128).mean(axis=1) > 0.9 
    bw[garis, :] = 255
    grp = _right_group(bw, gap)
    if grp is None:
        return ""
    x0, x1 = grp
    ys = np.where((bw[:, x0:x1] < 128).any(axis=1))[0]
    if len(ys) == 0:
        return ""
    crop = bw[max(ys.min() - 4, 0): ys.max() + 5, max(x0 - 4, 0): x1 + 4]
    big = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    big = cv2.copyMakeBorder(big, 20, 20, 20, 20, cv2.BORDER_CONSTANT, value=255)
    txt = pytesseract.image_to_string(
        big, lang="eng",
        config=f"--psm {psm} -c tessedit_char_whitelist={WHITELIST}")
    return txt.strip()


def _ke_int(txt):
    d = re.sub(r"\D", "", txt or "")
    return int(d) if d else None


class CellReader:

    def __init__(self, gray, thresh, gap):
        self.gray, self.thresh, self.gap = gray, thresh, gap
        self._cache = {}

    def _teks(self, box, cfg):
        key = (box, cfg)
        if key not in self._cache:
            x0, y0, x1, y1 = box
            cell = self.gray[max(y0, 0):y1, max(x0, 0):x1]
            dt, scale, psm = cfg
            self._cache[key] = (
                baca_angka(cell, max(self.thresh + dt, 60), scale, psm, self.gap)
                if cell.size else "")
        return self._cache[key]

    def kandidat(self, box, level):
        out = []
        for lv in range(min(level, len(LEVELS) - 1) + 1):
            for cfg in LEVELS[lv]:
                v = _ke_int(self._teks(box, cfg))
                if v is not None and v not in out:
                    out.append(v)
        return out