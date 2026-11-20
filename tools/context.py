#!/usr/bin/env python3
"""Attach the book's own explanation of each figure to its catalog record.

The paragraph that says "(Fig. 3.3)" describes the picture in words the caption
doesn't use, so search gets much better when it is indexed too.

  python3 tools/context.py <slug> [--pdf PATH]    # backfill every entry of a book

extract.py calls find_context() for each new image automatically.
"""
import argparse
import re

import pymupdf

from common import CACHE_DIR, read_catalog, write_catalog

CAP_START = re.compile(r"^\s*(?:FIGURE|Figure|FIG\.?|Fig\.?|PLATE|Plate|TABLE|Table)\b")
_cache = {}


def _blocks(doc, pno):
    key = (id(doc), pno)
    if key not in _cache:
        if len(_cache) > 400:
            _cache.clear()
        _cache[key] = [re.sub(r"\s+", " ", b[4]).strip() for b in doc[pno - 1].get_text("blocks")
                       if b[6] == 0 and len(b[4].strip()) > 60 and not CAP_START.match(b[4])]
    return _cache[key]


def find_context(doc, pno, label, reach=2, max_blocks=2, max_chars=450):
    """Text blocks near page `pno` that cite figure `label` (e.g. '3.13')."""
    if not label:
        return ""
    num = re.escape(label).replace(r"\.", r"[.\-–]")
    pat = re.compile(r"(?:FIGS?|Figs?|Figures?)\.?\s*(?:[\dA-Za-z.\-–]+\s*(?:,|and|&|to)\s*)*" + num + r"(?![\d])",
                     re.I)
    out = []
    order = sorted(range(max(1, pno - reach), min(doc.page_count, pno + reach) + 1), key=lambda p: abs(p - pno))
    for p in order:
        for t in _blocks(doc, p):
            if pat.search(t):
                out.append(t[:max_chars])
                if len(out) >= max_blocks:
                    return " … ".join(out)
    return " … ".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("slug")
    ap.add_argument("--pdf")
    a = ap.parse_args()
    doc = pymupdf.open(a.pdf or str(CACHE_DIR / a.slug / f"{a.slug}.pdf"))
    entries = read_catalog(a.slug)
    n = 0
    for e in entries:
        c = find_context(doc, e["source"]["pdf_page"], e.get("figure"))
        e["context"] = c
        n += bool(c)
    write_catalog(a.slug, entries)
    print(f"{a.slug}: context found for {n}/{len(entries)} images")


if __name__ == "__main__":
    main()
