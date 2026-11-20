#!/usr/bin/env python3
"""Extract every figure from a book PDF into images/ + catalog/, and record progress.

Usage:
  python3 tools/extract.py <slug> [--pdf PATH] [--start N] [--end N] [--pages-per-run N]

Without --start it resumes at progress/<slug>.json "next_page".
Without --end it runs --pages-per-run pages (default: to the end of the book).

How a figure is found (nothing is skipped silently):
  * every text block that STARTS with "Figure/FIG./Fig. <n.n>" is a caption;
  * images and vector drawings on the page are grouped and each group is
    attached to the closest caption (preferring the caption below it);
  * the union of a caption's groups is rendered to JPEG (handles multi-panel
    figures, vector art and masked images the same way);
  * a caption with no visual nearby -> the whole page is saved, status needs_review;
  * visuals on a page with no caption -> saved as "uncaptioned", status needs_review.
Existing catalog entries (and anything in progress "dropped") are never overwritten.
Out-of-scope figures (tools/scope.py: charts, tables, ECGs, excluded chapters) are not
saved but are logged in progress "excluded" with the reason.
"""
import argparse
import datetime as dt
import re
import sys

import pymupdf

from context import find_context
from scope import caption_exclusion, chapter_exclusion
from common import (IMAGES_DIR, ROOT, get_book, load_sources, norm_label, read_catalog,
                    read_progress, write_catalog, write_progress)

CAPTION_RE = re.compile(
    r"^[\s\u2022\u00b7\u25aa\u25a0\u00a0]*(?:FIGURE|Figure|FIG\.?|Fig\.?|PLATE|Plate)\s*([A-Z]?\d+[A-Za-z]?(?:\.\d+[A-Za-z]?|\s*[\-–—]\s*\d+[A-Za-z]?)*)\b")
MIN_SIDE = 40          # pt; smaller visuals are icons/bullets
MIN_AREA = 4000        # pt^2
SCAN_COVER = 0.85      # an image covering this much of the page = scanned page
DPI = 150
MAX_SIDE_PX = 1600
JPEG_Q = 80


CLIP_RE = re.compile(r"^[\s\u2022\u00b7\u00a0\u25a0]*Clip\s*(\d+)\b")
LEGEND_STYLE = {"clip": False}        # set by main() from the book's "legend_style" in sources.json


def clean(t):
    return re.sub(r"\s+", " ", t.replace("­", "")).strip()


def chapter_map(doc):
    """page -> "Chapter title" or "Chapter title — Section title" (from the PDF bookmarks)."""
    toc = [(lvl, clean(t), p) for lvl, t, p in doc.get_toc(simple=True) if lvl <= 2 and p > 0]
    marks = sorted(toc, key=lambda x: (x[2], x[0]))

    def lookup(pno):
        top = sub = None
        for lvl, t, p in marks:
            if p > pno:
                break
            if lvl == 1:
                top, sub = t, None
            else:
                sub = t
        if top and sub:
            return f"{top} — {sub}"
        return top or sub
    return lookup


