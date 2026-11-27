"""Uji tanpa Telegram, langsung dari terminal (tetap memakai Gemini dan Google Sheets asli).

Contoh:
  python -m lki.cli siapkan
  python -m lki.cli bukti contoh_bukti.jpg
  python -m lki.cli mutasi mutasi_bri.pdf
  python -m lki.cli cocokkan
  python -m lki.cli terapkan
  python -m lki.cli status
  python -m lki.cli teks-mutasi mutasi_bri.pdf     (cetak teks PDF untuk menyesuaikan parser)
"""
from __future__ import annotations

import argparse
import mimetypes
import os

from . import mutasi_bri, service
from .config import load_settings
from .sheets import Store


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("perintah", choices=["siapkan", "bukti", "mutasi", "cocokkan", "terapkan",
                                          "status", "teks-mutasi"])
    ap.add_argument("berkas", nargs="?")
    ap.add_argument("--caption", default="")
    a = ap.parse_args()

    if a.perintah == "teks-mutasi":
        with open(a.berkas, "rb") as f:
            teks = mutasi_bri.ekstrak_teks(f.read())
        print(teks)
        return

    s = load_settings()
    store = Store.dari_settings(s)
    store.siapkan()
    if a.perintah == "siapkan":
        print("Sheet siap: Bukti, Pencocokan, Rekon, Referensi.")
    elif a.perintah == "bukti":
        mime = mimetypes.guess_type(a.berkas)[0] or "image/jpeg"
        with open(a.berkas, "rb") as f:
            print(service.proses_bukti(s, store, f.read(), mime, "cli", "", a.caption))
    elif a.perintah == "mutasi":
        with open(a.berkas, "rb") as f:
            print(service.proses_mutasi(s, store, f.read(), os.path.basename(a.berkas), "cli"))
    elif a.perintah == "cocokkan":
        print(service.jalankan_pencocokan(s, store))
    elif a.perintah == "terapkan":
        print(service.terapkan(s, store, "cli"))
    elif a.perintah == "status":
        print(service.status(store))


if __name__ == "__main__":
    main()
