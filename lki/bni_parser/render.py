import os
import pymupdf


def render_pages(pdf_path, out_dir="debug", dpi=300):
    os.makedirs(out_dir, exist_ok=True)
    doc = pymupdf.open(pdf_path)
    paths = []
    for i, page in enumerate(doc, start=1):
        path = os.path.join(out_dir, f"page_{i}.png")
        page.get_pixmap(dpi=dpi).save(path)
        paths.append(path)
    return paths