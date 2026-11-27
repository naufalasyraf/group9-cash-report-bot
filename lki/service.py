"""Logika alur: bukti (fase 1), mutasi (fase 2), pencocokan, penerapan.

Dipisah dari Telegram agar bisa dites tanpa bot (lihat cli.py dan tests/).
"""
from __future__ import annotations

import hashlib
import os
from datetime import datetime

from . import ai_reader, arah as modul_arah, matcher, mutasi_bri, mutasi_bni, ocr
from .sheets import angka

EKSTENSI = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
NAMA_JENIS = {"bukti_transfer": "bukti transfer", "struk": "struk", "resi": "resi",
              "invoice": "invoice", "slip_gaji": "slip gaji",
              "pesanan_belum_bayar": "pesanan belum bayar", "lainnya": "tidak dikenali"}


def _rp(n) -> str:
    return "-" if n in (None, "") else f"Rp{int(n):,}".replace(",", ".")


def _simpan(settings, nama: str, data: bytes) -> str:
    folder = os.path.join(settings.data_dir, "bukti")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, nama)
    with open(path, "wb") as f:
        f.write(data)
    return path


# ---------------------------------------------------------------- fase 1: bukti
def proses_bukti(s, store, gambar: bytes, mime: str, pengunggah: str,
                 file_id: str = "", caption: str = "") -> str:
    h = hashlib.sha256(gambar).hexdigest()
    if store.hash_ada(h):
        return "Berkas ini sudah pernah diunggah (duplikat), tidak dicatat lagi."

    kategori = store.kategori()
    d = ai_reader.baca_bukti(s, gambar, mime, kategori, caption)
    teks_ocr = ocr.baca_teks(gambar, s)
    ok_nominal = ocr.cek_nominal(teks_ocr, d.get("nominal"))
    ok_tanggal = ocr.cek_tanggal(teks_ocr, d.get("tanggal"))

    jenis = d["jenis_dokumen"]
    catatan = []
    arah = ""
    if jenis == "bukti_transfer":
        arah = modul_arah.tentukan_arah(
            d.get("pengirim_rekening") or "", d.get("pengirim_nama") or "",
            d.get("penerima_rekening") or "", d.get("penerima_nama") or "",
            store.rekening())
        if arah == "tidak diketahui":
            catatan.append("arah tidak diketahui; isi rekening perusahaan di sheet Referensi atau isi kolom Arah")

    if d.get("kabur") or jenis == "lainnya":
        status = "perlu diperiksa"
    elif jenis == "bukti_transfer":
        status = "menunggu mutasi" if d.get("nominal") else "perlu diperiksa"
    elif jenis in ("struk", "resi"):
        status = "review kas"
    elif jenis in ("invoice", "slip_gaji"):
        status = "pendukung"
    else:
        status = "bukan transaksi"

    if ok_nominal is False:
        catatan.append("OCR tidak menemukan nominal yang dibaca AI")
    if ok_tanggal is False:
        catatan.append("OCR tidak menemukan tanggal yang dibaca AI")
    if d.get("_kategori_di_luar_daftar"):
        catatan.append(f"kategori AI di luar daftar: {d['_kategori_di_luar_daftar']}")
    if not d.get("tanggal") and jenis != "pesanan_belum_bayar":
        catatan.append("tanggal tidak terbaca; isi di sheet Bukti")

    sekarang = datetime.now()
    id_bukti = f"BKT-{sekarang:%Y%m%d-%H%M%S}-{h[:4].upper()}"
    path = _simpan(s, id_bukti + EKSTENSI.get(mime, ".bin"), gambar)

    if ok_nominal is None and ok_tanggal is None:
        selisih = "OCR nonaktif"
    else:
        selisih = "ya" if (ok_nominal is False or ok_tanggal is False) else "tidak"

    store.tambah_bukti({
        "ID Bukti": id_bukti, "Waktu Unggah": f"{sekarang:%Y-%m-%d %H:%M:%S}",
        "Pengunggah": pengunggah, "Jenis Dokumen": jenis,
        "Tanggal Dokumen": d.get("tanggal") or "", "Jam": d.get("jam") or "",
        "Arah": arah, "Nominal AI": d.get("nominal") or "", "Nilai Akhir Nominal": "",
        "OCR Nominal": {True: "ditemukan", False: "tidak ditemukan", None: "-"}[ok_nominal],
        "OCR Tanggal": {True: "ditemukan", False: "tidak ditemukan", None: "-"}[ok_tanggal],
        "Pengirim": " ".join(x for x in (d.get("pengirim_nama"), d.get("pengirim_rekening")) if x),
        "Penerima": " ".join(x for x in (d.get("penerima_nama"), d.get("penerima_rekening")) if x),
        "Bank": d.get("bank") or "", "Catatan": d.get("catatan") or "",
        "Kategori Usulan": d.get("kategori_usulan") or "",
        "Keterangan Usulan": d.get("keterangan_usulan") or "",
        "Status": status, "File": path, "Telegram File ID": file_id, "Hash": h,
        "Catatan Sistem": "; ".join(catatan) + (f" | selisih AI vs OCR: {selisih}" if selisih == "ya" else ""),
    })

    if status == "perlu diperiksa" and d.get("kabur"):
        return f"Foto kurang jelas ({id_bukti}). Mohon kirim ulang dengan foto lebih terang dan lurus."
    teks = [f"Diterima {id_bukti}.",
            f"Jenis: {NAMA_JENIS[jenis]}. Tanggal: {d.get('tanggal') or '-'}. Nominal: {_rp(d.get('nominal'))}.",
            f"Status: {status}."]
    if arah:
        teks.insert(2, f"Arah: {arah}.")
    if catatan:
        teks.append("Perhatian: " + "; ".join(catatan) + ".")
    return " ".join(teks)


