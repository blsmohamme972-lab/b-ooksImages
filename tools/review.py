#!/usr/bin/env python3
"""Review / enrich catalog entries.

  python3 tools/review.py list <slug> [--status needs_review] [--limit N]
  python3 tools/review.py set <id> [--caption TEXT] [--caption-ar TEXT] [--tags a,b,c]
                                   [--figure 3.1] [--ok]
  python3 tools/review.py crop <id> <x0> <y0> <x1> <y1> [--page N] [--pdf PATH]
        re-render the image from its PDF page; box is in fractions 0..1 of the page
        (e.g. 0 0.1 1 0.55 = full width, from 10% to 55% of the page height);
        --page N takes it from another PDF page (figure printed before/after its caption)
  python3 tools/review.py drop <id> --reason TEXT
        delete a decorative/duplicate image; recorded in progress "dropped" so it
        is never re-added. Every drop needs a reason (nothing disappears silently).

--ok marks the entry status "reviewed".
"""
import argparse
import re

import pymupdf

from common import CACHE_DIR, ROOT, read_catalog, read_progress, write_catalog, write_progress


def find(eid):
    slug = eid.split(":", 1)[0]
    entries = read_catalog(slug)
    for e in entries:
        if e["id"] == eid:
            return slug, entries, e
    raise SystemExit(f"no such id: {eid}")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    l = sub.add_parser("list"); l.add_argument("slug"); l.add_argument("--status", default="needs_review")
    l.add_argument("--limit", type=int, default=50)
    s = sub.add_parser("set"); s.add_argument("id"); s.add_argument("--caption")
    s.add_argument("--caption-ar"); s.add_argument("--tags"); s.add_argument("--figure")
    s.add_argument("--ok", action="store_true")
    c = sub.add_parser("crop"); c.add_argument("id"); c.add_argument("box", nargs=4, type=float)
    c.add_argument("--pdf"); c.add_argument("--page", type=int, help="take the crop from this PDF page instead")
    d = sub.add_parser("drop"); d.add_argument("id"); d.add_argument("--reason", required=True)
    a = ap.parse_args()

    if a.cmd == "list":
        rows = [e for e in read_catalog(a.slug) if a.status == "all" or e["status"] == a.status]
        print(f"{len(rows)} entries with status={a.status}")
        for e in rows[: a.limit]:
            print(f"- {e['id']}  p{e['source']['pdf_page']}  {e['file']}")
            print(f"    caption: {e['caption'][:200]}")
            if e.get("review_reason"):
                print(f"    why: {e['review_reason']}")
        return

    slug, entries, e = find(a.id)
    if a.cmd == "set":
        if a.caption is not None: e["caption"] = a.caption
        if a.caption_ar is not None: e["caption_ar"] = a.caption_ar
        if a.tags is not None: e["tags"] = [t.strip() for t in a.tags.split(",") if t.strip()]
        if a.figure is not None: e["figure"] = a.figure
        if a.ok:
            e["status"] = "reviewed"; e.pop("review_reason", None)
    elif a.cmd == "crop":
        pdf = a.pdf or str(CACHE_DIR / slug / f"{slug}.pdf")
        if a.page:
            e["source"]["pdf_page"] = a.page
            e["source"]["citation"] = re.sub(r"PDF page \d+", f"PDF page {a.page}", e["source"]["citation"])
        page = pymupdf.open(pdf)[e["source"]["pdf_page"] - 1]
        R = page.rect
        x0, y0, x1, y1 = a.box
        clip = pymupdf.Rect(R.x0 + x0 * R.width, R.y0 + y0 * R.height,
                            R.x0 + x1 * R.width, R.y0 + y1 * R.height)
        from extract import render
        e["width"], e["height"] = render(page, clip, ROOT / e["file"])
        print(f"re-cropped {e['file']} -> {e['width']}x{e['height']} (check it, then `set {a.id} --ok`)")
    elif a.cmd == "drop":
        (ROOT / e["file"]).unlink(missing_ok=True)
        entries = [x for x in entries if x["id"] != a.id]
        prog = read_progress(slug)
        prog.setdefault("dropped", []).append(a.id)
        prog.setdefault("drop_reasons", {})[a.id] = a.reason
        write_progress(slug, prog)
    write_catalog(slug, entries)
    prog = read_progress(slug)
    prog["images_cataloged"] = len(entries)
    prog["needs_review"] = sum(1 for x in entries if x["status"] == "needs_review")
    if prog["status"] in ("extracted", "done"):
        prog["status"] = "done" if prog["needs_review"] == 0 else "extracted"
    write_progress(slug, prog)
    print("saved")


if __name__ == "__main__":
    main()
