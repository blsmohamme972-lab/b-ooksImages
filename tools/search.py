#!/usr/bin/env python3
"""Find images in the library.

Usage:
  python3 tools/search.py <words...> [--book SLUG] [--limit N] [--json] [--status reviewed] [--tag ct --tag echo]

Ranking: BM25 over caption (x3), tags (x3), the book's own text about the figure
("context", x1), chapter/section (x1) and book title (x0.5). Words are normalised
(annulus = annuli, valves = valve) and abbreviations/synonyms are expanded
(MI -> myocardial infarction, TEE -> transesophageal, CABG -> coronary bypass ...).
Prints id, file path, caption and citation, so a hit can be used directly.
Look at the top hits (Read the image files) before choosing one.

Examples:
  python3 tools/search.py coarctation CT
  python3 tools/search.py "aortic valve" --book khonsari-safeguards
  python3 tools/search.py 54.23                      # figure number
"""
import argparse
import json
import math
import re
from collections import Counter

from common import all_slugs, read_catalog

# abbreviation / synonym groups: any word in a group also matches the others
SYN = [
    "mi myocardial infarction", "tee transesophageal", "tte transthoracic", "cabg coronary bypass",
    "asd atrial septal defect", "vsd ventricular septal defect", "pda patent ductus arteriosus",
    "tof tetralogy fallot", "avr aortic valve replacement", "mvr mitral valve replacement",
    "lv left ventricle ventricular", "rv right ventricle ventricular", "la left atrium atrial",
    "ra right atrium atrial", "pa pulmonary artery", "svc superior vena cava", "ivc inferior vena cava",
    "lad left anterior descending", "rca right coronary artery", "ct computed tomography",
    "mri magnetic resonance", "cmr magnetic resonance", "ecmo extracorporeal membrane oxygenation",
    "cpb cardiopulmonary bypass bypass", "aaa abdominal aortic aneurysm", "tavr tavi transcatheter aortic",
    "tevar endovascular thoracic aorta", "evar endovascular aortic aneurysm", "pfo patent foramen ovale",
    "hlhs hypoplastic left heart", "avsd atrioventricular septal defect canal", "tga transposition great arteries",
    "echo echocardiography echocardiogram", "xray radiograph x-ray chest", "angio angiogram angiography",
    "stenosis narrowing stenotic", "regurgitation insufficiency incompetence", "aneurysm dilation ectasia",
    "dissection dissecting", "sternotomy median sternotomy", "thoracotomy thoracic incision",
    "groin femoral inguinal", "bubble agitated saline contrast", "stepwise step technique",
    "suture stitch", "cannula cannulation", "graft conduit", "esophagus oesophagus esophageal", "tumor tumour mass",
]
_SYN = {}
for g in SYN:
    ws = g.split()
    for w in ws:
        _SYN.setdefault(w, set()).update(x for x in ws if x != w)

STOP = set("the of and in a an to for with on at by from is are was be as or this that these those its it "
           "view showing shows shown demonstrates image images figure fig".split())


def stem(w):
    if len(w) <= 3:
        return w
    for suf, rep in (("ies", "y"), ("ices", "ix"), ("ii", "ius"), ("ae", "a")):
        if w.endswith(suf) and len(w) > len(suf) + 2:
            return w[: -len(suf)] + rep
    if w.endswith("i") and len(w) > 4:          # annuli -> annulus
        return w[:-1] + "us"
    if w.endswith("ing") and len(w) > 5:
        return w[:-3]
    if w.endswith("ed") and len(w) > 4:
        return w[:-2]
    if w.endswith("es") and len(w) > 4 and w[-3] in "sxz" or w.endswith(("ches", "shes")):
        return w[:-2]
    if w.endswith("s") and not w.endswith(("ss", "us", "is")):
        return w[:-1]
    return w


def tokens(text):
    out = []
    for w in re.findall(r"[a-z0-9]+(?:[.\-][0-9]+)?|[a-z]+", (text or "").lower()):
        if w in STOP:
            continue
        out.append(stem(w))
    return out


FIELDS = (("caption", 3.0), ("tags", 3.0), ("context", 1.0), ("chapter", 1.0))