# ---------------------------------------------------------------- fase 2: mutasi
def proses_mutasi(s, store, pdf_bytes: bytes, nama_file: str, pengunggah: str) -> str:
    teks = mutasi_bri.ekstrak_teks(pdf_bytes)
    if len(teks.strip()) < 50:
        hasil, bank = mutasi_bni.parse_pdf(pdf_bytes), "BNI"
    else:
        hasil, bank = mutasi_bri.parse(teks), "BRI"
    return proses_mutasi_hasil(s, store, hasil, nama_file, pengunggah, bank)


def proses_mutasi_teks(s, store, teks: str, nama_file: str, pengunggah: str) -> str:
    return proses_mutasi_hasil(s, store, mutasi_bri.parse(teks), nama_file, pengunggah, "BRI")


def proses_mutasi_hasil(s, store, hasil, nama_file: str, pengunggah: str, bank: str = "BRI") -> str:
    if not hasil.baris:
        return ("Tidak ada transaksi yang terbaca. Format PDF mungkin berbeda dari dugaan parser; "
                "lihat README bagian 'Menyesuaikan parser BRI'.")
    valid = sum(1 for b in hasil.baris if b.valid)
    ringkas = store.tambah_mutasi(hasil.baris, pengunggah, bank, hasil.saldo_awal)
    store.rekon_tambah({
        "Waktu": f"{datetime.now():%Y-%m-%d %H:%M:%S}", "File": nama_file,
        "Baris Terbaca": len(hasil.baris), "Baris Valid": valid,
        "Baris Perlu Diperiksa": len(hasil.baris) - valid,
        "Saldo Awal": hasil.saldo_awal if hasil.saldo_awal is not None else "",
        "Saldo Akhir": hasil.saldo_akhir if hasil.saldo_akhir is not None else "",
        "Peringatan": "; ".join(hasil.peringatan)})
    baris = [f"Mutasi {nama_file}: {len(hasil.baris)} baris terbaca, {valid} lolos validasi saldo."]
    for judul, (baru, dobel) in ringkas.items():
        baris.append(f"{judul}: {baru} baris baru, {dobel} duplikat dilewati.")
    if valid < len(hasil.baris):
        baris.append(f"{len(hasil.baris) - valid} baris ditandai [PERIKSA] di sheet.")
    baris.extend(hasil.peringatan)
    baris.append(jalankan_pencocokan(s, store))
    return "\n".join(baris)


# ---------------------------------------------------------------- pencocokan
def _nominal_bukti(b: dict):
    return angka(b["Nilai Akhir Nominal"]) or angka(b["Nominal AI"])


