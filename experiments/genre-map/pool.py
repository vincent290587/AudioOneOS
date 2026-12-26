#!/usr/bin/env python3
"""Step 1: songs per genre in three bands of fame, with all their tags
(pool.json), and how much the genres share artists (similar.json).

    python3 pool.py              all genres
    python3 pool.py GENRE ...    adds these to pool.json"""
import json, sys, time, math, urllib.request, urllib.parse, urllib.error
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from collect_lib import get, LB, TAGS, BANDS
def radio(a):
    tag, (band, lo, hi) = a
    r = json.loads(get(LB + "/lb-radio/tags?" + urllib.parse.urlencode({"tag": tag, "pop_begin": lo, "pop_end": hi, "count": 100})) or b"[]")
    return tag, band, r
with ThreadPoolExecutor(4) as ex: res = list(ex.map(radio, [(t, b) for t in (sys.argv[1:] or TAGS) for b in BANDS]))
ids = sorted({x["recording_mbid"] for _, _, r in res for x in r})
def metas(part): return json.loads(get(LB + "/metadata/recording/", {"recording_mbids": part, "inc": "artist release tag"}) or b"{}")
meta = {}
with ThreadPoolExecutor(3) as ex:
    for m in ex.map(metas, [ids[i:i+250] for i in range(0, len(ids), 250)]): meta.update(m)
def ranks(m):
    """genre -> (level, rank) from the song's own, its album's and its artist's tags"""
    out = {}
    for lvl in ("recording", "release_group", "artist"):
        c = Counter()
        for t in (m.get("tag") or {}).get(lvl) or []: c[t["tag"].lower()] = max(c[t["tag"].lower()], t.get("count") or 0)
        for i, (t, n) in enumerate(c.most_common()):
            if n > 0: out.setdefault(t, []).append((lvl, i, n))
    return out
pool = []
for tag, band, r in res:
    for x in r:
        m = meta.get(x["recording_mbid"]); rel = (m or {}).get("release") or {}
        if m: pool.append({"g": tag, "b": band, "id": x["recording_mbid"], "t": m["recording"]["name"], "a": m["artist"]["name"], "aid": (m["artist"].get("artists") or [{}])[0].get("artist_mbid"), "al": rel.get("name", ""), "y": rel.get("year"), "c": rel.get("caa_id"), "r": rel.get("caa_release_mbid") or rel.get("mbid"), "tags": ranks(m)})
if sys.argv[1:]: pool = [p for p in json.load(open("pool.json")) if p["g"] not in sys.argv[1:]] + pool
json.dump(pool, open("pool.json", "w"), ensure_ascii=False)
print(len(ids), len(meta), len(pool)); n = Counter(p["g"] for p in pool); print({t: n[t] for t in TAGS if n[t] < 200})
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
