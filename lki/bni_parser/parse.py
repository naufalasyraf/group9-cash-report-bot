import re
import numpy as np

NUM_RE = re.compile(r"^[+\-−–—~]?[\d.,]{3,}$")
DATE_RE = re.compile(r"[0-9OoIl]{1,2}[A-Za-z]{3,4}\.?[0-9OoIl]{4}")
TIME_RE = re.compile(r"\d{1,2}[:.;]\d{2}[:.;]\d{2}")


def klaster_1d(items, tol, key=lambda v: v):
    items = sorted(items, key=key)
    out = []
    for it in items:
        if out and key(it) - key(out[-1][-1]) <= tol:
            out[-1].append(it)
        else:
            out.append([it])
    return out


def kelompok_baris(df):
    d = df.sort_values(["cy", "left"]).copy()
    if d.empty:
        d["baris"] = []
        return d
    gap = 0.5 * float(d.height.median())
    d["baris"] = (d.cy.diff() > gap).cumsum()
    return d


def cari_jangkar(words):
    hasil = []
    if words.empty:
        return hasil
    d = kelompok_baris(words)
    for _, g in d.groupby("baris"):
        toks = list(g.sort_values("left").itertuples())
        ketemu = False
        for k in range(len(toks)):
            for n in (1, 2, 3):
                win = toks[k:k + n]
                if len(win) < n:
                    break
                if DATE_RE.fullmatch("".join(t.text for t in win)):
                    hasil.append({
                        "cy": float(np.mean([t.cy for t in win])),
                        "left": float(win[0].left),
                        "right": float(win[-1].right),
                        "teks": " ".join(t.text for t in win),
                    })
                    ketemu = True
                    break
            if ketemu:
                break
    return sorted(hasil, key=lambda a: a["cy"])


def pita(anchors, sp):
    cys = [a["cy"] for a in anchors]
    for i, a in enumerate(anchors):
        prev = cys[i - 1] if i > 0 else a["cy"] - sp
        nxt = cys[i + 1] if i + 1 < len(cys) else a["cy"] + sp
        a["y0"] = (prev + a["cy"]) / 2
        a["y1"] = (a["cy"] + nxt) / 2


def kalibrasi(pages):
    semua = [a for p in pages for a in p["anchors"]]
    if not semua:
        raise ValueError("Tidak ada baris bertanggal terdeteksi. Cek debug/page_1_text.txt: "
                         "apakah tanggal (misal '01 Jan 2026') terbaca?")
    tinggi = [p["words"].height.values for p in pages if len(p["words"])]
    h = float(np.median(np.concatenate(tinggi)))
    tol = 1.2 * h

    terbaik = None
    for kunci in ("right", "left"):
        kl = max(klaster_1d(semua, tol, key=lambda a, k=kunci: a[k]), key=len)
        if terbaik is None or len(kl) > len(terbaik[1]):
            terbaik = (kunci, kl)
    kunci, kl = terbaik
    nilai = float(np.median([a[kunci] for a in kl]))
    for p in pages:
        p["anchors"] = [a for a in p["anchors"] if abs(a[kunci] - nilai) <= tol]
    kept = [a for p in pages for a in p["anchors"]]
    date_x1 = max(a["right"] for a in kept)
    x_min = date_x1 + tol

    diffs = []
    for p in pages:
        diffs += list(np.diff([a["cy"] for a in p["anchors"]]))
    sp = float(np.median(diffs)) if diffs else 3.0 * h
    for p in pages:
        pita(p["anchors"], sp)

    items = []
    for p in pages:
        w = p["words"]
        for a in p["anchors"]:
            band = w[(w.cy >= a["y0"]) & (w.cy < a["y1"]) & (w.left > x_min)]
            for t in band.itertuples():
                if NUM_RE.match(t.text):
                    items.append((float(t.right), float(t.width)))
    n_anchor = len(kept)
    kls = sorted(klaster_1d(items, tol, key=lambda t: t[0]), key=len, reverse=True)[:2]
    if len(kls) < 2 or len(kls[1]) < max(2, 0.2 * n_anchor):
        raise ValueError("Dua kolom angka (nominal dan saldo) tidak terdeteksi. "
                         "Cek debug/page_1_text.txt dan debug/page_1_bw.png.")
    kls.sort(key=lambda c: np.median([t[0] for t in c]))
    nom_r = float(np.median([t[0] for t in kls[0]]))
    sal_r = float(np.median([t[0] for t in kls[1]]))
    lebar = max(np.percentile([t[1] for t in c], 90) for c in kls)
    cell_w = max(1.6 * lebar, 6 * h)
    pad = 0.5 * h
    return {
        "h": h, "tol": tol, "sp": sp, "date_x1": date_x1, "x_min": x_min,
        "nom_r": nom_r, "sal_r": sal_r,
        "nom_x": (max(nom_r - cell_w, x_min), nom_r + pad),
        "sal_x": (max(sal_r - cell_w, nom_r + pad), sal_r + pad),
    }


