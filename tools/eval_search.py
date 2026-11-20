#!/usr/bin/env python3
"""Measure search quality against tests/golden_queries.json.

  python3 tools/eval_search.py [--verbose]

Prints, for every query, the rank of the first expected image (or MISSING) and the
overall hit rate in the top 1 / 5 / 10. Run it after changing search.py, tags or
context extraction; the numbers should not drop. Exit code 1 if top-10 recall < 0.8.
"""
import json
import sys

from common import ROOT
from search import search

data = json.loads((ROOT / "tests" / "golden_queries.json").read_text(encoding="utf-8"))
ranks = []
for item in data["queries"]:
    res, _ = search(item["q"].split(), limit=10)
    ids = [e["id"] for _, _, e in res]
    r = next((i + 1 for i, x in enumerate(ids) if x in item["expect"]), None)
    ranks.append(r)
    if r is None or r > 3 or "--verbose" in sys.argv:
        print(f"{'MISSING' if r is None else f'rank {r}':8} {item['q']}")
n = len(ranks)
top = lambda k: sum(1 for r in ranks if r and r <= k)
print(f"\ntop1 {top(1)}/{n}   top5 {top(5)}/{n}   top10 {top(10)}/{n}")
sys.exit(0 if top(10) / n >= 0.8 else 1)
