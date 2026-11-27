"""Akses Google Sheets lewat gspread (service account).

Sheet yang dibuat otomatis: Bukti, Pencocokan, Rekon, Referensi, serta
'Cash Report <Bank> - <Bulan> <Tahun>' (satu sheet per bank, dengan judul dan
tanda tangan) dan 'Kas Operasional - <Bulan> <Tahun>' bila diperlukan.
Jangan mengubah urutan atau nama kolom pada baris judul tabel.
"""
from __future__ import annotations

import os
import re
from collections import defaultdict
from datetime import datetime

from dotenv import load_dotenv

load_dotenv()

BULAN = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli",
         "Agustus", "September", "Oktober", "November", "Desember"]

KATEGORI_DEFAULT = [
    "Bahan Baku", "Biaya-Gaji Karyawan", "Biaya-Konsumsi",
    "Biaya-Perlengkapan Kantor dan Administrasi", "Biaya-Transportasi", "Biaya-Ongkir",
    "Biaya-Perbaikan Bangunan", "Biaya-Operasional", "Biaya-Pembelian Aset", "Biaya-Sosial",
    "Saldo Awal", "Transfer Antar Bank",
    "Pendapatan Usaha (Penjualan Produk)", "Pendapatan Usaha (Penjualan Lainnya)",
    "Pendapatan Usaha (Workshop)",
    "Biaya-Pajak", "Biaya-Bunga Bank", "Biaya-Administrasi Flip dan Bank",
]

S_BUKTI, S_PENC, S_REKON, S_REF = "Bukti", "Pencocokan", "Rekon", "Referensi"
PREFIX_CASH, PREFIX_KAS = "Cash Report - ", "Kas Operasional - "
POLA_CASH = re.compile(r"^Cash Report \S+ - ")   # contoh: Cash Report BNI - Januari 2026

H_BUKTI = ["ID Bukti", "Waktu Unggah", "Pengunggah", "Jenis Dokumen", "Tanggal Dokumen", "Jam",
           "Arah", "Nominal AI", "Nilai Akhir Nominal", "OCR Nominal", "OCR Tanggal",
           "Pengirim", "Penerima", "Bank", "Catatan", "Kategori Usulan", "Keterangan Usulan",
           "Status", "Baris Cash Report", "File", "Telegram File ID", "Hash", "Catatan Sistem"]
H_CASH = ["TANGGAL INPUT DAN NAMA ADMIN", "TANGGAL TRANSAKSI", "KETERANGAN", "KATEGORI",
          "KETERANGAN UANG MASUK", "KETERANGAN UANG KELUAR", "DEBET", "KREDIT", "SALDO",
          "LAMPIRAN NOTA"]
H_PENC = ["ID Bukti", "Jenis", "Tanggal Bukti", "Nominal", "Arah", "Selisih AI vs OCR", "Status",
          "Kandidat 1", "Kandidat 2", "Kandidat 3", "Rekomendasi",
          "Keputusan", "Pilihan Kandidat", "Kategori Final", "Keterangan Final",
          "Diterapkan", "Mutasi Terpasang"]
H_REKON = ["Waktu", "File", "Baris Terbaca", "Baris Valid", "Baris Perlu Diperiksa",
           "Saldo Awal", "Saldo Akhir", "Peringatan"]
H_REF = ["Kategori", "", "Rekening perusahaan (boleh 4 digit terakhir)", "Nama pemilik",
         "Bank atau catatan"]

# Tata letak sheet Cash Report: judul di baris 1-3, baris 4 kosong, header tabel di baris 5.
BARIS_HEADER = 5
LEBAR_CASH = [150, 150, 420, 230, 150, 160, 110, 110, 110, 130]

_HITAM = {"style": "SOLID", "color": {"red": 0, "green": 0, "blue": 0}}
KOTAK = {"top": _HITAM, "bottom": _HITAM, "left": _HITAM, "right": _HITAM}


def nama_cash(tahun: int, bulan: int, bank: str = "BRI") -> str:
    return f"Cash Report {bank} - {BULAN[bulan - 1]} {tahun}"


def nama_kas(tahun: int, bulan: int) -> str:
    return f"{PREFIX_KAS}{BULAN[bulan - 1]} {tahun}"


