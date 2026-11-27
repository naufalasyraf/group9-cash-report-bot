"""Penentuan arah transaksi (masuk/keluar) oleh kode, bukan AI.

Rekening dan nama pada bukti dibandingkan dengan daftar di sheet Referensi.
"""
from __future__ import annotations

import re


def _digit(s: str) -> str:
    return re.sub(r"\D", "", s or "")


def _rek_cocok(a: str, b: str) -> bool:
    """Cocok bila 4 digit atau lebih sama di bagian akhir (mendukung nomor tersamar)."""
    da, db = _digit(a), _digit(b)
    if len(da) < 4 or len(db) < 4:
        return False
    return da.endswith(db) or db.endswith(da)


def _nama_cocok(nama_perusahaan: str, nama_bukti: str) -> bool:
    p = (nama_perusahaan or "").strip().lower()
    b = (nama_bukti or "").strip().lower()
    if len(p) < 4 or not b:
        return False
    return p in b or b in p


def _milik_perusahaan(rekening: str, nama: str, daftar: list) -> bool:
    for akun in daftar:
        if _rek_cocok(rekening, akun.get("rekening", "")):
            return True
        # nama dipakai bila nomor di bukti tidak cukup (kurang dari 4 digit)
        if len(_digit(rekening)) < 4 and _nama_cocok(akun.get("nama", ""), nama):
            return True
    return False


def tentukan_arah(pengirim_rek: str, pengirim_nama: str,
                  penerima_rek: str, penerima_nama: str, daftar: list) -> str:
    """Kembalikan 'masuk', 'keluar', 'antar rekening', atau 'tidak diketahui'."""
    if not daftar:
        return "tidak diketahui"
    kirim = _milik_perusahaan(pengirim_rek, pengirim_nama, daftar)
    terima = _milik_perusahaan(penerima_rek, penerima_nama, daftar)
    if kirim and terima:
        return "antar rekening"
    if terima:
        return "masuk"
    if kirim:
        return "keluar"
    return "tidak diketahui"
