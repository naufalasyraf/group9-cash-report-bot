"""Tesseract sebagai pembaca kedua: memeriksa apakah nominal dan tanggal dari AI
juga ditemukan pada teks hasil OCR. Hasil True/False/None (None = OCR tidak aktif)."""
from __future__ import annotations

import io
import re
from datetime import datetime

BULAN_ID = ["januari", "februari", "maret", "april", "mei", "juni", "juli",
            "agustus", "september", "oktober", "november", "desember"]
BULAN_EN = ["january", "february", "march", "april", "may", "june", "july",
            "august", "september", "october", "november", "december"]


def baca_teks(gambar: bytes, settings) -> str | None:
    if not settings.use_tesseract:
        return None
    try:
        import pytesseract
        from PIL import Image
    except ImportError:
        return None
    if settings.tesseract_cmd:
        pytesseract.pytesseract.tesseract_cmd = settings.tesseract_cmd
    try:
        img = Image.open(io.BytesIO(gambar)).convert("L")  # skala abu-abu
        try:
            return pytesseract.image_to_string(img, lang="ind+eng", config="--psm 6")
        except pytesseract.TesseractError:
            return pytesseract.image_to_string(img, lang="eng", config="--psm 6")
    except Exception:
        return None


def angka_dalam(teks: str) -> set:
    """Semua angka bulat (rupiah) yang tampak pada teks; desimal ,00 atau .00 dibuang."""
    hasil = set()
    for tok in re.findall(r"\d[\d.,]*", teks or ""):
        if re.search(r"[.,]\d{2}$", tok) and len(re.sub(r"\D", "", tok)) > 2:
            tok = tok[:-3]
        digit = re.sub(r"\D", "", tok)
        if digit:
            hasil.add(int(digit))
    return hasil


def cek_nominal(teks: str | None, nominal) -> bool | None:
    if teks is None or nominal in (None, ""):
        return None
    return int(nominal) in angka_dalam(teks)


def cek_tanggal(teks: str | None, tanggal_iso) -> bool | None:
    if teks is None or not tanggal_iso:
        return None
    try:
        d = datetime.strptime(tanggal_iso, "%Y-%m-%d")
    except ValueError:
        return None
    t = re.sub(r"\s+", " ", teks.lower())
    mid, men = BULAN_ID[d.month - 1], BULAN_EN[d.month - 1]
    varian = {
        f"{d.day:02d}/{d.month:02d}/{d.year}", f"{d.day}/{d.month}/{d.year}",
        f"{d.day:02d}-{d.month:02d}-{d.year}", f"{d.day:02d}.{d.month:02d}.{d.year}",
        f"{d.year}-{d.month:02d}-{d.day:02d}",
        f"{d.day:02d} {mid} {d.year}", f"{d.day} {mid} {d.year}",
        f"{d.day:02d} {men} {d.year}", f"{d.day} {men} {d.year}",
        f"{d.day:02d} {mid[:3]} {d.year}", f"{d.day:02d} {men[:3]} {d.year}",
        f"{d.day:02d}-{men[:3]}-{d.year}", f"{d.day:02d}-{mid[:3]}-{d.year}",
        f"{d.day:02d}/{d.month:02d}/{d.year % 100:02d}",
    }
    return any(v in t for v in varian)