def angka(s) -> int | None:
    if s is None:
        return None
    t = re.sub(r"[^\d-]", "", str(s))
    if t in ("", "-"):
        return None
    return int(t)


def _env(nama: str, bawaan: str) -> str:
    return os.getenv(nama) or bawaan


def _baris_kosong(isi: dict) -> list:
    r = [""] * len(H_CASH)
    for i, v in isi.items():
        r[i] = v
    return r


def _rng(sid, r0, r1, c0=0, c1=len(H_CASH)):
    return {"sheetId": sid, "startRowIndex": r0, "endRowIndex": r1,
            "startColumnIndex": c0, "endColumnIndex": c1}


def _fmt(rentang, fmt, fields):
    return {"repeatCell": {"range": rentang, "cell": {"userEnteredFormat": fmt}, "fields": fields}}


class Store:
    def __init__(self, spreadsheet):
        self.sh = spreadsheet
        self._cache = {}

    @classmethod
    def dari_settings(cls, s):
        import gspread
        gc = gspread.service_account(filename=s.sa_file)
        return cls(gc.open_by_key(s.spreadsheet_id))

    # ---------- dasar ----------
    def _ws(self, judul: str, header: list):
        if judul in self._cache:
            return self._cache[judul]
        for ws in self.sh.worksheets():
            self._cache[ws.title] = ws
        if judul in self._cache:
            return self._cache[judul]
        ws = self.sh.add_worksheet(title=judul, rows=1000, cols=max(len(header), 10))
        ws.update(range_name="A1", values=[header], value_input_option="RAW")
        try:
            ws.freeze(rows=1)
        except Exception:  # noqa: BLE001
            pass
        self._cache[judul] = ws
        return ws

    def _dict_baris(self, ws, header: list, awal: int = 2) -> list:
        """awal = nomor baris pertama data (2 untuk sheet biasa, 6 untuk Cash Report)."""
        nilai = ws.get_all_values()
        hasil = []
        for i, baris in enumerate(nilai[awal - 1:], start=awal):
            baris = list(baris) + [""] * (len(header) - len(baris))
            if not any(str(c).strip() for c in baris):
                continue
            d = {h: baris[j] for j, h in enumerate(header)}
            d["_row"] = i
            hasil.append(d)
        return hasil

    def _ubah(self, ws, header: list, row: int, perubahan: dict, mentah: bool = False):
        kw = {"value_render_option": "UNFORMATTED_VALUE"} if mentah else {}
        baris = list(ws.row_values(row, **kw))
        baris += [""] * (len(header) - len(baris))
        for k, v in perubahan.items():
            baris[header.index(k)] = "" if v is None else v
        ws.update(range_name=f"A{row}", values=[baris[:len(header)]], value_input_option="RAW")

    def _dropdown(self, ws, kolom0: int, nilai=None, rentang: str | None = None):
        if rentang:
            kondisi = {"type": "ONE_OF_RANGE", "values": [{"userEnteredValue": rentang}]}
        else:
            kondisi = {"type": "ONE_OF_LIST", "values": [{"userEnteredValue": str(v)} for v in nilai]}
        req = {"setDataValidation": {
            "range": {"sheetId": ws.id, "startRowIndex": 1, "endRowIndex": 2000,
                      "startColumnIndex": kolom0, "endColumnIndex": kolom0 + 1},
            "rule": {"condition": kondisi, "showCustomUi": True, "strict": False}}}
        try:
            self.sh.batch_update({"requests": [req]})
        except Exception:  # noqa: BLE001
            pass

    # ---------- persiapan ----------
    def siapkan(self):
        self._ws(S_BUKTI, H_BUKTI)
        penc = self._ws(S_PENC, H_PENC)
        self._ws(S_REKON, H_REKON)
        ref = self._ws(S_REF, H_REF)
        if len(ref.get_all_values()) <= 1:
            ref.update(range_name="A2", values=[[k] for k in KATEGORI_DEFAULT],
                       value_input_option="RAW")
        self._dropdown(penc, H_PENC.index("Keputusan"), ["Setuju", "Tolak"])
        self._dropdown(penc, H_PENC.index("Pilihan Kandidat"), ["1", "2", "3"])
        self._dropdown(penc, H_PENC.index("Kategori Final"), rentang="=Referensi!$A$2:$A$100")

    def kategori(self) -> list:
        ws = self._ws(S_REF, H_REF)
        nilai = ws.get_all_values()
        k = [r[0].strip() for r in nilai[1:] if r and r[0].strip()]
        return k or list(KATEGORI_DEFAULT)

    def rekening(self) -> list:
        ws = self._ws(S_REF, H_REF)
        hasil = []
        for r in ws.get_all_values()[1:]:
            r = list(r) + [""] * 5
            if r[2].strip() or r[3].strip():
                hasil.append({"rekening": r[2].strip(), "nama": r[3].strip()})
        return hasil

    # ---------- Bukti ----------
    def bukti_semua(self) -> list:
        return self._dict_baris(self._ws(S_BUKTI, H_BUKTI), H_BUKTI)

    def hash_ada(self, h: str) -> bool:
        return any(b["Hash"] == h for b in self.bukti_semua())

    def tambah_bukti(self, d: dict):
        ws = self._ws(S_BUKTI, H_BUKTI)
        ws.append_rows([[d.get(h, "") if d.get(h) is not None else "" for h in H_BUKTI]],
                       value_input_option="RAW")

    def ubah_bukti(self, row: int, perubahan: dict):
        self._ubah(self._ws(S_BUKTI, H_BUKTI), H_BUKTI, row, perubahan)

    # ---------- Cash Report (per bank) ----------
    def judul_cash(self) -> list:
        for ws in self.sh.worksheets():
            self._cache[ws.title] = ws
        return [t for t in self._cache if POLA_CASH.match(t)]

    def _ws_cash(self, judul: str, bank: str, tahun: int, bulan: int):
        """Ambil sheet Cash Report; kalau belum ada, buat lengkap dengan judul dan header."""
        if judul in self._cache:
            return self._cache[judul]
        for ws in self.sh.worksheets():
            self._cache[ws.title] = ws
        if judul in self._cache:
            return self._cache[judul]

        ws = self.sh.add_worksheet(title=judul, rows=1000, cols=len(H_CASH))
        ws.update(range_name="A1", values=[
            [_env("NAMA_PERUSAHAAN", "PT Saya Sendiri")],
            [f"Cash Report {bank}"],
            [f"Periode {BULAN[bulan - 1]} {tahun}"],
            [],
            H_CASH,
        ], value_input_option="RAW")

        sid = ws.id
        req = [{"mergeCells": {"range": _rng(sid, r, r + 1), "mergeType": "MERGE_ALL"}}
               for r in (0, 1, 2)]
        req += [
            _fmt(_rng(sid, 0, 3),
                 {"horizontalAlignment": "CENTER", "textFormat": {"bold": True, "fontSize": 12}},
                 "userEnteredFormat(horizontalAlignment,textFormat)"),
            _fmt(_rng(sid, BARIS_HEADER - 1, BARIS_HEADER),
                 {"textFormat": {"bold": True},
                  "backgroundColor": {"red": 0.9, "green": 0.9, "blue": 0.9},
                  "horizontalAlignment": "CENTER", "verticalAlignment": "MIDDLE",
                  "wrapStrategy": "WRAP", "borders": KOTAK},
                 "userEnteredFormat(textFormat,backgroundColor,horizontalAlignment,"
                 "verticalAlignment,wrapStrategy,borders)"),
            {"updateSheetProperties": {
                "properties": {"sheetId": sid, "gridProperties": {"frozenRowCount": BARIS_HEADER}},
                "fields": "gridProperties.frozenRowCount"}},
        ]
        for i, w in enumerate(LEBAR_CASH):
            req.append({"updateDimensionProperties": {
                "range": {"sheetId": sid, "dimension": "COLUMNS",
                          "startIndex": i, "endIndex": i + 1},
                "properties": {"pixelSize": w}, "fields": "pixelSize"}})
        self.sh.batch_update({"requests": req})
        self._cache[judul] = ws
        return ws

    def _tulis_cash(self, ws, n_ada: int, tulis: list):
        """Tulis baris baru tepat di bawah data lama, lalu pasang ulang total dan tanda tangan."""
        pertama = BARIS_HEADER + 1
        awal = pertama + n_ada                 # baris pertama data baru
        akhir = awal + len(tulis) - 1          # baris data terakhir
        sub = akhir + 2
        sisa, grand = sub + 1, sub + 2
        label = grand + 3
        nama = label + 4
        butuh = nama + 3
        if butuh > ws.row_count:
            ws.add_rows(butuh - ws.row_count)
        admin = _env("NAMA_ADMIN", "Budi Gunawan")
        direktur = _env("NAMA_DIREKTUR", "Nama Direktur")

        # hapus total dan tanda tangan lama (ada di bawah data lama), lalu tulis ulang
        ws.batch_clear([f"A{awal}:J{ws.row_count}"])
        ws.update(range_name=f"A{awal}", values=tulis, value_input_option="RAW")
        ws.update(range_name=f"A{sub}", values=[
            _baris_kosong({1: "SUB TOTAL",
                           6: f"=SUM(G{pertama}:G{akhir})", 7: f"=SUM(H{pertama}:H{akhir})"}),
            _baris_kosong({1: "SISA SALDO", 7: f"=G{sub}-H{sub}"}),
            _baris_kosong({1: "GRAND TOTAL", 6: f"=G{sub}", 7: f"=H{sub}+H{sisa}"}),
        ], value_input_option="USER_ENTERED")
        ws.update(range_name=f"A{label}",
                  values=[_baris_kosong({1: "Disetujui Oleh,", 7: "Disusun Oleh,"})],
                  value_input_option="RAW")
        ws.update(range_name=f"A{nama}",
                  values=[_baris_kosong({1: f"({direktur})", 7: f"({admin})"})],
                  value_input_option="RAW")

        sid = ws.id
        rupiah = {"numberFormat": {"type": "NUMBER", "pattern": '"Rp" #,##0'}}
        tebal = {"textFormat": {"bold": True}}
        req = [
            # bersihkan format lama di wilayah ini (bekas total dan tanda tangan)
            {"repeatCell": {"range": _rng(sid, awal - 1, ws.row_count), "cell": {},
                            "fields": "userEnteredFormat"}},
            _fmt(_rng(sid, awal - 1, akhir), {"borders": KOTAK, "verticalAlignment": "MIDDLE"},
                 "userEnteredFormat(borders,verticalAlignment)"),
            _fmt(_rng(sid, awal - 1, akhir, 1, 2), {"horizontalAlignment": "CENTER"},
                 "userEnteredFormat.horizontalAlignment"),
            _fmt(_rng(sid, awal - 1, akhir, 6, 9), rupiah, "userEnteredFormat.numberFormat"),
            _fmt(_rng(sid, sub - 1, grand), {"borders": KOTAK}, "userEnteredFormat.borders"),
            _fmt(_rng(sid, sub - 1, grand, 1, 8), tebal, "userEnteredFormat.textFormat"),
            _fmt(_rng(sid, sub - 1, grand, 6, 8), rupiah, "userEnteredFormat.numberFormat"),
            _fmt(_rng(sid, label - 1, label, 1, 8), tebal, "userEnteredFormat.textFormat"),
            _fmt(_rng(sid, nama - 1, nama, 1, 8), tebal, "userEnteredFormat.textFormat"),
        ]
        self.sh.batch_update({"requests": req})

    def tambah_mutasi(self, baris: list, pengunggah: str, bank: str = "BRI",
                      saldo_awal=None) -> dict:
        """baris: objek mutasi dengan field tanggal, jam, uraian, arah, nominal, saldo, valid,
        catatan. Kembalikan {judul: (baru, duplikat)}."""
        per_bulan = defaultdict(list)
        for b in baris:
            per_bulan[(int(b.tanggal[:4]), int(b.tanggal[5:7]))].append(b)
        saldo_mulai = int(saldo_awal) if saldo_awal is not None else None
        ringkas = {}
        for (th, bl), daftar in sorted(per_bulan.items()):
            judul = nama_cash(th, bl, bank)
            ws = self._ws_cash(judul, bank, th, bl)

            # baca data yang sudah ada (berhenti di baris kosong pertama = awal total)
            ada, n_ada = set(), 0
            for r in ws.get_all_values()[BARIS_HEADER:]:
                r = list(r) + [""] * (len(H_CASH) - len(r))
                if not r[1].strip():
                    break
                n_ada += 1
                ada.add((r[1], angka(r[6]) or 0, angka(r[7]) or 0, angka(r[8])))

            baru, dobel, tulis = 0, 0, []
            for b in daftar:
                waktu = f"{b.tanggal} {b.jam}"
                debet = b.nominal if b.arah == "masuk" else ""
                kredit = b.nominal if b.arah == "keluar" else ""
                kunci = (waktu, debet or 0, kredit or 0, b.saldo)
                if kunci in ada:
                    dobel += 1
                    continue
                ada.add(kunci)
                ket = ("[PERIKSA: " + b.catatan + "] " if not b.valid else "") + b.uraian
                tulis.append(["", waktu, ket, "", "", "", debet, kredit,
                              b.saldo if b.saldo is not None else "", ""])
                baru += 1

            if tulis and n_ada == 0:
                # sheet baru: baris Saldo Awal, tanggal hari ini, dan nama admin di kolom A
                if saldo_mulai is not None:
                    tulis.insert(0, ["", f"{th}-{bl:02d}-01 00:00:00", "Saldo Awal", "Saldo Awal",
                                     "", "", saldo_mulai, "", saldo_mulai, ""])
                n = datetime.now()
                tulis[0][0] = f"{n.day} {BULAN[n.month - 1]} {n.year}"
                if len(tulis) > 1:
                    tulis[1][0] = _env("NAMA_ADMIN", "Budi Gunawan")
            if tulis:
                self._tulis_cash(ws, n_ada, tulis)
            ringkas[judul] = (baru, dobel)
            saldo_mulai = daftar[-1].saldo   # saldo awal untuk bulan berikutnya (kalau ada)
        return ringkas

    def mutasi_semua(self) -> list:
        hasil = []
        for judul in self.judul_cash():
            ws = self._ws(judul, H_CASH)
            for r in self._dict_baris(ws, H_CASH, BARIS_HEADER + 1):
                if r["KATEGORI"].strip() == "Saldo Awal":
                    continue
                try:
                    dt = datetime.strptime(r["TANGGAL TRANSAKSI"], "%Y-%m-%d %H:%M:%S")
                except ValueError:
                    continue   # baris total, tanda tangan, dan sejenisnya
                debet, kredit = angka(r["DEBET"]), angka(r["KREDIT"])
                if debet:
                    arah, nominal = "masuk", debet
                elif kredit:
                    arah, nominal = "keluar", kredit
                else:
                    continue
                hasil.append({"ref": f"{judul}!{r['_row']}", "arah": arah, "nominal": nominal,
                              "dt": dt, "uraian": r["KETERANGAN"], "lampiran": r["LAMPIRAN NOTA"]})
        return hasil

    def ubah_cash(self, ref: str, perubahan: dict):
        judul, row = ref.rsplit("!", 1)
        self._ubah(self._ws(judul, H_CASH), H_CASH, int(row), perubahan, mentah=True)

    # ---------- Kas Operasional ----------
    def tambah_kas(self, tanggal: str, jam: str, keterangan: str, kategori: str,
                   tujuan: str, nominal: int, lampiran: str, admin: str) -> str:
        th, bl = int(tanggal[:4]), int(tanggal[5:7])
        judul = nama_kas(th, bl)
        ws = self._ws(judul, H_CASH)
        rows = self._dict_baris(ws, H_CASH)
        saldo_lama = angka(rows[-1]["SALDO"]) if rows else 0
        saldo = (saldo_lama or 0) - nominal
        ws.append_rows([[f"{datetime.now():%Y-%m-%d} {admin}", f"{tanggal} {jam or '00:00:00'}",
                         keterangan, kategori, "", tujuan, "", nominal, saldo, lampiran]],
                       value_input_option="RAW")
        return f"{judul}!{len(rows) + 2}"

    # ---------- Pencocokan ----------
    def penc_semua(self) -> list:
        return self._dict_baris(self._ws(S_PENC, H_PENC), H_PENC)

    def penc_tambah(self, d: dict):
        ws = self._ws(S_PENC, H_PENC)
        ws.append_rows([[d.get(h, "") for h in H_PENC]], value_input_option="RAW")

    def penc_ubah(self, row: int, perubahan: dict):
        self._ubah(self._ws(S_PENC, H_PENC), H_PENC, row, perubahan)

    # ---------- Rekon ----------
    def rekon_tambah(self, d: dict):
        ws = self._ws(S_REKON, H_REKON)
        ws.append_rows([[d.get(h, "") for h in H_REKON]], value_input_option="RAW")