def page_visuals(page, tight=False):
    area = page.rect.width * page.rect.height
    rects, scanned = [], False
    for info in page.get_image_info():
        r = pymupdf.Rect(info["bbox"]) & page.rect
        if r.is_empty:
            continue
        if r.width * r.height >= SCAN_COVER * area:
            scanned = True
            continue
        if min(r.width, r.height) >= MIN_SIDE and r.width * r.height >= MIN_AREA:
            rects.append(r)
    # vector art: ignore plain filled boxes (page/sidebar backgrounds) and rules,
    # cluster the remaining paths, keep clusters with enough strokes to be a drawing
    paths = []
    for d in page.get_drawings():
        r = pymupdf.Rect(d["rect"]) & page.rect
        items = d.get("items", [])
        if len(items) == 1 and items[0][0] == "re" and d.get("type") == "f":
            continue
        if r.is_empty or (r.width < 3 and r.height < 3) or r.width * r.height >= 0.6 * area:
            continue
        if (r.width < 3 or r.height < 3) and len(items) <= 2:   # a lone rule
            continue
        paths.append([r, len(items)])
    clusters = []
    for r, k in paths:
        r = pymupdf.Rect(r)
        merged = True
        while merged:
            merged = False
            for c in clusters:
                if (c[0] + ((-2, -2, 2, 2) if tight else (-12, -12, 12, 12))).intersects(r):
                    clusters.remove(c)
                    r |= c[0]
                    k += c[1]
                    merged = True
                    break
        clusters.append([r, k])
    for r, k in clusters:
        if k >= 8 and min(r.width, r.height) >= MIN_SIDE and r.width * r.height >= MIN_AREA:
            rects.append(r)
    # merge overlapping / touching rects into groups
    groups = []
    for r in rects:
        r = pymupdf.Rect(r)
        merged = True
        while merged:
            merged = False
            for g in groups:
                if (pymupdf.Rect(g) + ((0, 0, 0, 0) if tight else (-8, -8, 8, 8))).intersects(r):
                    groups.remove(g)
                    r |= g
                    merged = True
                    break
        groups.append(r)
    return groups, scanned


def panels_on(page):
    """Light-gray filled boxes (publisher 'figure boxes') that enclose a legend and its picture."""
    out = []
    area = page.rect.width * page.rect.height
    for d in page.get_drawings():
        fill = d.get("fill")
        items = d.get("items", [])
        if d.get("type") != "f" or not fill or len(items) != 1 or items[0][0] != "re":
            continue
        if min(fill) > 0.985 or max(fill) < 0.5:            # white page / dark
            continue
        r = pymupdf.Rect(d["rect"]) & page.rect
        if r.width * r.height > 6000 and r.width * r.height < 0.55 * area:
            out.append(r)
    merged = []                     # a figure box is often two stacked panels (picture, legend)
    for r in out:
        r = pymupdf.Rect(r)
        again = True
        while again:
            again = False
            for m in merged:
                if (m + (-3, -3, 3, 3)).intersects(r):
                    merged.remove(m)
                    r |= m
                    again = True
                    break
        merged.append(r)
    return [m for m in merged if m.width * m.height < 0.55 * area]


