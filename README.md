# LKI-01 Bot: pencatatan bukti dan mutasi (versi uji)

Alur dua fase sesuai rancangan revisi 6:

- **Fase 1 (saat transaksi):** kirim foto bukti ke Telegram. AI (Gemini) membaca, Tesseract membaca ulang nominal dan tanggal, kode menentukan arah, hasil masuk sheet **Bukti** dengan status "menunggu mutasi".
- **Fase 2 (bulan berikutnya):** kirim PDF mutasi BRI. Barisnya masuk sheet **Cash Report - <Bulan> <Tahun>**, lalu bukti dicocokkan dan hasilnya masuk sheet **Pencocokan**.
- **Review:** isi kolom Keputusan di sheet Pencocokan (Setuju atau Tolak), lalu kirim `/terapkan` di Telegram. Kategori, keterangan, dan lampiran baru masuk ke Cash Report setelah itu.

PENTING untuk pengujian: pakai spreadsheet kosong yang baru, bukan file Cash Report asli. Pakai bukti yang sudah disamarkan (nama, nomor rekening, nominal). Gemini gratis boleh memakai data yang dikirim untuk memperbaiki produk Google.

## 1. Bot Telegram

1. Buka Telegram, cari **@BotFather**, kirim `/newbot`.
2. Isi nama bot, lalu username yang berakhiran `bot`.
3. BotFather memberi **token** (bentuk `123456:ABC...`). Simpan untuk `TELEGRAM_BOT_TOKEN` di `.env`.
4. Cari ID Telegram Anda: kirim pesan ke **@userinfobot**, atau nanti kirim pesan apa saja ke bot kita (bot yang belum diizinkan membalas dengan ID Anda). Simpan di `TELEGRAM_ALLOWED_IDS`. Beberapa orang dipisah koma.

Bot memakai polling, jadi tidak perlu server atau webhook. Cukup dijalankan di laptop.

## 2. Google Sheets (service account)

1. Buat spreadsheet kosong di Google Sheets (nama bebas, misalnya "LKI uji"). Salin **ID spreadsheet** dari URL: `https://docs.google.com/spreadsheets/d/<ID>/edit`. Simpan di `SPREADSHEET_ID`.
2. Buka https://console.cloud.google.com, buat project baru (misalnya "lki-bot").
3. Menu **APIs & Services > Library**: aktifkan **Google Sheets API** dan **Google Drive API**.
4. Menu **IAM & Admin > Service Accounts > Create service account**. Nama bebas, lewati pilihan peran.
5. Buka service account yang baru dibuat, tab **Keys > Add key > Create new key > JSON**. File JSON terunduh. Ganti namanya menjadi `service_account.json` dan taruh di folder proyek ini (sudah ada di `.gitignore`).
6. Buka file JSON itu, salin nilai `client_email` (bentuk `nama@project.iam.gserviceaccount.com`).
7. Di spreadsheet, klik **Share**, tempel email itu, beri peran **Editor**. Tanpa langkah ini bot mendapat error 403 atau "not found".

Saat pertama dijalankan, bot membuat sheet **Bukti, Pencocokan, Rekon, Referensi**. Sheet **Cash Report - Januari 2026** dan sejenisnya dibuat otomatis saat mutasi diunggah. Jangan mengubah urutan atau nama kolom pada baris judul.

## 3. Gemini API

1. Buka https://aistudio.google.com/apikey, buat API key. Simpan di `GEMINI_API_KEY`.
2. `GEMINI_MODEL` default `gemini-2.5-flash`. Nama model bisa berubah. Bila muncul error "model not found", lihat daftar model di AI Studio dan ganti nilainya.
3. Batas free tier berlaku per proyek dan bisa berubah. Lihat di https://aistudio.google.com/rate-limit. Kode otomatis mencoba ulang saat kena error 429 atau 503.

## 4. Tesseract (opsional, pembaca kedua)

- **Windows:** pasang dari https://github.com/UB-Mannheim/tesseract/wiki, centang bahasa **Indonesian** saat instalasi. Isi `TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe` di `.env`.
- **macOS:** `brew install tesseract tesseract-lang`
- **Ubuntu/Debian:** `sudo apt install tesseract-ocr tesseract-ocr-ind`

Belum terpasang? Isi `USE_TESSERACT=false`. Bot tetap jalan, tetapi tidak ada pemeriksaan kedua.

