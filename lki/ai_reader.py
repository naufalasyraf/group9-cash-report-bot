"""Membaca gambar bukti dengan Gemini. Keluaran berupa JSON berskema tetap.

AI hanya membaca dan mengusulkan kategori. Arah transaksi, validasi, pencocokan,
dan penulisan ke sheet dilakukan oleh kode.
"""
from __future__ import annotations

import json
import re
import time
from datetime import datetime
from typing import Literal, Optional
from io import BytesIO

from pydantic import BaseModel

JENIS = ["bukti_transfer", "struk", "resi", "invoice", "slip_gaji",
         "pesanan_belum_bayar", "lainnya"]


class HasilBaca(BaseModel):
    jenis_dokumen: Literal["bukti_transfer", "struk", "resi", "invoice", "slip_gaji",
                           "pesanan_belum_bayar", "lainnya"]
    kabur: bool
    tanggal: Optional[str] = None
    jam: Optional[str] = None
    nominal: Optional[int] = None
    pengirim_nama: Optional[str] = None
    pengirim_rekening: Optional[str] = None
    penerima_nama: Optional[str] = None
    penerima_rekening: Optional[str] = None
    bank: Optional[str] = None
    catatan: Optional[str] = None
    kategori_usulan: Optional[str] = None
    keterangan_usulan: Optional[str] = None


PROMPT = """Kamu membaca satu gambar bukti transaksi sebuah usaha di Indonesia.
Isi semua field sesuai skema. Aturan:
- jenis_dokumen: bukti_transfer (tangkapan layar atau struk transfer bank/e-wallet/Flip),
  struk (nota atau struk belanja), resi (resi/label pengiriman), invoice (faktur penjualan),
  slip_gaji, pesanan_belum_bayar (pesanan marketplace berstatus belum dibayar), atau lainnya.
- kabur: true bila gambar terlalu buram, gelap, atau terpotong sehingga nominal atau tanggal
  tidak bisa dibaca dengan yakin.
- tanggal: format YYYY-MM-DD, tanggal transaksi atau pembayaran. Abaikan tanggal estimasi tiba
  dan tanggal jatuh tempo. Bila tidak tertulis, isi null. Jangan menebak tahun.
- jam: format HH:MM:SS bila ada, selain itu null.
- nominal: bilangan bulat rupiah tanpa titik atau koma. Untuk bukti transfer pakai jumlah
  yang ditransfer (bukan biaya admin). Untuk struk pakai TOTAL (bukan tunai yang diserahkan
  dan bukan kembalian). Bila tidak terbaca, isi null. Jangan menebak angka.
- pengirim_* dan penerima_*: nama dan nomor rekening persis seperti tertulis (boleh tersamar).
- catatan: berita atau catatan transfer, atau keperluan yang tertulis di dokumen.
- kategori_usulan: pilih SATU dari daftar di bawah, atau null bila ragu.
- keterangan_usulan: satu kalimat pendek gaya pencatatan kas, contoh
  "Pembelian bahan baku tepung dari Toko X". Jangan mengarang hal yang tidak tertulis.
- Jangan menentukan uang masuk atau keluar. Itu dikerjakan program lain.

Keluarkan HANYA satu objek JSON dengan kunci persis: jenis_dokumen, kabur, tanggal, jam,
nominal, pengirim_nama, pengirim_rekening, penerima_nama, penerima_rekening, bank,
catatan, kategori_usulan, keterangan_usulan. Isi null bila tidak ada.


Daftar kategori:
{kategori}

Keterangan dari pengirim (boleh kosong): {caption}
"""


def _klien(api_key: str):
    from google import genai
    from google.genai import types
    return genai.Client(api_key=api_key,
                        http_options=types.HttpOptions(timeout=60_000))  # milidetik


def _bersihkan(d: dict, kategori: list) -> dict:
    if d.get("tanggal"):
        try:
            datetime.strptime(d["tanggal"], "%Y-%m-%d")
        except ValueError:
            d["tanggal"] = None
    if d.get("jam") and not re.fullmatch(r"\d{2}:\d{2}(:\d{2})?", d["jam"]):
        d["jam"] = None
    if d.get("jam") and len(d["jam"]) == 5:
        d["jam"] += ":00"
    if d.get("nominal") is not None and d["nominal"] < 0:
        d["nominal"] = None
    if d.get("kategori_usulan") and d["kategori_usulan"] not in kategori:
        d["_kategori_di_luar_daftar"] = d["kategori_usulan"]
        d["kategori_usulan"] = None
    return d


def baca_bukti(settings, gambar: bytes, mime: str, kategori: list, caption: str = "") -> dict:
    from google.genai import types

    klien = _klien(settings.gemini_api_key)
    prompt = PROMPT.format(kategori="\n".join(f"- {k}" for k in kategori),
                           caption=caption or "-")
    gambar = _perkecil(gambar)
    mime = "image/jpeg"
    modelmodel = [m for m in (settings.gemini_model, getattr(settings, "gemini_model_cadangan", "")) if m]
    terakhir = None
    for model in modelmodel:
        for percobaan in range(5):
            try:
                resp = klien.models.generate_content(
                    model=model,
                    contents=[types.Part.from_bytes(data=gambar, mime_type=mime), prompt],
                    config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0),
                )
                if getattr(resp, "parsed", None) is not None:
                    data = resp.parsed.model_dump()
                else:
                    data = HasilBaca(**json.loads(resp.text)).model_dump()
                return _bersihkan(data, kategori)
            except Exception as e:  # noqa: BLE001
                terakhir = e
                pesan = str(e)
                if "429" in pesan and ("PerDay" in pesan or "per day" in pesan):
                    break
                if any(k in pesan for k in ("429", "500", "503", "504",
                                "RESOURCE_EXHAUSTED", "UNAVAILABLE",
                                "DEADLINE_EXCEEDED", "INTERNAL")):
                    time.sleep(3 * (percobaan + 1))
                    continue
                raise
    raise RuntimeError(f"Gemini tidak tersedia (sibuk atau kuota harian habis): {terakhir}")

def _perkecil(data: bytes, maks: int = 2000) -> bytes:
    from PIL import Image, ImageOps
    im = ImageOps.exif_transpose(Image.open(BytesIO(data))).convert("RGB")
    im.thumbnail((maks, maks))
    buf = BytesIO()
    im.save(buf, "JPEG", quality=85)
    return buf.getvalue()