def jalankan_pencocokan(s, store) -> str:
    semua = store.bukti_semua()
    menunggu = [b for b in semua if b["Status"] == "menunggu mutasi"]
    kas = [b for b in semua if b["Status"] == "review kas"]
    periksa = [b for b in semua if b["Status"] == "perlu diperiksa"]
    mutasi = store.mutasi_semua()
    penc = {p["ID Bukti"]: p for p in store.penc_semua()}
    dipakai = {p["Mutasi Terpasang"] for p in penc.values() if p["Mutasi Terpasang"]}

    norm = [{"id": b["ID Bukti"], "arah": b["Arah"], "nominal": _nominal_bukti(b),
             "tanggal": b["Tanggal Dokumen"], "jam": b["Jam"]} for b in menunggu]
    hasil = matcher.cari(norm, mutasi, dipakai, s.match_days)
    bukti_per_id = {b["ID Bukti"]: b for b in semua}
    hitung = {}

    def tulis(id_bukti, sistem: dict, baru: dict):
        if id_bukti in penc:
            store.penc_ubah(penc[id_bukti]["_row"], sistem)
        else:
            store.penc_tambah({**sistem, **baru})

    for h in hasil:
        b = bukti_per_id[h["id"]]
        kand = [f"{m['ref']} | {m['dt']:%Y-%m-%d %H:%M:%S} | {m['nominal']:,} | {m['uraian'][:50]}"
                for m in h["kandidat"]]
        kand += [""] * (3 - len(kand))
        sistem = {"ID Bukti": h["id"], "Jenis": b["Jenis Dokumen"], "Tanggal Bukti": b["Tanggal Dokumen"],
                  "Nominal": _nominal_bukti(b) or "", "Arah": b["Arah"],
                  "Selisih AI vs OCR": "ya" if "selisih AI vs OCR: ya" in b["Catatan Sistem"] else "tidak",
                  "Status": h["status"], "Kandidat 1": kand[0], "Kandidat 2": kand[1],
                  "Kandidat 3": kand[2], "Rekomendasi": h["rekomendasi"]}
        baru = {"Kategori Final": b["Kategori Usulan"], "Keterangan Final": b["Keterangan Usulan"]}
        if h["id"] in penc and penc[h["id"]]["Diterapkan"].startswith("ya"):
            continue
        tulis(h["id"], sistem, baru)
        hitung[h["status"]] = hitung.get(h["status"], 0) + 1

    for b in kas:
        sistem = {"ID Bukti": b["ID Bukti"], "Jenis": b["Jenis Dokumen"],
                  "Tanggal Bukti": b["Tanggal Dokumen"], "Nominal": _nominal_bukti(b) or "",
                  "Arah": "keluar", "Selisih AI vs OCR": "", "Status": "kas operasional",
                  "Rekomendasi": "Tanpa mutasi. Setujui bila dibayar tunai dari kas operasional."}
        baru = {"Kategori Final": b["Kategori Usulan"], "Keterangan Final": b["Keterangan Usulan"]}
        if b["ID Bukti"] in penc and penc[b["ID Bukti"]]["Diterapkan"].startswith("ya"):
            continue
        tulis(b["ID Bukti"], sistem, baru)
        hitung["kas operasional"] = hitung.get("kas operasional", 0) + 1

    for b in periksa:
        sistem = {"ID Bukti": b["ID Bukti"], "Jenis": b["Jenis Dokumen"],
                  "Tanggal Bukti": b["Tanggal Dokumen"], "Nominal": _nominal_bukti(b) or "",
                  "Arah": b["Arah"], "Selisih AI vs OCR": "", "Status": "perlu diperiksa",
                  "Rekomendasi": "Lengkapi data di sheet Bukti (atau kirim ulang fotonya), lalu "
                                 "ubah Status menjadi 'menunggu mutasi'. Atau pilih Tolak."}
        if b["ID Bukti"] in penc and penc[b["ID Bukti"]]["Diterapkan"].startswith("ya"):
            continue
        tulis(b["ID Bukti"], sistem, {})
        hitung["perlu diperiksa"] = hitung.get("perlu diperiksa", 0) + 1

    if not hitung:
        return "Pencocokan: tidak ada bukti yang menunggu."
    ringkas = ", ".join(f"{v} {k}" for k, v in hitung.items())
    return f"Pencocokan selesai: {ringkas}. Silakan review di sheet Pencocokan, lalu kirim /terapkan."