## 5. Pasang dan jalankan

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate      macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # Windows: copy .env.example .env
# isi .env: token bot, ID Telegram, API key Gemini, ID spreadsheet
python -m lki.cli siapkan   # membuat sheet-sheet; cek spreadsheet Anda
python -m lki.bot           # menjalankan bot
```

Kalau `siapkan` gagal: lihat bagian Masalah umum di bawah.

## 6. Skenario uji

1. Di sheet **Referensi**, isi kolom C-D dengan rekening perusahaan uji (boleh 4 digit terakhir) dan nama pemilik. Ini dipakai untuk menentukan arah masuk atau keluar. Kategori ada di kolom A (18 nilai, bisa diedit).
2. **Fase 1:** kirim 2 sampai 3 foto bukti ke bot. Cek sheet **Bukti**: jenis, tanggal, nominal, arah, status, dan kolom OCR. Bot membalas ringkasan singkat. Foto kabur akan diminta kirim ulang.
3. **Fase 2:** kirim PDF mutasi BRI (teks bisa diseleksi). Cek sheet **Cash Report - ...** dan **Rekon**. DEBET berisi uang masuk dan KREDIT uang keluar (kebalikan dari mutasi bank). Baris yang tidak lolos validasi saldo diberi awalan `[PERIKSA ...]`.
4. Bot menjalankan pencocokan otomatis. Cek sheet **Pencocokan**: status (satu kandidat, banyak kandidat, tanpa pasangan, konflik, kas operasional, perlu diperiksa), kandidat, dan rekomendasi.
5. **Review:** isi kolom `Keputusan` (Setuju atau Tolak). Bila banyak kandidat, isi `Pilihan Kandidat` (1, 2, atau 3). Kategori Final dan Keterangan Final sudah terisi usulan AI dan boleh diubah.
6. Kirim `/terapkan`. Cash Report terisi kategori, keterangan, dan lampiran. Struk dan resi (status kas operasional) dibuat sebagai baris di sheet **Kas Operasional - ...**. Status di sheet Bukti berubah.
7. `/status` menampilkan ringkasan status bukti. `/cocokkan` menjalankan pencocokan ulang secara manual.

Tanpa Telegram, semua langkah juga bisa dijalankan dari terminal:
`python -m lki.cli bukti foto.jpg`, `python -m lki.cli mutasi mutasi.pdf`, `python -m lki.cli cocokkan`, `python -m lki.cli terapkan`.

Tes logika tanpa API apa pun (memakai Google Sheets dan AI palsu): `python tests/test_core.py`.

## 7. Menyesuaikan parser BRI

Parser (`lki/mutasi_bri.py`) ditulis berdasarkan dugaan tata letak mutasi BRI: tiap transaksi diawali `dd/mm/yy jj:mm:ss`, diikuti uraian, lalu angka berformat `1,234,567.89` (debet, kredit, saldo). Arah ditentukan dari perubahan saldo berjalan dan dicocokkan dengan kolom debet/kredit. Format asli belum diuji. Bila hasilnya salah:

1. Jalankan `python -m lki.cli teks-mutasi mutasi.pdf` untuk melihat teks yang diekstrak.
2. Samakan `REGEX_TANGGAL` dan `REGEX_NOMINAL` di `lki/mutasi_bri.py` dengan teks itu.
3. Jalankan ulang. Baris duplikat tidak digandakan.

Untuk berbagi contoh teks ke saya agar parser disesuaikan, samarkan dulu nominal dan nama.

## 8. Batasan versi ini

- Mutasi BRI berlapis teks saja. Mutasi BNI (PDF gambar, perlu OCR) belum ada.
- Foto disimpan di folder `data/bukti` pada komputer yang menjalankan bot. Kolom File/Lampiran berisi jalur lokal, belum diunggah ke Drive.
- Satu bot satu proses. Jalankan hanya satu salinan pada satu waktu.
- Struk atau resi dianggap tunai dari kas operasional saat disetujui. Saldo Kas Operasional dihitung dari 0 (tanpa saldo awal).
- Satu baris mutasi mewakili satu bukti. Kasus "satu baris untuk beberapa item" ditangani manual.
- Akurasi baca nominal Gemini belum terukur pada bukti kita.

## 9. Masalah umum

| Gejala | Penyebab | Perbaikan |
|---|---|---|
| `Variabel ... belum diisi di file .env` | `.env` kosong atau salah tempat | Pastikan `.env` ada di folder proyek |
| `TELEGRAM_ALLOWED_IDS kosong` | ID belum diisi | Isi ID Telegram Anda |
| 403 atau `PermissionError` dari Google | Spreadsheet belum dibagikan ke `client_email` | Langkah 2.7 |
| `SpreadsheetNotFound` | `SPREADSHEET_ID` salah | Salin ulang dari URL |
| API Sheets belum aktif | Langkah 2.3 terlewat | Aktifkan Sheets API dan Drive API |
| `RESOURCE_EXHAUSTED` atau 429 dari Gemini | Kuota habis | Tunggu, atau cek limit di AI Studio |
| `model not found` | Nama model berubah | Ganti `GEMINI_MODEL` |
| `TesseractNotFoundError` | Tesseract belum terpasang atau tidak di PATH | Pasang, atau isi `TESSERACT_CMD`, atau `USE_TESSERACT=false` |
| Bot tidak membalas | Bot tidak berjalan, atau token salah | Lihat log di terminal |
| Dua bot berjalan sekaligus | Error `Conflict` dari Telegram | Hentikan salah satu |

## 10. Keamanan

- Jangan membagikan atau meng-commit `.env` dan `service_account.json`. Bila bocor, buat ulang token (BotFather `/revoke`), key Gemini, dan key service account.
- Hanya ID di `TELEGRAM_ALLOWED_IDS` yang bisa memakai bot.
- Untuk data asli, ikuti perjanjian penggunaan data dan gunakan tier Gemini berbayar (atau jalur lain) sesuai persetujuan tertulis.
