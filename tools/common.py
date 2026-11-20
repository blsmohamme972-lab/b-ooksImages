"""Shared paths and helpers for the image library tools."""
import json
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCES = ROOT / "sources" / "sources.json"
CATALOG_DIR = ROOT / "catalog"
IMAGES_DIR = ROOT / "images"
PROGRESS_DIR = ROOT / "progress"
# Downloaded PDFs live outside the repo (never commit them).
CACHE_DIR = Path(os.environ.get("BOOKS_CACHE", str(Path.home() / ".cache" / "b-ooks-sources")))


def load_sources():
    return json.loads(SOURCES.read_text(encoding="utf-8"))


def get_book(slug):
    for b in load_sources()["books"]:
        if b["slug"] == slug:
            return b
    raise SystemExit(f"unknown book slug: {slug}. See sources/sources.json")


def catalog_path(slug):
    return CATALOG_DIR / f"{slug}.jsonl"


def progress_path(slug):
    return PROGRESS_DIR / f"{slug}.json"


def read_catalog(slug):
    p = catalog_path(slug)
    if not p.exists():
        return []
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]


def write_catalog(slug, entries):
    CATALOG_DIR.mkdir(exist_ok=True)
    entries = sorted(entries, key=lambda e: (e["source"]["pdf_page"], e["id"]))
    with open(catalog_path(slug), "w", encoding="utf-8") as f:
        for e in entries:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")


def read_progress(slug):
    p = progress_path(slug)
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {"book": slug, "status": "not_started", "total_pages": None,
            "next_page": 1, "figures_expected": 0, "images_cataloged": 0,
            "needs_review": 0, "sessions": []}


def write_progress(slug, prog):
    PROGRESS_DIR.mkdir(exist_ok=True)
    progress_path(slug).write_text(json.dumps(prog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def all_slugs():
    return [b["slug"] for b in load_sources()["books"]]


def norm_label(s):
    """'54.23' / '54-23' / '3–1' -> '54.23' style label usable in file names."""
    return re.sub(r"[^0-9A-Za-z]+", ".", s).strip(".")
