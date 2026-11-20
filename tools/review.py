#!/usr/bin/env python3
"""Review / enrich catalog entries.

  python3 tools/review.py list <slug> [--status needs_review] [--limit N]
  python3 tools/review.py set <id> [--caption TEXT] [--tags a,b,c]
                                   [--figure 3.1] [--ok]
  python3 tools/review.py crop <id> <x0> <y0> <x1> <y1> [--page N] [--pdf PATH]
        re-render the image from its PDF page; box is in fractions 0..1 of the page
        (e.g. 0 0.1 1 0.55 = full width, from 10% to 55% of the page height);
        --page N takes it from another PDF page (figure printed before/after its caption)
  python3 tools/review.py drop <id> --reason TEXT
        delete a decorative/duplicate image; recorded in progress "dropped" so it
        is never re-added. Every drop needs a reason (nothing disappears silently).

  python3 tools/review.py add <slug> <figure-label> --page N --box x0 y0 x1 y1 --caption TEXT
        add a figure the extractor missed (box = fractions of the page); status "reviewed"
  python3 tools/review.py excluded <slug>
        list figures skipped as out of scope (charts, tables, ECGs, chapters), with reasons
  python3 tools/review.py include <slug> <figure-label-or-id>
        undo a wrong exclusion: adds it to "force_include"; then re-run
        tools/extract.py <slug> --start P --end P on its page (P is shown by `excluded`)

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
    s.add_argument("--tags"); s.add_argument("--figure")
    s.add_argument("--ok", action="store_true")
    c = sub.add_parser("crop"); c.add_argument("id"); c.add_argument("box", nargs=4, type=float)
    c.add_argument("--pdf"); c.add_argument("--page", type=int, help="take the crop from this PDF page instead")
    ad = sub.add_parser("add"); ad.add_argument("slug"); ad.add_argument("label")
    ad.add_argument("--page", type=int, required=True); ad.add_argument("--caption", required=True)
    ad.add_argument("--box", nargs=4, type=float, required=True); ad.add_argument("--pdf")
    x = sub.add_parser("excluded"); x.add_argument("slug")
    i = sub.add_parser("include"); i.add_argument("slug"); i.add_argument("label")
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

    if a.cmd == "add":
        from common import norm_label
        from context import find_context
        from extract import render, chapter_map
        entries = read_catalog(a.slug)
        if not entries:
            raise SystemExit("catalog empty; run extract.py first")
        lab = norm_label(a.label)
        eid = f"{a.slug}:fig-{lab}"
        if any(e["id"] == eid for e in entries):
            eid += f"-p{a.page}"
        doc = pymupdf.open(a.pdf or str(CACHE_DIR / a.slug / f"{a.slug}.pdf"))
        page = doc[a.page - 1]
        R = page.rect
        x0, y0, x1, y1 = a.box
        clip = pymupdf.Rect(R.x0 + x0 * R.width, R.y0 + y0 * R.height, R.x0 + x1 * R.width, R.y0 + y1 * R.height)
        rel = f"images/{a.slug}/{eid.split(':', 1)[1]}.jpg"
        w, h = render(page, clip, ROOT / rel)
        src = dict(entries[0]["source"])
        book = src["book"] + (f", {src['edition']} ed." if src.get("edition") else "")
        src.update(pdf_page=a.page, printed_page=page.get_label() or None,
                   citation=f"{book}, Figure {lab}, PDF page {a.page}")
        entries.append({"id": eid, "file": rel, "kind": "figure", "figure": lab, "caption": a.caption, "tags": [],
                        "chapter": chapter_map(doc)(a.page), "source": src,
                        "context": find_context(doc, a.page, lab), "width": w, "height": h, "status": "reviewed"})
        write_catalog(a.slug, entries)
        prog = read_progress(a.slug)
        prog["images_cataloged"] = len(entries)
        write_progress(a.slug, prog)
        print("added", eid)
        return
    if a.cmd == "excluded":
        ex = read_progress(a.slug).get("excluded", {})
        print(f"{len(ex)} excluded")
        for eid, v in ex.items():
            print(f"- {eid}  p{v['pdf_page']}  [{v['reason']}]  {v['caption'][:150]}")
        return
    if a.cmd == "include":
        prog = read_progress(a.slug)
        ex = prog.get("excluded", {})
        hits = [k for k, v in ex.items() if k == a.label or v.get("figure") == a.label]
        if not hits:
            raise SystemExit(f"{a.label} is not in the excluded list of {a.slug}")
        prog.setdefault("force_include", []).append(a.label)
        for k in hits:
            p = ex.pop(k)["pdf_page"]
            print(f"now run: python3 tools/extract.py {a.slug} --start {p} --end {p}")
        prog["excluded_count"] = len(ex)
        write_progress(a.slug, prog)
        return

    slug, entries, e = find(a.id)
    if a.cmd == "set":
        if a.caption is not None: e["caption"] = a.caption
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
