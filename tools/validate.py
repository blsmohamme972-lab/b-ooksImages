#!/usr/bin/env python3
"""Check the whole library is consistent. Runs in CI; a PR only auto-merges if this passes.

Checks:
  * every catalog entry has id, file, caption, and a source (book + pdf_page + drive ids);
  * every catalog file exists on disk, and every image on disk is in the catalog;
  * ids are unique;
  * progress/<slug>.json matches the catalog (counts) and the book exists in sources.json;
  * no downloaded source PDFs were committed.
"""
import sys

from common import IMAGES_DIR, ROOT, all_slugs, read_catalog, read_progress, catalog_path

errors = []
slugs = set(all_slugs())
seen_ids = set()
cataloged_files = set()

for p in sorted((ROOT / "catalog").glob("*.jsonl")):
    slug = p.stem
    if slug not in slugs:
        errors.append(f"{p.name}: book not in sources/sources.json")
        continue
    entries = read_catalog(slug)
    for e in entries:
        eid = e.get("id", "?")
        if eid in seen_ids:
            errors.append(f"{eid}: duplicate id")
        seen_ids.add(eid)
        if not str(eid).startswith(slug + ":"):
            errors.append(f"{eid}: id must start with '{slug}:'")
        if not (e.get("caption") or "").strip():
            errors.append(f"{eid}: empty caption")
        src = e.get("source") or {}
        for k in ("book", "pdf_page", "drive_file_ids", "citation"):
            if not src.get(k):
                errors.append(f"{eid}: source.{k} missing")
        f = e.get("file", "")
        if not (ROOT / f).is_file():
            errors.append(f"{eid}: file missing: {f}")
        cataloged_files.add(f)
        if e.get("status") not in ("auto", "needs_review", "reviewed"):
            errors.append(f"{eid}: bad status {e.get('status')}")
    prog = read_progress(slug)
    if prog["status"] != "not_started":
        if prog.get("images_cataloged") != len(entries):
            errors.append(f"progress/{slug}.json images_cataloged={prog.get('images_cataloged')} "
                          f"but catalog has {len(entries)} (run tools/status.py --fix)")

for img in IMAGES_DIR.rglob("*"):
    if img.is_file() and img.name != ".gitkeep":
        rel = img.relative_to(ROOT).as_posix()
        if rel not in cataloged_files:
            errors.append(f"{rel}: image not in any catalog")

for bad in list(ROOT.rglob("*.pdf")) + list(ROOT.rglob("*.part-a?")):
    if ".git" not in bad.parts:
        errors.append(f"{bad.relative_to(ROOT)}: source files must not be committed")

if errors:
    print(f"{len(errors)} problem(s):")
    for e in errors[:200]:
        print("  -", e)
    sys.exit(1)
print(f"OK: {len(seen_ids)} images, {len(list((ROOT / 'catalog').glob('*.jsonl')))} books cataloged")
