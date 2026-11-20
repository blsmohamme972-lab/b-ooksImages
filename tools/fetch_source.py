#!/usr/bin/env python3
"""Download a book from Google Drive and rebuild the full PDF.

Usage: python3 tools/fetch_source.py <slug>

Parts (.part-aa, .part-ab, ...) are raw byte chunks of ONE pdf, so they are
downloaded in order, size-checked, and concatenated. The result is cached in
$BOOKS_CACHE (default ~/.cache/b-ooks-sources) and never committed.
Prints the path of the rebuilt PDF.
"""
import subprocess
import sys

from common import CACHE_DIR, get_book

URL = "https://drive.usercontent.google.com/download?id={id}&export=download&confirm=t"


def download(part, dest):
    if dest.exists() and dest.stat().st_size == part["size"]:
        return
    for attempt in range(4):
        r = subprocess.run(["curl", "-sSL", "--retry", "3", "-o", str(dest), URL.format(id=part["id"])])
        if r.returncode == 0 and dest.exists() and dest.stat().st_size == part["size"]:
            return
        print(f"retry {attempt + 1} for {part['name']}", file=sys.stderr)
    got = dest.stat().st_size if dest.exists() else 0
    raise SystemExit(f"FAILED {part['name']}: got {got} bytes, expected {part['size']}. "
                     "If Drive returned an HTML page the file may not be link-shared; "
                     "fall back to the Google Drive MCP download tool.")


def main(slug):
    book = get_book(slug)
    d = CACHE_DIR / slug
    d.mkdir(parents=True, exist_ok=True)
    pdf = d / f"{slug}.pdf"
    total = sum(p["size"] for p in book["parts"])
    if pdf.exists() and pdf.stat().st_size == total:
        print(pdf)
        return
    paths = []
    for part in sorted(book["parts"], key=lambda p: p["name"]):
        dest = d / part["name"]
        print(f"downloading {part['name']} ...", file=sys.stderr)
        download(part, dest)
        paths.append(dest)
    with open(pdf, "wb") as out:
        for p in paths:
            with open(p, "rb") as f:
                while chunk := f.read(1 << 22):
                    out.write(chunk)
    for p in paths:
        if p != pdf:
            p.unlink()
    assert pdf.stat().st_size == total
    print(pdf)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