def cari_saldo_awal(page, kal):
    if not page["anchors"]:
        return None
    w, first = page["words"], page["anchors"][0]
    c = w[(w.cy < first["y0"]) & ((w.right - kal["sal_r"]).abs() <= kal["tol"])]
    c = c[c.text.apply(lambda t: bool(NUM_RE.match(t)))]
    if c.empty:
        return None
    cy = float(c.cy.max())
    half = 0.4 * kal["sp"]
    return (int(kal["sal_x"][0]), int(max(cy - half, 0)),
            int(kal["sal_x"][1]), int(min(cy + half, page["H"])))


def baca_ringkasan(page):
    if not page["anchors"]:
        return None
    w = page["words"]
    atas = w[w.cy < page["anchors"][0]["y0"]]
    for _, g in kelompok_baris(atas).groupby("baris"):
        angka = [t for t in g.sort_values("left").text
                 if NUM_RE.match(t) and len(re.sub(r"\D", "", t)) >= 4]
        if len(angka) == 4:
            return [int(re.sub(r"\D", "", a)) for a in angka]
    return None


def bangun_baris(page, kal):
    w, tol = page["words"], kal["tol"]
    hasil = []
    for a in page["anchors"]:
        y0, y1 = int(max(a["y0"], 0)), int(min(a["y1"], page["H"]))
        band = w[(w.cy >= a["y0"]) & (w.cy < a["y1"])]
        kiri = band[band.right <= kal["date_x1"] + tol]
        m = TIME_RE.search(" ".join(kiri.sort_values(["cy", "left"]).text))
        ket = band[(band.left > kal["x_min"]) & (band.right <= kal["nom_x"][0])
                   & band.text.str.contains(r"\w", regex=True)]
        baris_ket = []
        if not ket.empty:
            for _, g in kelompok_baris(ket).groupby("baris"):
                baris_ket.append(" ".join(g.sort_values("left").text))
        hasil.append({
            "halaman": page["no"],
            "tanggal_teks": a["teks"],
            "jam": m.group(0).replace(".", ":").replace(";", ":") if m else None,
            "jenis": baris_ket[0] if baris_ket else "",
            "keterangan": " ".join(baris_ket[1:]),
            "box_nom": (int(kal["nom_x"][0]), y0, int(kal["nom_x"][1]), y1),
            "box_sal": (int(kal["sal_x"][0]), y0, int(kal["sal_x"][1]), y1),
            "reader": page["reader"],
        })
    return hasil


def periksa_baris(pages, kal):
    msg = []
    for p in pages:
        a = p["anchors"]
        if not a:
            continue
        w = p["words"]
        n_jam = int(w[w.right <= kal["date_x1"] + kal["tol"]].text
                    .apply(lambda t: bool(TIME_RE.fullmatch(t))).sum())
        if n_jam > len(a):
            msg.append(f"Halaman {p['no']}: {n_jam} jam terbaca tapi hanya {len(a)} tanggal; "
                       "kemungkinan ada baris yang tanggalnya tidak terbaca.")
        cys = [x["cy"] for x in a]
        for c0, c1 in zip(cys, cys[1:]):
            if c1 - c0 > 1.7 * kal["sp"]:
                msg.append(f"Halaman {p['no']}: jarak antar baris di y={int(c0)} tidak wajar, "
                           "kemungkinan ada baris terlewat.")
    return msg