def captions_on(page):
    """Every legend on the page, found line by line (two legends can share one text block)."""
    caps = []
    for b in page.get_text("dict")["blocks"]:
        if b["type"] != 0:
            continue
        cur = None
        pend = None                                   # a lone "FIG." line joins the next line
        for ln in b["lines"]:
            txt = "".join(sp["text"] for sp in ln["spans"])
            if not txt.strip():
                continue
            if pend is not None:
                txt, ln = pend[0] + " " + txt, {"bbox": tuple(pymupdf.Rect(pend[1]["bbox"]) | pymupdf.Rect(ln["bbox"])),
                                                "spans": ln["spans"]}
                pend = None
            elif re.match(r"^\s*(?:FIGURE|Figure|FIG\.?|Fig\.?)\s*$", txt):
                pend = (txt, ln)
                continue
            m = CAPTION_RE.match(txt)
            if LEGEND_STYLE["clip"] and not m:
                mc = CLIP_RE.match(txt)
                if mc:                       # video-still books: "Clip 3  Proximal shunt anastomosis."
                    if cur:
                        caps.append(cur)
                    cur = {"label": "clip-" + mc.group(1), "text": txt, "rect": pymupdf.Rect(ln["bbox"])}
                    continue
            ok = False
            if m:
                rest = txt[m.end():].lstrip(" .:\u2002\u2009\u00a0–—-")
                # "Figure 3.16 outlines ..." / "Figure 78.6, 10 days ..." are body sentences
                upper = re.match(r"[\s\u2022\u00b7\u25aa\u25a0\u00a0]*(FIGURE|FIG|PLATE)", txt)
                ok = not ((rest[:1].islower() or (rest[:1] != "" and rest[:1] in ",;)")) and not upper)
                # mixed-case "Figure 13.4 . Although ..." (space before the period) is running text
                if ok and not upper and re.match(r"\s+\.", txt[m.end():]):
                    ok = False
                # legends that are not running text even though a lowercase word follows:
                #   "Fig 3.3: structures ...", "Fig. 1.5a,b", "Fig. 13.5 and 13.6 ..."
                tail = txt[m.end():]
                if not upper and (tail[:1] == ":" or tail[:1] in "\u2002\u2003"
                                  or re.match(r"[\u2013\u2014\-][a-z]\s*(?:$|[A-Z])", tail)
                                  or re.match(r",\s*[a-z](?:[,\u2013\-][a-z])*\s*(?:$|[A-Z])", tail)
                                  or re.match(r"\s*(?:and|&|to)\s+\d+[\.\-]\d+[a-z]?\s+[A-Z]", tail)):
                    ok = True
            if ok:
                if cur:
                    caps.append(cur)
                cur = {"label": norm_label(m.group(1)), "text": txt, "rect": pymupdf.Rect(ln["bbox"])}
            elif cur:
                cur["text"] += " " + txt
                cur["rect"] |= pymupdf.Rect(ln["bbox"])
        if cur:
            caps.append(cur)
    if LEGEND_STYLE["clip"]:
        blocks = [(pymupdf.Rect(b[:4]), clean(b[4])) for b in page.get_text("blocks") if b[6] == 0 and clean(b[4])]
        for c in caps:
            if not c["label"].startswith("clip-") or len(clean(c["text"])) > 12:
                continue
            r = c["rect"]
            near = [(abs(br.y0 - r.y0), t) for br, t in blocks
                    if t != clean(c["text"]) and not CLIP_RE.match(t) and br.x0 >= r.x0 - 60 and r.y0 - 4 <= br.y0 <= r.y1 + 45 and len(t) < 300]
            if near:
                c["text"] += " " + min(near)[1]
    for c in caps:
        c["text"] = clean(c["text"])
    return caps


def area_of(page):
    return page.rect.width * page.rect.height


def cost(g, c, panels=()):
    cr = c["rect"]
    if panels:
        inside = lambda r, p: (r & p).get_area() >= 0.6 * max(r.get_area(), 1)
        pc = [p for p in panels if inside(cr, p)]
        same = any(inside(g, p) for p in pc)
        if same:
            return -1000 + abs(g.y0 - cr.y1)
        if pc:                       # caption sits in a panel that does not hold this picture
            return 5000
    cr = c["rect"]
    overlap = min(g.x1, cr.x1) - max(g.x0, cr.x0)
    # legend beside its picture, starting at about the picture's top (two-column layouts)
    if overlap <= 0 and g.y0 - 40 <= cr.y0 <= g.y0 + 0.35 * g.height:
        return max(cr.x0 - g.x1, g.x0 - cr.x1, 0) + 30
    # captions sit under/over their own figure: penalise horizontal misalignment
    h = 0 if overlap > 0.3 * min(g.width, cr.width) else 120 + max(-overlap, 0)
    h += abs((g.x0 + g.x1) / 2 - (cr.x0 + cr.x1) / 2) * 0.2
    if cr.y0 >= g.y1 - 6:                       # caption below figure
        return cr.y0 - g.y1 + h
    if cr.y1 <= g.y0 + 6:                       # caption above figure
        return (g.y0 - cr.y1) + 150 + h
    hgap = max(cr.x0 - g.x1, g.x0 - cr.x1, 0)   # side caption
    return hgap + 60 + h


def render(page, clip, out):
    clip = (clip + (-4, -4, 4, 4)) & page.rect
    zoom = DPI / 72
    longest = max(clip.width, clip.height) * zoom
    if longest > MAX_SIDE_PX:
        zoom *= MAX_SIDE_PX / longest
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=clip, alpha=False)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(pix.tobytes(output="jpg", jpg_quality=JPEG_Q))
    return pix.width, pix.height


