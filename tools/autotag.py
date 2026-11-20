#!/usr/bin/env python3
"""Add search tags derived from the book's own caption/context words (never invented).

  python3 tools/autotag.py [slug ...]        # all books when none given

Tags added (only when the words appear in the caption or the text about the figure):
  modality:  ct, mri, echo, angiography, radiograph, ultrasound, pet, fluoroscopy, intravascular-imaging,
             endoscopy, photograph, histology
  kind:      operative-technique (suture/incision/anastomosis/clamp/cannulation...), anatomy, specimen
Existing tags (including hand-written ones) are kept; running again is safe.
"""
import re
import sys

from common import all_slugs, read_catalog, write_catalog

RULES = {
    "ct": r"\b(CT|CTA|computed tomograph\w*|multidetector|MDCT)\b",
    "mri": r"\b(MRI|MR|CMR|magnetic resonance|MRA)\b",
    "echo": r"\b(echocardiogra\w*|TEE|TTE|transesophageal|transthoracic|Doppler|apical four|parasternal)\b",
    "angiography": r"\b(angiogra\w*|arteriogra\w*|venogra\w*|aortogra\w*|DSA|digital subtraction|catheteri[sz]ation)\b",
    "radiograph": r"\b(radiograph\w*|x-ray|chest film|CXR|plain film)\b",
    "ultrasound": r"\b(ultrasound|duplex|IVUS|sonograph\w*)\b",
    "pet": r"\b(PET|FDG|SPECT|scintigra\w*|nuclear)\b",
    "fluoroscopy": r"\b(fluorosc\w*)\b",
    "endoscopy": r"\b(bronchoscop\w*|thoracoscop\w*|endoscop\w*|pleuroscop\w*|mediastinoscop\w*|esophagoscop\w*)\b",
    "histology": r"\b(histolog\w*|photomicrograph\w*|H&E|hematoxylin|stain(?:ed|ing)?|immunohistochem\w*)\b",
    "photograph": r"\b(photograph\w*|intraoperative (?:view|photo)\w*|operative (?:view|photo)\w*|gross (?:photo|specimen))\b",
    "specimen": r"\b(specimen|autopsy|gross pathology)\b",
    "operative-technique": r"\b(suture\w*|incision\w*|anastomos\w*|clamp\w*|cannulat\w*|graft\w*|exposure|dissect\w*|resect\w*|repair|ligat\w*|stapl\w*|patch)\b",
    "anatomy": r"\b(anatom\w*|branches|course of|relations?)\b",
}
COMPILED = {k: re.compile(v, re.I if k not in ("ct", "mri", "pet") else 0) for k, v in RULES.items()}


def main():
    slugs = sys.argv[1:] or all_slugs()
    total = 0
    for slug in slugs:
        entries = read_catalog(slug)
        if not entries:
            continue
        for e in entries:
            text = (e.get("caption") or "") + " " + (e.get("context") or "")[:300]
            tags = list(e.get("tags") or [])
            for tag, rx in COMPILED.items():
                if tag not in tags and rx.search(text):
                    tags.append(tag)
                    total += 1
            e["tags"] = tags
        write_catalog(slug, entries)
    print(f"added {total} tags")


if __name__ == "__main__":
    main()
