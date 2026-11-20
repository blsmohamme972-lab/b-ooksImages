#!/usr/bin/env python3
"""Find images in the library.

Usage:
  python3 tools/search.py <words...> [--book SLUG] [--limit N] [--json]

Ranks every catalog entry by how many of the words appear in its caption,
Arabic caption, tags, chapter and figure number (all words must match unless
none do; then partial matches are shown). Prints id, file path, caption and
citation, so the result can be used directly.

Examples:
  python3 tools/search.py coarctation CT
  python3 tools/search.py "aortic valve" --book khonsari-safeguards
  python3 tools/search.py 54.23
"""
import argparse
import json
import re

from common import all_slugs, read_catalog


def haystack(e):
    parts = [e.get("caption", ""), e.get("caption_ar", ""), " ".join(e.get("tags", [])),
             e.get("chapter") or "", e.get("figure") or "", e["source"].get("book", "")]
    return " ".join(parts).lower()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("words", nargs="+")
    ap.add_argument("--book")
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    terms = [t.lower() for w in a.words for t in re.split(r"\s+", w) if t]
    results = []
    for slug in ([a.book] if a.book else all_slugs()):
        for e in read_catalog(slug):
            h = haystack(e)
            score = sum(1 for t in terms if t in h)
            if score:
                results.append((score, e))
    results.sort(key=lambda x: (-x[0], x[1]["id"]))
    full = [r for r in results if r[0] == len(terms)]
    shown = (full or results)[: a.limit]
    if a.json:
        print(json.dumps([e for _, e in shown], ensure_ascii=False, indent=1))
        return
    print(f"{len(full)} full match(es), {len(results)} partial; showing {len(shown)}\n")
    for score, e in shown:
        print(f"[{score}/{len(terms)}] {e['id']}  ({e['status']})")
        print(f"   file:    {e['file']}")
        print(f"   caption: {e['caption'][:300]}")
        if e.get("caption_ar"):
            print(f"   عربي:    {e['caption_ar'][:300]}")
        print(f"   source:  {e['source']['citation']}\n")


if __name__ == "__main__":
    main()
