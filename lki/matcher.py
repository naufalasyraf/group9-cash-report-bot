"""Pencocokan bukti dengan baris mutasi: rekening/arah, nominal, dan tanggal-jam.

Nama penerima tidak dipakai karena sering berbeda (mis. PT Fliptech sebagai perantara).
Kode hanya mengusulkan. Keputusan akhir ada di sheet Pencocokan.
"""
from __future__ import annotations

from datetime import datetime


def _int(x):
    try:
        return int(x)
    except (TypeError, ValueError):
        return None


def _dt_bukti(b: dict):
    try:
        jam = b.get("jam") or ""
        if jam:
            if len(jam) == 5:
                jam += ":00"
            return datetime.strptime(f"{b['tanggal']} {jam}", "%Y-%m-%d %H:%M:%S"), True
        return datetime.strptime(f"{b['tanggal']} 12:00:00", "%Y-%m-%d %H:%M:%S"), False
    except (ValueError, KeyError, TypeError):
        return None, False


def _arah_cocok(arah_bukti: str, arah_mutasi: str) -> bool:
    if arah_bukti in ("antar rekening", "tidak diketahui", ""):
        return True
    return arah_bukti == arah_mutasi


def _fmt_selisih(detik: float) -> str:
    detik = int(abs(detik))
    if detik < 120:
        return f"{detik} detik"
    if detik < 7200:
        return f"{detik // 60} menit"
    if detik < 172800:
        return f"{detik // 3600} jam"
    return f"{detik // 86400} hari"


def cari(bukti: list, mutasi: list, dipakai: set, max_hari: int) -> list:
    """bukti: [{id, arah, nominal, tanggal, jam}]
    mutasi: [{ref, arah, nominal, dt, uraian}]
    dipakai: kumpulan ref mutasi yang sudah terpasang.
    Hasil: [{id, status, kandidat(<=3), selisih(list), rekomendasi}]"""
    hasil = []
    for b in bukti:
        dt_b, punya_jam = _dt_bukti(b)
        nb = _int(b.get("nominal"))
        if dt_b is None or nb is None:
            hasil.append({"id": b["id"], "status": "tanpa pasangan", "kandidat": [],
                          "selisih": [], "rekomendasi": "Tanggal atau nominal bukti tidak valid; perbaiki di sheet Bukti."})
            continue
        kand = []
        for m in mutasi:
            nm = _int(m["nominal"])
            if m["ref"] in dipakai or nm is None or nm != nb:
                continue
            if not _arah_cocok(b.get("arah", ""), m["arah"]):
                continue
            detik = abs((m["dt"] - dt_b).total_seconds())
            batas = max_hari * 86400 + (0 if punya_jam else 86400)
            if detik > batas:
                continue
            kand.append((detik, m))
        kand.sort(key=lambda x: x[0])
        hasil.append({"id": b["id"], "kandidat": [m for _, m in kand[:3]],
                      "selisih": [_fmt_selisih(d) for d, _ in kand[:3]],
                      "_semua": len(kand)})

    # satu baris mutasi tidak boleh diklaim sebagai satu-satunya kandidat oleh dua bukti
    klaim = {}
    for h in hasil:
        if "_semua" in h and h["_semua"] == 1:
            klaim.setdefault(h["kandidat"][0]["ref"], []).append(h["id"])

    for h in hasil:
        if "_semua" not in h:
            continue
        n = h.pop("_semua")
        if n == 0:
            h["status"] = "tanpa pasangan"
            h["rekomendasi"] = "Belum ada mutasi yang cocok. Dicoba lagi setiap mutasi baru diunggah."
        elif n == 1 and len(klaim[h["kandidat"][0]["ref"]]) > 1:
            h["status"] = "konflik"
            h["rekomendasi"] = "Kandidat yang sama diklaim bukti lain. Pilih manual."
        elif n == 1:
            h["status"] = "satu kandidat"
            h["rekomendasi"] = f"Kandidat 1 (selisih waktu {h['selisih'][0]})."
        else:
            h["status"] = "banyak kandidat"
            h["rekomendasi"] = "Urutan teratas = selisih waktu terkecil. Belum dipilih, pilih di kolom Pilihan."
    return hasil
