#!/usr/bin/env python3
"""Quick layout probe of a downloaded book (run before the first extraction).

  python3 tools/probe.py <slug> [<slug> ...]

Prints pages, share of pages with text, figure legends found in a sample, images per page, TOC size
and the PDF title/edition metadata (use it to spot a second edition of a book we already have).
"""
import re
import sys

import pymupdf

from common import CACHE_DIR

LEG = re.compile(r"(?m)^[\s•· ]*(?:FIGURE|Figure|FIG\.?|Fig\.?)\s*[\dA-Z]*[\.\-–]?\s*\d+")
for slug in sys.argv[1:]:
    try:
        d = pymupdf.open(CACHE_DIR / slug / f"{slug}.pdf")
    except Exception as e:
        print(slug, "cannot open:", e)
        continue
    n = d.page_count
    step = max(1, n // 60)
    txt = img = leg = tot = 0
    for p in range(0, n, step):
        pg = d[p]
        t = pg.get_text()
        tot += 1
        txt += len(t) > 200
        img += len(pg.get_image_info()) > 0
        leg += len(LEG.findall(t))
    md = d.metadata or {}
    print(f"{slug}: pages={n} text={txt}/{tot} with-images={img}/{tot} legends-in-sample={leg} toc={len(d.get_toc())} title={md.get('title')!r}")
