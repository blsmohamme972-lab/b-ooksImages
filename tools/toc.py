#!/usr/bin/env python3
"""Print a book's table of contents (chapters + first PDF page) to decide its scope.

Usage: python3 tools/toc.py <slug> [--pdf PATH] [--level 2]

Use it before the first extraction of a book, then set "include_chapters" or
"exclude_chapters" (regexes on chapter titles) for that book in sources/sources.json.
"""
import argparse

import pymupdf

from common import CACHE_DIR

ap = argparse.ArgumentParser()
ap.add_argument("slug"); ap.add_argument("--pdf"); ap.add_argument("--level", type=int, default=2)
a = ap.parse_args()
doc = pymupdf.open(a.pdf or str(CACHE_DIR / a.slug / f"{a.slug}.pdf"))
toc = doc.get_toc(simple=True)
if not toc:
    print("No TOC in this PDF: skim the contents pages instead (pdftotext -f 1 -l 30).")
for lvl, title, page in toc:
    if lvl <= a.level:
        print(f"{'  ' * (lvl - 1)}{title}  [p{page}]")
