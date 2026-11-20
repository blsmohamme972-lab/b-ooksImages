#!/usr/bin/env python3
"""Completeness check for one book: are any figures missing from the catalog?

Usage: python3 tools/audit.py <slug> [--pdf PATH]

Collects every figure number the book MENTIONS anywhere in its text
("Fig. 3.4", "Figure 54-23", "(Figs. 5.1 and 5.2)" ...) up to the last
extracted page, and lists numbers that have no catalog entry. Each one is
either a missed figure (add it with review.py / re-crop) or a cross-reference
to a figure that genuinely doesn't exist; note those in progress "audit_ok".
Run this before marking a book done.
"""
import argparse
import re

import pymupdf

from common import CACHE_DIR, norm_label, read_catalog, read_progress, write_progress

REF = re.compile(r"\b(?:FIGURES?|Figures?|FIGS?\.?|Figs?\.?)\s*((?:\d+[\.\-–]\d+[A-Za-z]?(?:\s*(?:,|and|&|to|–|-)\s*)?)+)")
ONE = re.compile(r"\d+[\.\-–]\d+")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("slug"); ap.add_argument("--pdf")
    a = ap.parse_args()
    prog = read_progress(a.slug)
    doc = pymupdf.open(a.pdf or str(CACHE_DIR / a.slug / f"{a.slug}.pdf"))
    last = min(doc.page_count, prog.get("next_page", 1) - 1)
    mentioned = {}
    for pno in range(1, last + 1):
        for m in REF.finditer(doc[pno - 1].get_text()):
            for lab in ONE.findall(m.group(1)):
                mentioned.setdefault(norm_label(lab), pno)
    have = {e["figure"] for e in read_catalog(a.slug) if e.get("figure")}
    have |= {re.sub(r"[A-Za-z]+$", "", h) for h in have}      # 27.4A/27.4F count as figure 27.4
    dropped = {d.split(":fig-", 1)[1].split("-p")[0] for d in prog.get("dropped", []) if ":fig-" in d}
    ok = set(prog.get("audit_ok", [])) | dropped | {v["figure"] for v in prog.get("excluded", {}).values() if v.get("figure")}
    missing = sorted((l for l in mentioned if l not in have and l not in ok),
                     key=lambda l: [int(x) if x.isdigit() else 0 for x in l.split(".")])
    print(f"{a.slug}: pages 1-{last}: {len(mentioned)} figure numbers mentioned, "
          f"{len(have)} cataloged, {len(prog.get('excluded', {}))} excluded as out of scope, "
          f"{len(missing)} missing")
    for l in missing:
        print(f"  MISSING Figure {l}  (first mentioned on PDF page {mentioned[l]})")
    prog["audit_missing"] = missing
    write_progress(a.slug, prog)


if __name__ == "__main__":
    main()