def nearby_text(page, rect, limit=300):
    best = []
    for b in page.get_text("blocks"):
        if b[6] == 0:
            r = pymupdf.Rect(b[:4])
            d = min(abs(r.y0 - rect.y1), abs(rect.y0 - r.y1))
            best.append((d, clean(b[4])))
    best.sort(key=lambda x: x[0])
    return (best[0][1][:limit]) if best else ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("slug")
    ap.add_argument("--pdf")
    ap.add_argument("--start", type=int)
    ap.add_argument("--end", type=int)
    ap.add_argument("--pages-per-run", type=int)
    ap.add_argument("--redo-review", action="store_true",
                    help="drop the needs_review entries of this book and re-extract just those pages with tighter grouping")
    a = ap.parse_args()

    book = get_book(a.slug)
    LEGEND_STYLE["clip"] = book.get("legend_style") == "clip"
    folder = load_sources()["drive_folder_id"]
    pdf = a.pdf
    if not pdf:
        from common import CACHE_DIR
        pdf = str(CACHE_DIR / a.slug / f"{a.slug}.pdf")
    doc = pymupdf.open(pdf)
    n = doc.page_count
    prog = read_progress(a.slug)
    prog["total_pages"] = n
    start = a.start or prog.get("next_page", 1)
    end = a.end or (min(n, start + a.pages_per_run - 1) if a.pages_per_run else n)
    end = min(end, n)
    if start > n and not a.redo_review:
        print(f"{a.slug}: all {n} pages already extracted.")
        return

    entries = {e["id"]: e for e in read_catalog(a.slug)}
    redo = a.redo_review
    pages_todo = None
    if redo:
        bad = [e for e in entries.values() if e["status"] == "needs_review"]
        pages_todo = set()
        for e in bad:
            pg = e["source"]["pdf_page"]
            pages_todo |= {pg - 1, pg, pg + 1}
            (ROOT / e["file"]).unlink(missing_ok=True)
            del entries[e["id"]]
        pages_todo = {q for q in pages_todo if 1 <= q <= n}
        start, end = 1, n
    dropped = set(prog.get("dropped", []))
    chapter = chapter_map(doc)
    added = 0
    src_base = {"book": book["title"], "edition": book.get("edition", ""), "slug": a.slug,
                "drive_folder_id": folder, "drive_files": [p["name"] for p in book["parts"]],
                "drive_file_ids": [p["id"] for p in book["parts"]]}

    excluded = prog.setdefault("excluded", {})
    force = set(prog.get("force_include", []))

    def add(eid, label, caption, rect, pno, status, reason, kind):
        nonlocal added
        if eid in entries or eid in dropped:
            return
        if label not in force and eid not in force:
            why = chapter_exclusion(book, chapter(pno)) or caption_exclusion(caption)
            if why:   # out of scope: logged, not saved
                excluded[eid] = {"figure": label, "pdf_page": pno, "reason": why,
                                 "caption": (caption or "")[:200]}
                return
        fname = eid.split(":", 1)[1] + ".jpg"
        rel = f"images/{a.slug}/{fname}"
        page = doc[pno - 1]
        w, h = render(page, rect, ROOT / rel)
        e = {"id": eid, "file": rel, "kind": kind, "figure": label, "caption": caption,
             "tags": [], "chapter": chapter(pno),
             "source": dict(src_base, pdf_page=pno, printed_page=page.get_label() or None,
                            citation=f"{book['title']}{', ' + book['edition'] + ' ed.' if book.get('edition') else ''}"
                                     f"{', Figure ' + label if label else ''}, PDF page {pno}"),
             "context": find_context(doc, pno, label), "width": w, "height": h, "status": status}
        if reason:
            e["review_reason"] = reason
        entries[eid] = e
        added += 1

    def is_banner(g):   # wide, short strips with no caption are chapter banners / headers
        return g.width / max(g.height, 1) > 4 and g.height < 100

    def analyse(pno):
        page = doc[pno - 1]
        caps = captions_on(page)
        for c in caps:   # legend that runs onto the next page
            if not re.search(r"[.)\]]$", c["text"]) and pno < n:
                nb = [b for b in doc[pno].get_text("blocks") if b[6] == 0 and clean(b[4])]
                if nb and clean(nb[0][4])[:1].islower():
                    c["text"] += " " + clean(nb[0][4])
        groups, scanned = page_visuals(page)
        if len(caps) > 1 and len(groups) < len(caps) and redo:
            groups, scanned = page_visuals(page, tight=True)       # neighbouring figures were merged
        assigned = {i: [] for i in range(len(caps))}
        loose = []
        body = [pymupdf.Rect(b[:4]) for b in page.get_text("blocks")
                if b[6] == 0 and len(clean(b[4])) > 40 and not CAPTION_RE.match(b[4])]

        def blocked(g, c):
            """body text between a figure and a caption means they don't belong together"""
            cr = c["rect"]
            top, bot = (cr.y1, g.y0) if cr.y1 <= g.y0 + 6 else (g.y1, cr.y0)
            return any(r.height > 34 and r.y0 >= top - 2 and r.y1 <= bot + 2 and r.x0 < max(g.x1, cr.x1)
                       and r.x1 > min(g.x0, cr.x0) for r in body)

        panels = panels_on(page)
        for g in groups:
            ok = [k for k in range(len(caps)) if not blocked(g, caps[k])]
            if ok:
                i = min(ok, key=lambda k: cost(g, caps[k], panels))
                if cost(g, caps[i], panels) >= 5000:     # its legend is on another page
                    loose.append(g)
                else:
                    assigned[i].append(g)
            elif not is_banner(g):
                loose.append(g)
        # overlapping picture boxes (white backgrounds) merged into one blob: pair legends with the
        # individual image objects instead (legend lies inside / just below its own image)
        if len(caps) >= 2 and any(not v for v in assigned.values()):
            imgs = []
            for inf in page.get_image_info():
                r = pymupdf.Rect(inf["bbox"]) & page.rect
                if min(r.width, r.height) >= 60 and r.width * r.height < SCAN_COVER * area_of(page):
                    imgs.append(r)
            if len(imgs) >= len(caps):
                alt = {i: [] for i in range(len(caps))}
                ok_all = True
                for i, c in enumerate(caps):
                    cy = c["rect"].y0
                    cand = [r for r in imgs if r.y0 - 6 <= cy <= r.y1 + 14 and r.x0 - 20 <= c["rect"].x0 <= r.x1 + 20]
                    if not cand:
                        ok_all = False
                        break
                    alt[i] = [min(cand, key=lambda r: r.y1)]
                if ok_all and len({id(v[0]) for v in alt.values()}) == len(caps):
                    assigned = alt
                    loose = []
        # stacked pictures with side legends: as many pictures as legends -> pair them top to bottom
        if len(caps) >= 2 and len(groups) == len(caps) and any(not v for v in assigned.values()):
            order_g = sorted(groups, key=lambda r: (round(r.y0 / 12), r.x0))
            order_c = sorted(range(len(caps)), key=lambda k: (round(caps[k]["rect"].y0 / 12), caps[k]["rect"].x0))
            assigned = {i: [] for i in range(len(caps))}
            loose = []
            for g, k in zip(order_g, order_c):
                assigned[k].append(g)
        return {"pno": pno, "caps": caps, "assigned": assigned, "loose": loose, "scanned": scanned,
                "ngroups": len(groups)}

    def steal_from(prev):
        """A figure printed at the bottom of the previous page, caption at the top of this one."""
        if prev is None:
            return None
        if prev["loose"]:
            return prev["pno"], prev["loose"].pop(0)
        best = None
        for i, gs in prev["assigned"].items():
            cr = prev["caps"][i]["rect"]
            below = [g for g in gs if g.y0 >= cr.y1 - 6]   # sits under its "own" caption
            if below and len(gs) > 1:
                g = max(below, key=lambda r: r.y1)
                if best is None or g.y1 > best[1].y1:
                    best = (i, g)
        if best:
            prev["assigned"][best[0]].remove(best[1])
            return prev["pno"], best[1]
        return None

    def emit(info):
        pno, seen = info["pno"], {}
        for i, c in enumerate(info["caps"]):
            label = c["label"]
            seen[label] = seen.get(label, 0) + 1
            eid = f"{a.slug}:fig-{label}"
            if seen[label] > 1 or any(x["figure"] == label and x["source"]["pdf_page"] != pno
                                      for x in entries.values() if x["id"].startswith(eid)):
                eid = f"{eid}-p{pno}"
            gs = info["assigned"][i]
            if c.get("stolen"):
                spno, rect = c["stolen"]
                add(eid, label, c["text"], rect, spno, "auto", None, "figure")
            elif gs:
                rect = pymupdf.Rect(gs[0])
                for g in gs[1:]:
                    rect |= g
                add(eid, label, c["text"], rect, pno, "auto", None, "figure")
            else:
                if info["ngroups"] == 0 and not info["scanned"]:
                    # legend with no picture anywhere on the page (e.g. online-only figures): nothing to save
                    excluded[eid] = {"figure": label, "pdf_page": pno, "reason": "legend without picture (not in PDF)",
                                     "caption": c["text"][:200]}
                    continue
                why = "scanned page: whole page saved, crop it" if info["scanned"] else \
                      "no image found near caption (figure may be on previous/next page): whole page saved"
                add(eid, label, c["text"], doc[pno - 1].rect, pno, "needs_review", why, "figure")
        for j, g in enumerate(info["loose"], 1):
            # no caption anywhere near: covers, logos, scanned tables, decoration. Logged, not saved.
            eid = f"{a.slug}:p{pno:04d}-u{j}"
            if eid not in force:
                excluded[eid] = {"figure": None, "pdf_page": pno, "reason": "no caption",
                                 "caption": nearby_text(doc[pno - 1], g)[:200]}

    prev = None
    for pno in range(start, end + 1):
        if pages_todo is not None and pno not in pages_todo:
            continue
        cur = analyse(pno)
        if prev and prev["pno"] != pno - 1:        # not adjacent: nothing to share between pages
            emit(prev)
            prev = None
        for i, c in enumerate(cur["caps"]):
            if not cur["assigned"][i]:
                got = steal_from(prev)
                if got:
                    c["stolen"] = got
        if prev:
            # legend above its picture, picture continues at the top of this page
            H = doc[pno - 1].rect.height
            for i, c in enumerate(prev["caps"]):
                if not prev["assigned"][i] and not c.get("stolen"):
                    tops = [g for g in cur["loose"] if g.y0 < 0.25 * H]
                    if tops:
                        g = min(tops, key=lambda r: r.y0)
                        cur["loose"].remove(g)
                        c["stolen"] = (pno, g)
            emit(prev)
        prev = cur
        if pno % 50 == 0:
            print(f"  page {pno}/{n}  (+{added})", file=sys.stderr)
    if prev:
        emit(prev)

    write_catalog(a.slug, list(entries.values()))
    allv = list(entries.values())
    prog.update({
        "next_page": prog.get("next_page", 1) if redo else end + 1,
        "status": prog["status"] if redo else ("extracted" if end >= n else "in_progress"),
        "images_cataloged": len(allv),
        "needs_review": sum(1 for e in allv if e["status"] == "needs_review"),
        "excluded_count": len(excluded),
        "figures_expected": len({e["figure"] for e in allv if e["figure"]}),
    })
    prog.setdefault("sessions", []).append({
        "date": dt.date.today().isoformat(), "pages": [start, end], "added": added})
    write_progress(a.slug, prog)
    print(f"{a.slug}: pages {start}-{end} of {n} done, +{added} images, "
          f"{prog['needs_review']} need review, next_page={prog['next_page']}")


if __name__ == "__main__":
    main()
