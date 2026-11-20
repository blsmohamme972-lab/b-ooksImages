#!/usr/bin/env python3
"""Extractor for SCANNED books (every page is one big image, no text layer).

  python3 tools/extract_scanned.py <slug> [--pdf PATH] [--start N] [--end N] [--pages-per-run N] [--debug]

Needs:  pip install rapidocr-onnxruntime   (OCR; no system packages)

Per page:
  1. render at ~110 dpi, OCR it (text lines with boxes);
  2. a legend is an OCR line starting with "Figure N" / "Fig. N"; its caption is that line plus the
     lines under it until a vertical gap;
  3. graphics = dark pixels left after blanking the OCR text boxes, merged into blobs;
  4. layout used by the atlas this was written for: picture ABOVE its legend. Blobs between the
     previous legend and this one belong to this legend; crop = their union (labels inside it
     stay because the crop is a rectangle);
  5. blobs with no legend are logged as excluded ("no caption"); nothing is saved without a caption.
Progress/catalog/resume behave exactly like extract.py (same files, same statuses).
"""
import argparse
import datetime as dt
import re
import sys

import numpy as np
import pymupdf

from common import CACHE_DIR, ROOT, get_book, load_sources, read_catalog, read_progress, write_catalog, write_progress

LEGEND = re.compile(r"^\s*(?:Figure|FIGURE|Fig\.?)\s*([A-Z]?\d+(?:[\.\-]\d+)?[A-Za-z]?)\b")
DPI = 110
_ocr = None


def ocr_page(arr):
    global _ocr
    if _ocr is None:
        from rapidocr_onnxruntime import RapidOCR
        _ocr = RapidOCR()
    res, _ = _ocr(arr)
    lines = []
    for box, text, score in (res or []):
        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        lines.append({"text": text.strip(), "x0": min(xs), "y0": min(ys), "x1": max(xs), "y1": max(ys), "score": float(score)})
    return lines


def blobs_of(arr, lines):
    """Non-white regions outside text boxes, merged into rectangles (pixel coords)."""
    from scipy import ndimage as ndi
    g = arr if arr.ndim == 2 else arr.mean(axis=2)
    ink = g < 200
    for ln in lines:
        ink[max(0, int(ln["y0"]) - 2):int(ln["y1"]) + 3, max(0, int(ln["x0"]) - 2):int(ln["x1"]) + 3] = False
    ink[: int(0.07 * g.shape[0]), :] = False          # running header / page number strip
    dil = ndi.binary_dilation(ink, structure=np.ones((3, 3)), iterations=int(0.018 * g.shape[1]))
    lab, n = ndi.label(dil)
    # a blob is a DRAWING only if it holds a big connected stroke; paragraphs the OCR missed are just
    # many small letters (every component small), so they are not kept
    lab2, n2 = ndi.label(ink)
    drawing = {}
    for sl2, k in zip(ndi.find_objects(lab2), range(1, n2 + 1)):
        h2, w2 = sl2[0].stop - sl2[0].start, sl2[1].stop - sl2[1].start
        if (h2 >= 0.06 * g.shape[0] or w2 >= 0.09 * g.shape[1]) and not (h2 < 0.012 * g.shape[0] or w2 < 0.012 * g.shape[1]):
            yy, xx = np.nonzero(lab2[sl2] == k)
            bid = int(lab[sl2[0].start + yy[0], sl2[1].start + xx[0]])
            b = drawing.get(bid)
            box = (sl2[1].start, sl2[0].start, sl2[1].stop, sl2[0].stop)
            drawing[bid] = box if b is None else (min(b[0], box[0]), min(b[1], box[1]), max(b[2], box[2]), max(b[3], box[3]))
    out = []
    for sl, idx in zip(ndi.find_objects(lab), range(1, n + 1)):
        ys, xs = sl
        h, w = ys.stop - ys.start, xs.stop - xs.start
        if h < 0.05 * g.shape[0] or w < 0.06 * g.shape[1] or idx not in drawing:
            continue
        if ink[sl][lab[sl] == idx].sum() < 400:
            continue
        bx = drawing[idx]                       # crop to the big strokes (+margin), not the dilated blob
        m = int(0.025 * g.shape[1])
        out.append((max(bx[0] - m, xs.start), max(bx[1] - m, ys.start), min(bx[2] + m, xs.stop), min(bx[3] + m, ys.stop)))
    return out


