import cv2
import pandas as pd
from .ocr import load_gray, auto_threshold, binarize, ocr_words, CellReader, LEVELS
from .parse import (cari_jangkar, kalibrasi, cari_saldo_awal, baca_ringkasan,
                    bangun_baris, periksa_baris)
from .clean import parse_tanggal, solve_chain, susun_baris, tandai_tanggal


def gambar_debug(page, rows, kal, path):
    vis = cv2.cvtColor(page["bw"], cv2.COLOR_GRAY2BGR)
    H, W = vis.shape[:2]
    cv2.line(vis, (int(kal["date_x1"]), 0), (int(kal["date_x1"]), H), (0, 160, 0), 2)
    for r in rows:
        if r["halaman"] != page["no"]:
            continue
        warna = (0, 0, 255) if r["perlu_dicek"] else (255, 0, 0)
        tebal = 4 if r["perlu_dicek"] else 2
        for key in ("box_nom", "box_sal"):
            x0, y0, x1, y1 = r[key]
            cv2.rectangle(vis, (x0, y0), (x1, y1), warna, tebal)
        cv2.rectangle(vis, (0, r["box_nom"][1]), (W - 1, r["box_nom"][3]), (0, 120, 255), 1)
    cv2.imwrite(path, vis)


def proses_pdf(paths, debug_dir="debug"):
    pages = []
    for i, path in enumerate(paths, start=1):
        gray = load_gray(path)
        t = auto_threshold(gray)
        bw = binarize(gray, t)
        words = ocr_words(bw)
        pages.append({"no": i, "gray": gray, "bw": bw, "thresh": t, "words": words,
                      "H": gray.shape[0], "W": gray.shape[1], "anchors": cari_jangkar(words)})

    kal = kalibrasi(pages)
    peringatan = periksa_baris(pages, kal)
    for p in pages:
        p["reader"] = CellReader(p["gray"], p["thresh"], gap=max(8, int(0.6 * kal["h"])))

    rows = []
    for p in pages:
        rows.extend(bangun_baris(p, kal))
    n = len(rows)

    p0 = next(p for p in pages if p["anchors"])
    sa_box = cari_saldo_awal(p0, kal) if p0["no"] == 1 else None
    ringkasan = baca_ringkasan(p0) if p0["no"] == 1 else None
    saldo_akhir = ringkasan[3] if ringkasan else None
    if sa_box is None:
        peringatan.append("Saldo awal tidak ditemukan; transaksi pertama tidak bisa diverifikasi.")

    lvl_nom = [0] * n
    lvl_sal = [0] * (n + 1)      # indeks 0 = saldo awal
    for putaran in range(len(LEVELS)):
        nom_c = [rows[i]["reader"].kandidat(rows[i]["box_nom"], lvl_nom[i]) for i in range(n)]
        sal_c = [rows[i]["reader"].kandidat(rows[i]["box_sal"], lvl_sal[i + 1]) for i in range(n)]
        s0_c = p0["reader"].kandidat(sa_box, lvl_sal[0]) if sa_box else [None]
        s, conf = solve_chain(s0_c, nom_c, sal_c, saldo_akhir)
        bad = [i for i in range(n) if not conf[i]]
        if not bad or putaran == len(LEVELS) - 1:
            break
        for i in bad:
            lvl_nom[i] = putaran + 1
            lvl_sal[i] = max(lvl_sal[i], putaran + 1)
            lvl_sal[i + 1] = max(lvl_sal[i + 1], putaran + 1)

    for r, h in zip(rows, susun_baris(s, conf, nom_c, saldo_akhir)):
        r.update(h)
        r["tanggal"] = parse_tanggal(r["tanggal_teks"])
    tandai_tanggal(rows)

    for p in pages:
        gambar_debug(p, rows, kal, f"{debug_dir}/page_{p['no']}_boxes.png")

    kolom = ["halaman", "tanggal", "jam", "jenis", "keterangan", "nominal",
             "arah", "saldo", "perlu_dicek", "catatan"]
    df = pd.DataFrame([{k: r.get(k) for k in kolom} for r in rows], columns=kolom)
    info = {"saldo_awal": s[0], "ringkasan": ringkasan, "peringatan": peringatan}
    return df, info