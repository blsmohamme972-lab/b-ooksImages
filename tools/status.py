#!/usr/bin/env python3
"""Where did the last session stop? Run this FIRST in every session.

Usage:
  python3 tools/status.py            # table of all books + the next thing to do
  python3 tools/status.py --fix      # recompute counts in progress/*.json from the catalogs

Book states:  not_started -> in_progress (pages remain) -> extracted (all pages done,
review items may remain) -> done (extracted and needs_review == 0).
"""
import sys

from common import all_slugs, get_book, read_catalog, read_progress, write_progress


def refresh(slug, prog):
    entries = read_catalog(slug)
    prog["images_cataloged"] = len(entries)
    prog["needs_review"] = sum(1 for e in entries if e["status"] == "needs_review")
    prog["figures_expected"] = len({e["figure"] for e in entries if e.get("figure")})
    if prog["status"] in ("extracted", "done"):
        clean = prog["needs_review"] == 0 and not prog.get("audit_missing")
        prog["status"] = "done" if clean else "extracted"
    return prog


def main():
    fix = "--fix" in sys.argv
    rows, nxt = [], None
    for slug in all_slugs():
        prog = read_progress(slug)
        if prog["status"] != "not_started":
            prog = refresh(slug, prog)
            if fix:
                write_progress(slug, prog)
        total = prog.get("total_pages") or "?"
        done_pages = (prog.get("next_page", 1) - 1)
        rows.append((slug, prog["status"], f"{done_pages}/{total}", prog.get("images_cataloged", 0),
                     prog.get("needs_review", 0), len(prog.get("audit_missing", []))))
        if nxt is None and prog["status"] == "in_progress":
            nxt = f"CONTINUE extracting {slug} from page {prog['next_page']}"
        elif nxt is None and prog["status"] == "extracted":
            nxt = (f"REVIEW {slug}: {prog['needs_review']} images need review (tools/review.py list {slug}), "
                   f"{len(prog.get('audit_missing', []))} figure numbers unresolved (tools/audit.py {slug})")
    if nxt is None:
        for slug, st, *_r in rows:
            if st == "not_started":
                nxt = f"START {slug} ({len(get_book(slug)['parts'])} Drive part(s))"
                break
    w = max(len(r[0]) for r in rows)
    print(f"{'book'.ljust(w)}  {'status':12} {'pages':>11} {'images':>7} {'review':>7} {'audit':>6}")
    for r in rows:
        print(f"{r[0].ljust(w)}  {r[1]:12} {r[2]:>11} {r[3]:>7} {r[4]:>7} {r[5]:>6}")
    tot = sum(r[3] for r in rows)
    print(f"\nTotal images: {tot}")
    print(f"NEXT: {nxt or 'everything is done — re-list the Drive folder for new sources'}")


if __name__ == "__main__":
    main()
