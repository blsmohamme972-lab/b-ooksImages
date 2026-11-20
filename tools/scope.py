"""What belongs in the library.

Scope: cardiac, thoracic and vascular surgery, and the imaging (CT, MRI, echo,
angiography, X-ray, nuclear) of those fields. Kept: operative drawings, surgical
anatomy, intra-operative photos, pathology specimens, imaging, devices.
Excluded: statistical charts (survival curves, bar/line graphs, plots), tables,
flowcharts/algorithms, ECG strips, and decorative images.

Two filters:
  1. per-book chapter scope in sources/sources.json:
       "include_chapters": [regex, ...]  only chapters matching one of these
       "exclude_chapters": [regex, ...]  chapters matching any of these are skipped
     (matched case-insensitively against the TOC chapter title)
  2. caption rules below.

Everything excluded is still LOGGED in progress/<slug>.json "excluded" (label, page,
reason, caption), so nothing disappears silently and audit.py counts it as handled.
A wrong exclusion is undone with:  python3 tools/review.py include <slug> <figure-label>
"""
import re

CHART = re.compile(
    r"kaplan|actuarial|survival (curve|analysis|plot|estimate)|freedom from|cumulative (incidence|hazard|risk)"
    r"|hazard (function|ratio)|nomogram|forest plot|scatter ?plot|bar (graph|chart)|histogram|box ?plot"
    r"|\bgraph\b|\bplot(s|ted)?\b|regression|risk[- ]adjusted|time[- ]related|parametric"
    r"|percent(age)? of patients|number of patients|proportion of patients|incidence of|trends? in"
    r"|\bodds\b|confidence (interval|limits)|\bp\s*[<=>]\s*0?\.\d"
    r"|algorithm|flow ?chart|decision tree|management (strategy|pathway)|treatment pathway",
    re.I)
TABLE = re.compile(r"^\s*(table|box)\b", re.I)
ECG = re.compile(r"\b(electrocardiogram|ecg|ekg)\b|\blead[s]? (i|ii|iii|v\d)\b", re.I)
# imaging words keep a figure even if a chart word also appears (e.g. "plot of the Doppler signal")
IMAGING = re.compile(r"\b(ct|mri|mr|echocardiogra\w*|tee|tte|angiogra\w*|radiograph\w*|x-ray|fluoroscop\w*"
                     r"|ultrasound|doppler|scan|pet|spect|aortogra\w*|venogra\w*|photograph\w*|specimen"
                     r"|operative|intraoperative|incision|suture|anastomos\w*|cannula\w*|exposure)\b", re.I)


def caption_exclusion(caption):
    """Return a reason string if the figure is out of scope, else None."""
    c = caption or ""
    if TABLE.match(c):
        return "table"
    if IMAGING.search(c):
        return None
    if CHART.search(c):
        return "statistical chart / algorithm"
    if ECG.search(c):
        return "ECG tracing"
    return None


def chapter_exclusion(book, chapter):
    ch = chapter or ""
    inc = book.get("include_chapters")
    if inc and not any(re.search(p, ch, re.I) for p in inc):
        return "chapter out of scope"
    if any(re.search(p, ch, re.I) for p in book.get("exclude_chapters", [])):
        return "chapter out of scope"
    return None
