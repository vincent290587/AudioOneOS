#!/usr/bin/env python3
"""Step 1: songs per genre in three bands of fame, with all their tags
(pool.json), and how much the genres share artists (similar.json).

    python3 pool.py              all genres
    python3 pool.py GENRE ...    adds these to pool.json"""
import json, sys, math
from collections import Counter, defaultdict
from collect_lib import gather, TAGS
pool, asked, answered = gather(sys.argv[1:] or TAGS)
if sys.argv[1:]: pool = [p for p in json.load(open("pool.json")) if p["g"] not in sys.argv[1:]] + pool
json.dump(pool, open("pool.json", "w"), ensure_ascii=False)
print(asked, answered, len(pool)); n = Counter(p["g"] for p in pool); print({t: n[t] for t in TAGS if n[t] < 200})
# likeness: the cosine between two genres' artists, by their votes
A = {}
for p in pool:
    if p["aid"]: A.setdefault(p["aid"], {t: max((n for l, i, n in v if l == "artist"), default=0) for t, v in p["tags"].items() if t in TAGS})
v = defaultdict(dict)
for a, w in A.items():
    s = math.sqrt(sum(x * x for x in w.values()))
    for t, x in w.items():
        if s: v[t][a] = x / s
size = {t: math.sqrt(sum(x * x for x in v[t].values())) for t in TAGS}
S = {a: {b: sum(x * v[b].get(k, 0) for k, x in v[a].items()) / (size[a] * size[b]) for b in TAGS if b != a} for a in TAGS}
json.dump(S, open("similar.json", "w"))
for t in sys.argv[1:] or TAGS: print(t, [(k, round(x, 2)) for k, x in sorted(S[t].items(), key=lambda z: -z[1])[:7]])
