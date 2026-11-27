from __future__ import annotations

import os
import tempfile
from types import SimpleNamespace

from .bni_parser.render import render_pages
from .bni_parser.pipeline import proses_pdf


def _int_atau_none(v):
    return None if v != v or v is None else int(v)


def parse_pdf(pdf_bytes: bytes):
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "mutasi_bni.pdf")
        with open(path, "wb") as f:
            f.write(pdf_bytes)
        paths = render_pages(path)
        df, info = proses_pdf(paths)

    baris = []
    for r in df.itertuples(index=False):
        nominal = _int_atau_none(r.nominal)
        catatan = str(r.catatan or "")
        valid = (not bool(r.perlu_dicek)) and nominal is not None
        if nominal is None:
            catatan = (catatan + "; nominal tidak terbaca").strip("; ")
        baris.append(SimpleNamespace(
            tanggal=str(r.tanggal)[:10],
            jam=str(r.jam),
            uraian=f"{r.jenis} {r.keterangan}".strip(),
            arah=r.arah,
            nominal=nominal or 0,
            saldo=_int_atau_none(r.saldo),
            valid=valid,
            catatan=catatan,
        ))

    saldo_akhir = df.saldo.dropna()
    return SimpleNamespace(
        baris=baris,
        saldo_awal=info.get("saldo_awal"),
        saldo_akhir=int(saldo_akhir.iloc[-1]) if len(saldo_akhir) else None,
        peringatan=list(info.get("peringatan", [])),
    )