def legends_of(lines):
    lines = sorted(lines, key=lambda l: (l["y0"], l["x0"]))
    legs = []
    used = set()
    for i, ln in enumerate(lines):
        m = LEGEND.match(ln["text"])
        if not m or i in used:
            continue
        label = m.group(1)
        cap = [ln["text"]]
        x0, y0, x1, y1 = ln["x0"], ln["y0"], ln["x1"], ln["y1"]
        lh = max(ln["y1"] - ln["y0"], 8)
        last = ln
        for j in range(i + 1, len(lines)):
            nx = lines[j]
            if nx["y0"] - last["y1"] > 1.2 * lh or nx["x0"] > x1 + 40 or nx["x1"] < x0 - 40 or LEGEND.match(nx["text"]):
                if nx["y0"] - last["y1"] > 1.2 * lh:
                    break
                continue
            cap.append(nx["text"])
            used.add(j)
            last = nx
            x1, y1 = max(x1, nx["x1"]), nx["y1"]
        legs.append({"label": label, "caption": " ".join(cap), "box": (x0, y0, x1, y1)})
    return legs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("slug")
    ap.add_argument("--pdf")
    ap.add_argument("--start", type=int)
    ap.add_argument("--end", type=int)
    ap.add_argument("--pages-per-run", type=int)
    a = ap.parse_args()
    book = get_book(a.slug)
    doc = pymupdf.open(a.pdf or str(CACHE_DIR / a.slug / f"{a.slug}.pdf"))
    n = doc.page_count
    prog = read_progress(a.slug)
    prog["total_pages"] = n
    start = a.start or prog.get("next_page", 1)
    end = min(a.end or (start + a.pages_per_run - 1 if a.pages_per_run else n), n)
    entries = {e["id"]: e for e in read_catalog(a.slug)}
    dropped = set(prog.get("dropped", []))
    excluded = prog.setdefault("excluded", {})
    src_base = {"book": book["title"], "edition": book.get("edition", ""), "slug": a.slug,
                "drive_folder_id": load_sources()["drive_folder_id"],
                "drive_files": [p["name"] for p in book["parts"]], "drive_file_ids": [p["id"] for p in book["parts"]]}
    added = 0
    for pno in range(start, end + 1):
        page = doc[pno - 1]
        pm = page.get_pixmap(dpi=DPI, colorspace=pymupdf.csGRAY, alpha=False)
        arr = np.frombuffer(pm.samples, dtype=np.uint8).reshape(pm.height, pm.width)
        lines = ocr_page(arr)
        legs = legends_of(lines)
        blobs = blobs_of(arr, lines)
        scale = 72.0 / DPI
        prev_bottom = 0
        used_blobs = set()
        for k, lg in enumerate(sorted(legs, key=lambda l: l["box"][1])):
            top = lg["box"][1]
            mine = [i for i, b in enumerate(blobs) if prev_bottom - 5 <= (b[1] + b[3]) / 2 <= top + 5 and i not in used_blobs]
            prev_bottom = lg["box"][3]
            if not mine:
                excluded[f"{a.slug}:p{pno:04d}-f{lg['label']}"] = {"figure": lg["label"], "pdf_page": pno, "reason": "legend without picture",
                                                                   "caption": lg["caption"][:200]}
                continue
            used_blobs.update(mine)
            x0 = min(blobs[i][0] for i in mine); y0 = min(blobs[i][1] for i in mine)
            x1 = max(blobs[i][2] for i in mine); y1 = max(blobs[i][3] for i in mine)
            if y1 > lg["box"][1] - 2 > y0 + 40:      # keep the legend text out of the picture
                y1 = lg["box"][1] - 2
            rect = pymupdf.Rect(x0 * scale, y0 * scale, x1 * scale, y1 * scale)
            eid = f"{a.slug}:fig-{lg['label']}"
            if eid in entries or eid in dropped:
                eid = f"{eid}-p{pno}"
            if eid in entries or eid in dropped:
                continue
            from extract import render
            rel = f"images/{a.slug}/{eid.split(':', 1)[1]}.jpg"
            w, h = render(page, rect, ROOT / rel)
            entries[eid] = {"id": eid, "file": rel, "kind": "figure", "figure": lg["label"], "caption": lg["caption"], "tags": [],
                            "chapter": None,
                            "source": dict(src_base, pdf_page=pno, printed_page=None,
                                           citation=f"{book['title']}, Figure {lg['label']}, PDF page {pno}"),
                            "context": "", "width": w, "height": h, "status": "auto", "ocr": True}
            added += 1
        for i, b in enumerate(blobs):
            if i not in used_blobs:
                excluded[f"{a.slug}:p{pno:04d}-b{i}"] = {"figure": None, "pdf_page": pno, "reason": "no caption", "caption": ""}
        if pno % 25 == 0:
            print(f"  page {pno}/{n} (+{added})", file=sys.stderr)
            write_catalog(a.slug, list(entries.values()))
    write_catalog(a.slug, list(entries.values()))
    allv = list(entries.values())
    prog.update({"next_page": end + 1, "status": "extracted" if end >= n else "in_progress", "images_cataloged": len(allv),
                 "needs_review": sum(1 for e in allv if e["status"] == "needs_review"), "excluded_count": len(excluded),
                 "figures_expected": len({e["figure"] for e in allv if e["figure"]}), "extractor": "extract_scanned.py"})
    prog.setdefault("sessions", []).append({"date": dt.date.today().isoformat(), "pages": [start, end], "added": added})
    write_progress(a.slug, prog)
    print(f"{a.slug}: pages {start}-{end} of {n} done, +{added} images, next_page={end + 1}")


if __name__ == "__main__":
    main()
