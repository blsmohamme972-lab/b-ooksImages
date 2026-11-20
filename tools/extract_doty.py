#!/usr/bin/env python3
"""Extractor for Doty's Cardiac Surgery: Operative Technique (and any book with the same layout).

Layout: a LEGEND page ("Figure 11-2", then "A ... B ..." descriptions) is followed by a
FIGURE page that holds only the drawings (with in-picture labels, no caption). So the picture
on page P gets the legend text of page P-1 (or P+1 when the order is reversed).

  python3 tools/extract_doty.py <slug> [--pdf PATH] [--start N] [--end N] [--pages-per-run N]

One catalog entry per figure page: the union of its drawings, captioned with the legend page's
own text (section title + figure label + panel descriptions). Resumes from progress next_page.
"""
import argparse
import datetime as dt
import re
import sys

import pymupdf

from common import CACHE_DIR, ROOT, get_book, load_sources, norm_label, read_catalog, read_progress, write_catalog, write_progress
from extract import chapter_map, clean, page_visuals, render
from context import find_context

LABEL = re.compile(r"(?m)^\s*Figure\s*(\d+\s*[-–.]\s*\d+)\s*$")


def legend_of(doc, pno):
    """Return (labels, caption text) from the legend page next to figure page `pno`."""
    for q in (pno - 1, pno + 1):
        if not 1 <= q <= doc.page_count:
            continue
        page = doc[q - 1]
        if page.get_image_info():
            continue
        t = page.get_text()
        labels = [norm_label(re.sub(r"\s+", "", m)) for m in LABEL.findall(t)]
        if not labels:
            continue
        lines = [l.strip() for l in t.splitlines() if l.strip()]
        # header: "120" page number + running title; next lines up to the body are the sub-heading
        title = next((l for l in lines[:4] if l.isupper() and len(l) > 6), "")
        first = next(i for i, l in enumerate(lines) if LABEL.match(l))
        sub = [l for l in lines[:first] if l != title and not l.isdigit()]
        heading = " ".join(sub[:2]) if sub and len(" ".join(sub[:2])) < 90 else ""
        legend = clean(" ".join(lines[first:]))
        legend = re.sub(r"\bFigure\s*(\d+)\s*[-–]\s*(\d+)\b", r"Figure \1-\2", legend)
        cap = (f"{title.title()}: {heading}. " if title else "") + legend
        return labels, clean(cap)[:1400]
    return [], ""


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
    chapter = chapter_map(doc)
    src_base = {"book": book["title"], "edition": book.get("edition", ""), "slug": a.slug,
                "drive_folder_id": load_sources()["drive_folder_id"],
                "drive_files": [p["name"] for p in book["parts"]], "drive_file_ids": [p["id"] for p in book["parts"]]}
    added = 0
    for pno in range(start, end + 1):
        page = doc[pno - 1]
        groups, scanned = page_visuals(page)
        groups = [g for g in groups if not (g.width / max(g.height, 1) > 4 and g.height < 60)]
        if not groups:
            continue
        labels, caption = legend_of(doc, pno)
        if not labels:
            excluded[f"{a.slug}:p{pno:04d}"] = {"figure": None, "pdf_page": pno, "reason": "no legend page found",
                                              "caption": clean(page.get_text())[:120]}
            continue
        rect = pymupdf.Rect(groups[0])
        for g in groups[1:]:
            rect |= g
        lab = labels[0] if len(labels) == 1 else f"{labels[0]}"
        eid = f"{a.slug}:fig-{lab}"
        if eid in entries or eid in dropped:
            eid = f"{eid}-p{pno}"
        if eid in entries or eid in dropped:
            continue
        rel = f"images/{a.slug}/{eid.split(':', 1)[1]}.jpg"
        w, h = render(page, rect, ROOT / rel)
        status = "needs_review" if scanned or len(caption) < 20 else "auto"
        e = {"id": eid, "file": rel, "kind": "figure", "figure": lab, "caption": caption, "tags": [],
             "chapter": chapter(pno),
             "source": dict(src_base, pdf_page=pno, printed_page=page.get_label() or None,
                            citation=f"{book['title']}, Figure {lab}, PDF page {pno}"),
             "context": "", "width": w, "height": h, "status": status}
        if status == "needs_review":
            e["review_reason"] = "legend missing or short, or page is a scan"
        entries[eid] = e
        added += 1
    write_catalog(a.slug, list(entries.values()))
    allv = list(entries.values())
    prog.update({"next_page": end + 1, "status": "extracted" if end >= n else "in_progress",
                 "images_cataloged": len(allv), "needs_review": sum(1 for e in allv if e["status"] == "needs_review"),
                 "excluded_count": len(excluded), "figures_expected": len({e["figure"] for e in allv if e["figure"]}),
                 "extractor": "extract_doty.py"})
    prog.setdefault("sessions", []).append({"date": dt.date.today().isoformat(), "pages": [start, end], "added": added})
    write_progress(a.slug, prog)
    print(f"{a.slug}: pages {start}-{end} of {n} done, +{added} images, {prog['needs_review']} need review, next_page={end + 1}")


if __name__ == "__main__":
    main()