# ---------------------------------------------------------------- penerapan
def terapkan(s, store, admin: str) -> str:
    bukti = {b["ID Bukti"]: b for b in store.bukti_semua()}
    sudah, lewati, tolak = 0, [], 0
    dipakai = {p["Mutasi Terpasang"] for p in store.penc_semua() if p["Mutasi Terpasang"]}
    for p in store.penc_semua():
        keputusan = p["Keputusan"].strip()
        if keputusan not in ("Setuju", "Tolak") or p["Diterapkan"].startswith("ya"):
            continue
        b = bukti.get(p["ID Bukti"])
        if b is None:
            lewati.append(f"{p['ID Bukti']}: bukti tidak ditemukan")
            continue
        if keputusan == "Tolak":
            store.ubah_bukti(b["_row"], {"Status": "ditolak"})
            store.penc_ubah(p["_row"], {"Diterapkan": "ya (ditolak)"})
            tolak += 1
            continue

        kategori, ket = p["Kategori Final"], p["Keterangan Final"]
        pihak = b["Penerima"] if (b["Arah"] or p["Arah"]) != "masuk" else b["Pengirim"]
        if p["Status"] == "kas operasional":
            nominal = angka(p["Nominal"])
            if not nominal or not b["Tanggal Dokumen"]:
                lewati.append(f"{p['ID Bukti']}: tanggal atau nominal belum lengkap di sheet Bukti")
                continue
            ref = store.tambah_kas(b["Tanggal Dokumen"], b["Jam"], ket, kategori, pihak,
                                   nominal, b["File"], admin)
            store.ubah_bukti(b["_row"], {"Status": "terpasang (kas)", "Baris Cash Report": ref})
            store.penc_ubah(p["_row"], {"Diterapkan": "ya", "Mutasi Terpasang": ref})
            sudah += 1
            continue

        if p["Status"] == "perlu diperiksa":
            lewati.append(f"{p['ID Bukti']}: lengkapi dulu di sheet Bukti, atau pilih Tolak")
            continue
        pilih = p["Pilihan Kandidat"].strip() or ("1" if p["Status"] == "satu kandidat" else "")
        if pilih not in ("1", "2", "3") or not p[f"Kandidat {pilih}"]:
            lewati.append(f"{p['ID Bukti']}: pilih kandidat di kolom Pilihan Kandidat")
            continue
        ref = p[f"Kandidat {pilih}"].split(" | ")[0].strip()
        if ref in dipakai:
            lewati.append(f"{p['ID Bukti']}: baris mutasi {ref} sudah dipakai bukti lain")
            continue
        arah = p["Arah"] if p["Arah"] in ("masuk", "keluar") else ""
        perubahan = {"KATEGORI": kategori, "LAMPIRAN NOTA": b["File"]}
        if ket:
            perubahan["KETERANGAN"] = ket
        if arah == "masuk":
            perubahan["KETERANGAN UANG MASUK"] = pihak
        elif arah == "keluar":
            perubahan["KETERANGAN UANG KELUAR"] = pihak
        store.ubah_cash(ref, perubahan)
        store.ubah_bukti(b["_row"], {"Status": "terpasang", "Baris Cash Report": ref})
        store.penc_ubah(p["_row"], {"Diterapkan": "ya", "Mutasi Terpasang": ref})
        dipakai.add(ref)
        sudah += 1

    teks = [f"Diterapkan: {sudah} baris. Ditolak: {tolak}."]
    if lewati:
        teks.append("Dilewati:\n- " + "\n- ".join(lewati))
    if sudah == tolak == 0 and not lewati:
        teks = ["Tidak ada baris dengan Keputusan 'Setuju' atau 'Tolak' yang belum diterapkan."]
    return "\n".join(teks)


def status(store) -> str:
    hitung = {}
    for b in store.bukti_semua():
        hitung[b["Status"]] = hitung.get(b["Status"], 0) + 1
    if not hitung:
        return "Belum ada bukti tercatat."
    return "Status bukti: " + ", ".join(f"{k}: {v}" for k, v in sorted(hitung.items()))
