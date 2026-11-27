"""Parser mutasi BRI berlapis teks (PDF yang teksnya bisa diseleksi).

Strategi: arah dan nominal ditentukan dari perubahan saldo berjalan, lalu dicocokkan
dengan kolom debet/kredit bila tersedia. Baris yang tidak lolos ditandai valid=False.
Format PDF BRI yang sebenarnya belum diuji pada versi ini. Bila hasilnya salah,
sesuaikan REGEX_TANGGAL dan REGEX_NOMINAL di bawah.

Catatan arah: di mutasi bank, debet = uang keluar dan kredit = uang masuk.
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from datetime import datetime

REGEX_TANGGAL = re.compile(r"(\d{2})[/-](\d{2})[/-](\d{2,4})\s+(\d{2}:\d{2}:\d{2})")
REGEX_NOMINAL = re.compile(r"\d{1,3}(?:,\d{3})*\.\d{2}")
KATA_ABAIKAN = ("halaman", "page ", "tanggal transaksi", "uraian transaksi",
                "saldo awal", "saldo akhir", "total", "teller", "periode")


@dataclass
class Baris:
    tanggal: str          # YYYY-MM-DD
    jam: str              # HH:MM:SS
    uraian: str
    arah: str             # masuk atau keluar
    nominal: int
    saldo: int
    valid: bool = True
    catatan: str = ""


@dataclass
class Hasil:
    baris: list = field(default_factory=list)
    saldo_awal: int | None = None
    saldo_akhir: int | None = None
    peringatan: list = field(default_factory=list)


def ekstrak_teks(pdf_bytes: bytes) -> str:
    import pdfplumber
    bagian = []
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        for hal in pdf.pages:
            bagian.append(hal.extract_text() or "")
    return "\n".join(bagian)


def _rupiah(tok: str) -> int:
    return int(tok.replace(",", "").split(".")[0])


def _tanggal(m: re.Match) -> tuple:
    d, bln, th, jam = m.group(1), m.group(2), m.group(3), m.group(4)
    th = int(th)
    if th < 100:
        th += 2000
    return f"{th:04d}-{int(bln):02d}-{int(d):02d}", jam


def parse(teks: str) -> Hasil:
    hasil = Hasil()
    ring = None  # [saldo awal, total debet, total kredit, saldo akhir] dari ringkasan PDF

    m_ring = re.search(r"saldo\s+awal\s+total\s+transaksi", teks, re.I)
    if m_ring:
        ekor = teks[m_ring.start():]
        teks = teks[:m_ring.start()]  # buang ringkasan, terbilang, cap cetak, header hal. berikutnya
        angka_ring = REGEX_NOMINAL.findall(ekor)
        if len(angka_ring) >= 4:
            ring = [_rupiah(a) for a in angka_ring[:4]]
            hasil.saldo_awal = ring[0]
    if ring is None:
        hasil.peringatan.append("Ringkasan saldo (awal, total debet/kredit, akhir) tidak terbaca di PDF.")

    mentah = []  # [tanggal, jam, uraian, [angka...]]
    for baris in teks.splitlines():
        b = baris.strip()
        if not b:
            continue
        m = REGEX_TANGGAL.match(b)  # transaksi baru hanya bila tanggal ada di awal baris
        if m:
            tgl, jam = _tanggal(m)
            sisa = b[m.end():]
            angka = REGEX_NOMINAL.findall(sisa)
            if angka:
                uraian = sisa[:sisa.find(angka[0])].strip()
            else:
                uraian = sisa.strip()
            mentah.append([tgl, jam, uraian, [_rupiah(a) for a in angka]])
        elif mentah and not any(k in b.lower() for k in KATA_ABAIKAN):
            if REGEX_NOMINAL.search(b) and not mentah[-1][3]:
                mentah[-1][3] = [_rupiah(a) for a in REGEX_NOMINAL.findall(b)]
            else:
                mentah[-1][2] += " " + b

    saldo_prev = hasil.saldo_awal
    for tgl, jam, uraian, angka in mentah:
        catatan = ""
        valid = True
        arah, nominal, saldo = "", 0, 0
        if len(angka) >= 3:
            debet, kredit, saldo = angka[-3], angka[-2], angka[-1]
            if kredit > 0 and debet == 0:
                arah, nominal = "masuk", kredit
            elif debet > 0 and kredit == 0:
                arah, nominal = "keluar", debet
            else:
                valid, catatan = False, "kolom debet/kredit tidak jelas"
        elif len(angka) == 2:
            nominal, saldo = angka
            if saldo_prev is not None:
                if saldo_prev + nominal == saldo:
                    arah = "masuk"
                elif saldo_prev - nominal == saldo:
                    arah = "keluar"
                else:
                    valid, catatan = False, "arah tidak bisa ditentukan dari saldo"
            else:
                valid, catatan = False, "arah tidak pasti (saldo awal tidak terbaca)"
        else:
            valid, catatan = False, "angka nominal/saldo tidak terbaca"

        if valid and saldo_prev is not None:
            harapan = saldo_prev + nominal if arah == "masuk" else saldo_prev - nominal
            if harapan != saldo:
                valid, catatan = False, f"saldo berjalan tidak cocok (harapan {harapan}, tertulis {saldo})"
        hasil.baris.append(Baris(tgl, jam, uraian, arah or "tidak pasti", nominal, saldo, valid, catatan))
        if len(angka) >= 2:
            saldo_prev = saldo

    if ring:
        hasil.saldo_akhir = ring[3]
        valid_ = [x for x in hasil.baris if x.valid]
        keluar = sum(x.nominal for x in valid_ if x.arah == "keluar")
        masuk = sum(x.nominal for x in valid_ if x.arah == "masuk")
        if hasil.baris and hasil.baris[-1].saldo != ring[3]:
            hasil.peringatan.append(
                f"Saldo akhir ringkasan ({ring[3]:,}) berbeda dengan saldo baris terakhir ({hasil.baris[-1].saldo:,}).")
        if keluar != ring[1]:
            hasil.peringatan.append(f"Total debet baris ({keluar:,}) berbeda dengan ringkasan ({ring[1]:,}).")
        if masuk != ring[2]:
            hasil.peringatan.append(f"Total kredit baris ({masuk:,}) berbeda dengan ringkasan ({ring[2]:,}).")
    elif hasil.baris:
        hasil.saldo_akhir = hasil.baris[-1].saldo
    return hasil


def waktu(b: Baris) -> datetime:
    return datetime.strptime(f"{b.tanggal} {b.jam}", "%Y-%m-%d %H:%M:%S")
