"""Tes alur penuh tanpa Telegram, Gemini, atau Google Sheets asli.
Jalankan: python tests/test_core.py"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from gspread.utils import a1_to_rowcol

from lki import ai_reader, arah, mutasi_bri, ocr, service
from lki.config import Settings
from lki.sheets import Store


# ---------- Google Sheets palsu (meniru perilaku gspread: nilai kembali sebagai string) ----------
class FakeWS:
    def __init__(self, judul, n):
        self.title, self.id, self.grid = judul, n, []

    def get_all_values(self):
        return [list(r) for r in self.grid]

    def row_values(self, r):
        return list(self.grid[r - 1]) if r - 1 < len(self.grid) else []

    def update(self, range_name, values, value_input_option=None):
        r, c = a1_to_rowcol(range_name.split(":")[0])
        for i, baris in enumerate(values):
            while len(self.grid) < r + i:
                self.grid.append([])
            row = self.grid[r + i - 1]
            while len(row) < c - 1 + len(baris):
                row.append("")
            for j, v in enumerate(baris):
                row[c - 1 + j] = str(v)

    def append_rows(self, rows, value_input_option=None):
        for r in rows:
            self.grid.append([str(v) for v in r])

    def freeze(self, rows=0):
        pass


class FakeSheet:
    def __init__(self):
        self.ws, self.n = [], 0

    def worksheets(self):
        return list(self.ws)

    def add_worksheet(self, title, rows, cols):
        self.n += 1
        w = FakeWS(title, self.n)
        self.ws.append(w)
        return w

    def batch_update(self, body):
        pass


def kol(ws, nama):
    return ws.grid[0].index(nama)


def pengaturan(tmp):
    return Settings("t", frozenset({1}), "k", "m", "sid", "x.json", False, "", 3, tmp)


# ---------- tes modul murni ----------
def tes_ocr():
    assert ocr.angka_dalam("Total Rp 1.500.000,00 admin 2.500") == {1500000, 2500, 0} - {0} | set()
    assert ocr.cek_nominal("Jumlah Rp1.500.000", 1500000) is True
    assert ocr.cek_nominal("Jumlah Rp1.600.000", 1500000) is False
    assert ocr.cek_nominal(None, 1500000) is None
    assert ocr.cek_tanggal("Tanggal 05 January 2026 14:03", "2026-01-05") is True
    assert ocr.cek_tanggal("Tgl 06-Jan-2026", "2026-01-05") is False
    assert ocr.cek_tanggal("03/01/2026", "2026-01-03") is True


def tes_arah():
    perusahaan = [{"rekening": "1234", "nama": "PT Lokal Komoditi Indonesia"}]
    assert arah.tentukan_arah("****1234", "", "9876543210", "Budi", perusahaan) == "keluar"
    assert arah.tentukan_arah("5550001111", "Ani", "0000001234", "", perusahaan) == "masuk"
    assert arah.tentukan_arah("", "PT Lokal Komoditi Indonesia", "9876543210", "Budi", perusahaan) == "keluar"
    assert arah.tentukan_arah("5550001111", "Ani", "9876543210", "Budi", perusahaan) == "tidak diketahui"
    assert arah.tentukan_arah("1111", "", "1234", "", []) == "tidak diketahui"


TEKS_MUTASI = """Laporan Mutasi Rekening
Saldo Awal 10,000,000.00
Tanggal Transaksi Uraian Transaksi Teller Debet Kredit Saldo
05/01/26 14:03:00 TRANSFER KE BUDI 0123456 1,500,000.00 0.00 8,500,000.00
NBMB PT FLIPTECH LENTERA IPT
06/01/26 09:10:11 SETORAN QRIS 0099 0.00 2,000,000.00 10,500,000.00
10/01/26 10:00:00 TRANSFER KE SITI 0123456 1,500,000.00 0.00 9,000,000.00
12/01/26 11:00:00 BIAYA SALAH 0123456 100,000.00 0.00 5,000,000.00
Halaman 1 dari 1
Saldo Akhir 5,000,000.00
"""


def tes_parser():
    h = mutasi_bri.parse(TEKS_MUTASI)
    assert len(h.baris) == 4, len(h.baris)
    assert h.saldo_awal == 10_000_000
    b0, b1, b2, b3 = h.baris
    assert (b0.arah, b0.nominal, b0.valid) == ("keluar", 1_500_000, True)
    assert "FLIPTECH" in b0.uraian  # baris lanjutan digabung
    assert (b1.arah, b1.nominal, b1.valid) == ("masuk", 2_000_000, True)
    assert b2.valid and b2.arah == "keluar"
    assert not b3.valid and "saldo berjalan" in b3.catatan  # saldo tidak cocok ditandai
    assert b0.tanggal == "2026-01-05" and b0.jam == "14:03:00"


def tes_matcher():
    from datetime import datetime as D
    from lki import matcher
    mut = [
        {"ref": "S!2", "arah": "keluar", "nominal": 500, "dt": D(2026, 1, 5, 10, 0, 0), "uraian": "a"},
        {"ref": "S!3", "arah": "keluar", "nominal": 500, "dt": D(2026, 1, 6, 10, 0, 0), "uraian": "b"},
        {"ref": "S!4", "arah": "masuk", "nominal": 500, "dt": D(2026, 1, 5, 10, 0, 0), "uraian": "c"},
        {"ref": "S!5", "arah": "keluar", "nominal": 900, "dt": D(2026, 1, 5, 10, 0, 0), "uraian": "d"},
    ]
    b_banyak = {"id": "A", "arah": "keluar", "nominal": 500, "tanggal": "2026-01-05", "jam": "10:00:30"}
    b_satu = {"id": "B", "arah": "keluar", "nominal": 900, "tanggal": "2026-01-05", "jam": ""}
    b_kosong = {"id": "C", "arah": "keluar", "nominal": 123, "tanggal": "2026-01-05", "jam": ""}
    b_bad = {"id": "D", "arah": "keluar", "nominal": 500, "tanggal": "bukan tanggal", "jam": ""}
    h = {x["id"]: x for x in matcher.cari([b_banyak, b_satu, b_kosong, b_bad], mut, set(), 3)}
    assert h["A"]["status"] == "banyak kandidat" and h["A"]["kandidat"][0]["ref"] == "S!2"  # arah masuk dikecualikan
    assert h["B"]["status"] == "satu kandidat" and h["C"]["status"] == "tanpa pasangan"
    assert h["D"]["status"] == "tanpa pasangan"
    # dua bukti hanya punya kandidat yang sama: konflik
    h2 = matcher.cari([b_satu, dict(b_satu, id="B2")], mut, set(), 3)
    assert all(x["status"] == "konflik" for x in h2)
    # baris mutasi yang sudah terpasang tidak dipakai lagi
    h3 = matcher.cari([b_satu], mut, {"S!5"}, 3)
    assert h3[0]["status"] == "tanpa pasangan"


# ---------- tes alur penuh ----------
def tes_alur():
    tmp = tempfile.mkdtemp()
    s = pengaturan(tmp)
    sh = FakeSheet()
    store = Store(sh)
    store.siapkan()
    ref = [w for w in sh.ws if w.title == "Referensi"][0]
    ref.update(range_name="C2", values=[["1234", "PT Lokal Komoditi Indonesia"]])
    assert len(store.kategori()) == 18 and store.rekening()[0]["rekening"] == "1234"

    jawaban = iter([
        {"jenis_dokumen": "bukti_transfer", "kabur": False, "tanggal": "2026-01-05", "jam": "14:02:40",
         "nominal": 1500000, "pengirim_nama": "PT Lokal", "pengirim_rekening": "****1234",
         "penerima_nama": "Budi", "penerima_rekening": "9876543210", "bank": "BRI",
         "catatan": "bayar bahan", "kategori_usulan": "Bahan Baku",
         "keterangan_usulan": "Pembelian bahan baku dari Budi"},
        {"jenis_dokumen": "struk", "kabur": False, "tanggal": "2026-01-07", "jam": None, "nominal": 45000,
         "pengirim_nama": None, "pengirim_rekening": None, "penerima_nama": "Warung Makan",
         "penerima_rekening": None, "bank": None, "catatan": None, "kategori_usulan": "Biaya-Konsumsi",
         "keterangan_usulan": "Makan siang tim"},
        {"jenis_dokumen": "bukti_transfer", "kabur": True, "tanggal": None, "jam": None, "nominal": None,
         "pengirim_nama": None, "pengirim_rekening": None, "penerima_nama": None,
         "penerima_rekening": None, "bank": None, "catatan": None, "kategori_usulan": None,
         "keterangan_usulan": None},
        {"jenis_dokumen": "bukti_transfer", "kabur": False, "tanggal": "2026-01-10", "jam": "09:59:00",
         "nominal": 7777, "pengirim_nama": "PT Lokal", "pengirim_rekening": "****1234",
         "penerima_nama": "Tidak Ada", "penerima_rekening": "1111222233", "bank": "BRI",
         "catatan": "", "kategori_usulan": "Kategori Ngawur", "keterangan_usulan": "x"},
    ])
    ai_reader.baca_bukti = lambda *a, **k: ai_reader._bersihkan(dict(next(jawaban)), store.kategori())

    r1 = service.proses_bukti(s, store, b"foto-1", "image/jpeg", "@tes", "f1")
    assert "menunggu mutasi" in r1 and "Arah: keluar" in r1, r1
    r2 = service.proses_bukti(s, store, b"foto-2", "image/jpeg", "@tes", "f2")
    assert "review kas" in r2, r2
    r3 = service.proses_bukti(s, store, b"foto-3", "image/jpeg", "@tes", "f3")
    assert "kirim ulang" in r3, r3
    r4 = service.proses_bukti(s, store, b"foto-4", "image/jpeg", "@tes", "f4")
    assert "kategori AI di luar daftar" in r4, r4
    assert "duplikat" in service.proses_bukti(s, store, b"foto-1", "image/jpeg", "@tes", "f1")
    assert os.path.exists(os.path.join(tmp, "bukti"))

    # sebelum mutasi ada: pencocokan hanya memuat bukti kas dan yang tanpa pasangan
    pesan = service.jalankan_pencocokan(s, store)
    assert "tanpa pasangan" in pesan, pesan

    # fase 2: mutasi masuk
    pesan = service.proses_mutasi_teks(s, store, TEKS_MUTASI, "mutasi.pdf", "@tes")
    assert "4 baris terbaca, 3 lolos" in pesan and "satu kandidat" in pesan, pesan
    cash = [w for w in sh.ws if w.title == "Cash Report - Januari 2026"][0]
    assert len(cash.grid) == 5
    # DEBET = masuk, KREDIT = keluar (kolom ditukar dibanding mutasi bank)
    assert cash.grid[1][kol(cash, "KREDIT")] == "1500000" and cash.grid[1][kol(cash, "DEBET")] == ""
    assert cash.grid[2][kol(cash, "DEBET")] == "2000000"
    assert cash.grid[4][kol(cash, "KETERANGAN")].startswith("[PERIKSA")
    # mutasi yang sama diunggah lagi: tidak menggandakan baris
    pesan2 = service.proses_mutasi_teks(s, store, TEKS_MUTASI, "mutasi.pdf", "@tes")
    assert "0 baris baru, 4 duplikat" in pesan2 and len(cash.grid) == 5, pesan2

    penc = [w for w in sh.ws if w.title == "Pencocokan"][0]
    kp = {n: i for i, n in enumerate(penc.grid[0])}
    barisp = {r[0][:12]: r for r in penc.grid[1:]}
    assert len(penc.grid) == 5, len(penc.grid)  # 4 bukti + judul
    transfer = [r for r in penc.grid[1:] if r[kp["Jenis"]] == "bukti_transfer" and r[kp["Nominal"]] == "1500000"][0]
    # baris 10 Jan (1,5 jt juga) berjarak 5 hari, di luar toleransi 3 hari, jadi hanya satu kandidat
    assert transfer[kp["Status"]] == "satu kandidat", transfer[kp["Status"]]
    assert transfer[kp["Kandidat 1"]].split(" | ")[1].startswith("2026-01-05")
    # belum ada keputusan: terapkan tidak melakukan apa pun
    assert "Tidak ada baris" in service.terapkan(s, store, "@admin")

    # review manusia: setuju kandidat 1 + struk kas + tolak yang kabur/ngawur
    rid = penc.grid.index(transfer) + 1
    store.penc_ubah(rid, {"Keputusan": "Setuju", "Pilihan Kandidat": "1"})
    struk = [r for r in penc.grid[1:] if r[kp["Status"]] == "kas operasional"][0]
    store.penc_ubah(penc.grid.index(struk) + 1, {"Keputusan": "Setuju"})
    ngawur = [r for r in penc.grid[1:] if r[kp["Nominal"]] == "7777"][0]
    store.penc_ubah(penc.grid.index(ngawur) + 1, {"Keputusan": "Tolak"})
    hasil = service.terapkan(s, store, "@admin")
    assert "Diterapkan: 2 baris. Ditolak: 1" in hasil, hasil
    k = {n: i for i, n in enumerate(cash.grid[0])}
    assert cash.grid[1][k["KATEGORI"]] == "Bahan Baku"
    assert cash.grid[1][k["KETERANGAN"]] == "Pembelian bahan baku dari Budi"
    assert cash.grid[1][k["KETERANGAN UANG KELUAR"]].startswith("Budi")
    assert cash.grid[1][k["LAMPIRAN NOTA"]].endswith(".jpg")
    kas = [w for w in sh.ws if w.title == "Kas Operasional - Januari 2026"][0]
    assert kas.grid[1][k["KREDIT"]] == "45000" and kas.grid[1][k["SALDO"]] == "-45000"
    # menerapkan dua kali tidak menggandakan
    assert "Tidak ada baris" in service.terapkan(s, store, "@admin")
    stat = service.status(store)
    assert "terpasang: 1" in stat and "terpasang (kas): 1" in stat and "ditolak: 1" in stat, stat

    # pencocokan ulang tidak memakai baris mutasi yang sudah terpasang dan tidak menimpa keputusan
    service.jalankan_pencocokan(s, store)
    assert len(penc.grid) == 5


if __name__ == "__main__":
    for nama, fn in list(globals().items()):
        if nama.startswith("tes_"):
            fn()
            print("lolos:", nama)
    print("Semua tes lolos.")
