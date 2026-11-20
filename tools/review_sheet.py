#!/usr/bin/env python3
"""Contact sheet for reviewing needs_review entries: each page is drawn with numbered RED boxes on
the candidate pictures and BLUE boxes on the legends, so the right picture can be picked by number.

  python3 tools/review_sheet.py <slug> [--offset N] [--count 8] [--out PATH]

Then crop with:  python3 tools/review.py cropgroups <id> 1,3     (union of picture boxes 1 and 3)
or drop it:      python3 tools/review.py drop <id> --reason "..."
"""
import argparse

import pymupdf

from common import CACHE_DIR, read_catalog
from extract import captions_on, page_visuals

ap = argparse.ArgumentParser()
ap.add_argument("slug")
ap.add_argument("--offset", type=int, default=0)
ap.add_argument("--count", type=int, default=8)
ap.add_argument("--out", default="/tmp/review_sheet.png")
ap.add_argument("--pdf")
ap.add_argument("--prev", action="store_true", help="show the page BEFORE each entry (figure printed before its legend)")
a = ap.parse_args()
slugs = a.slug.split(",")          # several books at once: slugA,slugB,...
docs = {sl: pymupdf.open(a.pdf if (a.pdf and len(slugs) == 1) else str(CACHE_DIR / sl / f"{sl}.pdf")) for sl in slugs}
rows = [e for sl in slugs for e in read_catalog(sl) if e["status"] == "needs_review"][a.offset:a.offset + a.count]
out = pymupdf.open()
cw, ch = 450, 640
page = out.new_page(width=cw * 4, height=ch * 2)
for k, e in enumerate(rows):
    pno = e["source"]["pdf_page"] - (1 if a.prev else 0)
    doc = docs[e["source"]["slug"]]
    src = doc[pno - 1]
    x, y = (k % 4) * cw, (k // 4) * ch
    box = pymupdf.Rect(x + 4, y + 22, x + cw - 4, y + ch - 4)
    sc = min(box.width / src.rect.width, box.height / src.rect.height)
    r = pymupdf.Rect(box.x0, box.y0, box.x0 + src.rect.width * sc, box.y0 + src.rect.height * sc)
    page.show_pdf_page(r, doc, pno - 1)
    page.insert_text((x + 6, y + 15), f"#{a.offset + k} {e['id'].split(':')[0][:10]}:{e['id'].split(':')[1]} p{pno}", fontsize=10, color=(0, 0, 0.6))
    tr = lambda q: pymupdf.Rect(r.x0 + q.x0 * sc, r.y0 + q.y0 * sc, r.x0 + q.x1 * sc, r.y0 + q.y1 * sc)
    for i, g in enumerate(page_visuals(src, tight=True)[0], 1):
        page.draw_rect(tr(g), color=(1, 0, 0), width=1.5)
        page.insert_text((tr(g).x0 + 3, tr(g).y0 + 14), str(i), fontsize=16, color=(1, 0, 0))
    for c in captions_on(src):
        page.draw_rect(tr(c["rect"]), color=(0, 0.3, 1), width=1)
        page.insert_text((tr(c["rect"]).x0, tr(c["rect"]).y0 - 2), c["label"], fontsize=8, color=(0, 0.3, 1))
page.get_pixmap(dpi=72).save(a.out)
for k, e in enumerate(rows):
    print(f"#{a.offset + k}  {e['id']}  p{e['source']['pdf_page']}  {e['caption'][:70]}")
print("wrote", a.out)