def doc_terms(e):
    c = Counter()
    for f, wt in FIELDS:
        v = e.get(f)
        v = " ".join(v) if isinstance(v, list) else v
        for t in tokens(v):
            c[t] += wt
    for t in tokens(e["source"].get("book", "")):
        c[t] += 0.5
    for t in tokens(e.get("figure") or ""):
        c[t] += 3.0
    return c


_INDEX = None


def _catalog_key():
    from common import CATALOG_DIR
    return tuple(sorted((f.name, f.stat().st_mtime_ns, f.stat().st_size) for f in CATALOG_DIR.glob("*.jsonl")))


def load_index():
    """Inverted index over every catalog entry, cached on disk (rebuilt only when a catalog file changes)."""
    global _INDEX
    if _INDEX is not None:
        return _INDEX
    import os
    import pickle
    from pathlib import Path
    cache = Path(os.environ.get("BOOKS_INDEX_CACHE", Path.home() / ".cache" / "b-ooks-index.pkl"))
    key = _catalog_key()
    if cache.exists():
        try:
            data = pickle.loads(cache.read_bytes())
            if data["key"] == key:
                _INDEX = data
                return _INDEX
        except Exception:
            pass
    entries, post, lens = [], {}, []
    for slug in all_slugs():
        for e in read_catalog(slug):
            c = doc_terms(e)
            i = len(entries)
            entries.append(e)
            lens.append(sum(c.values()))
            for t, f in c.items():
                post.setdefault(t, []).append((i, f))
    _INDEX = {"key": key, "entries": entries, "post": post, "lens": lens, "df": {t: len(v) for t, v in post.items()}}
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_bytes(pickle.dumps(_INDEX))
    except Exception:
        pass
    return _INDEX


def search(words, slugs=None, limit=20, status=None, tags=None):
    ix = load_index()
    entries, post, lens, df = ix["entries"], ix["post"], ix["lens"], ix["df"]
    n = len(entries) or 1
    avg = (sum(lens) / n) or 1
    q = []   # list of (word, {alternative stems})
    for w in tokens(" ".join(words)):
        alts = {w}
        for x in _SYN.get(w, ()):
            alts.update(tokens(x))
        q.append((w, alts))
    k1, b = 1.4, 0.6
    allow = set(slugs) if slugs else None
    per_doc = {}      # doc index -> {query position: best score}
    for qi, (w, alts) in enumerate(q):
        for a in alts:
            idf = math.log(1 + (n - df.get(a, 0) + 0.5) / (df.get(a, 0) + 0.5))
            for i, f in post.get(a, ()):
                s = idf * f * (k1 + 1) / (f + k1 * (1 - b + b * lens[i] / avg))
                s *= 1.0 if a == w else 0.7
                d = per_doc.setdefault(i, {})
                if s > d.get(qi, 0.0):
                    d[qi] = s
    res = []
    for i, d in per_doc.items():
        e = entries[i]
        if allow and e["source"]["slug"] not in allow:
            continue
        if status and e["status"] != status:
            continue
        if tags and not (set(tags) & set(e.get("tags") or [])):
            continue
        hit = len(d)
        res.append((sum(d.values()) * (0.5 + 0.5 * hit / max(len(q), 1)), hit, e))
    res.sort(key=lambda r: -r[0])
    return res[:limit], len(q)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("words", nargs="+")
    ap.add_argument("--book")
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--status")
    ap.add_argument("--tag", action="append", help="keep only images with this tag (repeatable), e.g. --tag ct --tag echo")
    a = ap.parse_args()
    res, nq = search(a.words, [a.book] if a.book else None, a.limit, a.status, a.tag)
    if a.json:
        print(json.dumps([e for _, _, e in res], ensure_ascii=False, indent=1))
        return
    print(f"{len(res)} result(s)\n")
    for score, hit, e in res:
        print(f"[{score:5.1f}, {hit}/{nq} words] {e['id']}  ({e['status']})")
        print(f"   file:    {e['file']}")
        print(f"   caption: {e['caption'][:300]}")
        if e.get("context"):
            print(f"   text:    {e['context'][:200]}")
        print(f"   source:  {e['source']['citation']}\n")


if __name__ == "__main__":
    main()
