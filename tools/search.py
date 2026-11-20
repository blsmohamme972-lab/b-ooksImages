#!/usr/bin/env python3
"""Find images in the library.

Usage:
  python3 tools/search.py <words...> [--book SLUG] [--limit N] [--json] [--status reviewed]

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


def build(slugs):
    docs = []
    for s in slugs:
        for e in read_catalog(s):
            docs.append((e, doc_terms(e)))
    return docs


def search(words, slugs=None, limit=20, status=None):
    docs = build(slugs or all_slugs())
    if status:
        docs = [d for d in docs if d[0]["status"] == status]
    n = len(docs) or 1
    df = Counter()
    for _, c in docs:
        df.update(c.keys())
    avg = sum(sum(c.values()) for _, c in docs) / n or 1
    q = []   # list of (weight, [alternative stems])
    for w in tokens(" ".join(words)):
        alts = {w}
        for x in _SYN.get(w, ()):
            alts.update(tokens(x))
        q.append((w, alts))
    k1, b = 1.4, 0.6
    res = []
    for e, c in docs:
        ln = sum(c.values())
        score, hit = 0.0, 0
        for w, alts in q:
            best = 0.0
            for a in alts:
                f = c.get(a, 0)
                if f:
                    idf = math.log(1 + (n - df[a] + 0.5) / (df[a] + 0.5))
                    s = idf * f * (k1 + 1) / (f + k1 * (1 - b + b * ln / avg))
                    best = max(best, s * (1.0 if a == w else 0.7))
            if best:
                hit += 1
            score += best
        if hit:
            res.append((score * (0.5 + 0.5 * hit / max(len(q), 1)), hit, e))
    res.sort(key=lambda r: -r[0])
    return res[:limit], len(q)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("words", nargs="+")
    ap.add_argument("--book")
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--status")
    a = ap.parse_args()
    res, nq = search(a.words, [a.book] if a.book else None, a.limit, a.status)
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
