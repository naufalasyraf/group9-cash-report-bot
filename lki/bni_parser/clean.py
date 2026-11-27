import re
import difflib

BULAN = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "mei": 5, "may": 5,
         "jun": 6, "jul": 7, "agu": 8, "agt": 8, "ags": 8, "aug": 8,
         "sep": 9, "okt": 10, "oct": 10, "nov": 11, "des": 12, "dec": 12}
_FIX = str.maketrans("OoIl", "0011")


def parse_nominal(teks):
    t = (teks or "").strip()
    for ch in ("−", "–", "—"):
        t = t.replace(ch, "-")
    sign = -1 if t.startswith("-") else (1 if t.startswith("+") else 0)
    digits = re.sub(r"[^\d]", "", t)
    return sign, (int(digits) if digits else None)


def cari_bulan(s):
    s = s.lower()[:3]
    if s in BULAN:
        return BULAN[s]
    mirip = difflib.get_close_matches(s, BULAN.keys(), n=1, cutoff=0.6)
    return BULAN[mirip[0]] if mirip else None


def parse_tanggal(teks):
    m = re.match(r"([0-9OoIl]{1,2})\s*([A-Za-z]{3,4})\.?\s*([0-9OoIl]{4})", (teks or "").strip())
    if not m:
        return None
    day = int(m.group(1).translate(_FIX))
    year = int(m.group(3).translate(_FIX))
    bln = cari_bulan(m.group(2))
    if not bln or not (1 <= day <= 31):
        return None
    return f"{year}-{bln:02d}-{day:02d}"


def solve_chain(s0_c, nom_c, sal_c, saldo_akhir=None):
    n = len(nom_c)
    layers = [list(s0_c) or [None]] + [list(c) or [None] for c in sal_c]
    NEG = -1e9
    score = [[-0.01 * j for j in range(len(layers[0]))]]
    back = [[0] * len(layers[0])]
    for k in range(1, n + 1):
        noms = set(nom_c[k - 1])
        row_s, row_b = [], []
        for j, b in enumerate(layers[k]):
            best, bi = NEG, 0
            for i, a in enumerate(layers[k - 1]):
                sc = score[k - 1][i]
                if a is not None and b is not None and a != b and abs(b - a) in noms:
                    sc += 3.0
                if sc > best:
                    best, bi = sc, i
            row_s.append(best - 0.01 * j)
            row_b.append(bi)
        score.append(row_s)
        back.append(row_b)
    if saldo_akhir is not None:
        for j, v in enumerate(layers[n]):
            if v == saldo_akhir:
                score[n][j] += 3.0
    jn = max(range(len(layers[n])), key=lambda x: score[n][x])
    idx = [0] * (n + 1)
    idx[n] = jn
    for k in range(n, 0, -1):
        idx[k - 1] = back[k][idx[k]]
    s = [layers[k][idx[k]] for k in range(n + 1)]
    confirmed = [
        s[i] is not None and s[i + 1] is not None and s[i] != s[i + 1]
        and abs(s[i + 1] - s[i]) in set(nom_c[i])
        for i in range(n)
    ]
    return s, confirmed


def susun_baris(s, confirmed, nom_c, saldo_akhir=None):
    n = len(confirmed)

    def dipercaya(k):
        if k > 0 and confirmed[k - 1]:
            return True
        if k < n and confirmed[k]:
            return True
        return k == n and saldo_akhir is not None and s[n] == saldo_akhir

    hasil = []
    for i in range(n):
        a, b = s[i], s[i + 1]
        ocr = nom_c[i][0] if nom_c[i] else None
        r = {"saldo": b, "nominal": ocr, "arah": None, "perlu_dicek": False, "catatan": ""}
        ada = a is not None and b is not None and a != b
        if confirmed[i]:
            r["nominal"] = abs(b - a)
        elif ada and dipercaya(i) and dipercaya(i + 1):
            r["nominal"] = abs(b - a)
            r["catatan"] = f"nominal OCR {ocr} dikoreksi ke {abs(b - a)} (dari selisih saldo)"
        else:
            r["perlu_dicek"] = True
            r["catatan"] = "nominal tidak cocok dengan selisih saldo" + (
                f" (selisih {abs(b - a)})" if ada else "")
        if not r["perlu_dicek"]:
            r["arah"] = "masuk" if b > a else "keluar"
        hasil.append(r)
    return hasil


def tandai_tanggal(rows):
    prev = None
    for r in rows:
        t = r.get("tanggal")
        if t is None:
            alasan = "tanggal tidak terbaca"
        elif prev and t < prev:
            alasan = "tanggal mundur dari baris sebelumnya"
        else:
            alasan = None
        if alasan:
            r["perlu_dicek"] = True
            r["catatan"] = (r["catatan"] + "; " if r["catatan"] else "") + alasan
        if t:
            prev = max(prev, t) if prev else t