#!/usr/bin/env python3
"""Step 3: nine clean songs per genre and band. songs.json, then covers/.

    python3 choose.py --covers           all anew
    python3 choose.py --keep --covers    keeps songs.json: fills the genres it
                                         lacks, moves the songs of dropped ones"""
import json, os, re, sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from collect_lib import get, TAGS, BANDS
P = json.load(open("pool.json")); ODD = re.compile(r"\b(take \d|remix|mix|medley|live|demo|instrumental|karaoke|session|interlude|intro|edit|version|reprise|rehearsal|bonus|commentary)\b", re.I)
G = set(TAGS)
def fit(p):
    """How sure the song is of its genre, None: not enough."""
    t = {k: {l: (i, n) for l, i, n in v} for k, v in p["tags"].items()}; me = t.get(p["g"], {})
    def place(lvl):  # its rank among the map's genres only, and its votes against the leader's
        l = sorted(((v[lvl][1], k) for k, v in t.items() if lvl in v and k in G), reverse=True)
        if not l: return None
        if lvl not in me: return (99, 0)
        return (sum(1 for n, k in l if n > me[lvl][1]), me[lvl][1] / l[0][0])
    rec, alb, art = place("recording"), place("release_group"), place("artist"); s = 0
    if art and art[1] < .34: return None            # hardly the artist's genre
    if alb and alb[0] == 99 and not (rec and rec[0] < 2): return None
    for x, w in ((rec, 3), (alb, 2), (art, 3)):
        if x and x[0] < 99: s += w * x[1] / (1 + x[0] * .5)
    return s if s > 1.4 else None
C = defaultdict(list); seen = set()
for p in P:
    if not p["c"] or not p["aid"] or p["a"] == "Various Artists" or (p["g"], p["id"]) in seen: continue
    seen.add((p["g"], p["id"])); f = fit(p)
    if f: C[p["g"], p["b"]].append((f - (2.5 if ODD.search(p["t"]) else 0), p))
out, uses = [], Counter(); names = {}; todo = TAGS
if "--keep" in sys.argv:
    out = json.load(open("songs.json")); have = {x["g"] for x in out}; todo = [g for g in TAGS if g not in have]
    pool = {(p["aid"], p["t"]): p for p in P}
    for x in list(out):
        if x["g"] not in G:     # to the genre that fits it next best
            t = pool[x["aid"], x["t"]]["tags"]; v = Counter()
            for k, l in t.items():
                if k in G: v[k] = sum({"recording": 3, "release_group": 2, "artist": 1}[a] * n for a, i, n in l)
            old = x["g"]; x["g"] = v.most_common(1)[0][0] if v else "indie rock"; print(old, "->", x["g"], ":", x["a"])
    for x in out: names[x["aid"], x["t"].lower()] = 1
for b in ("known", "between", "deep"):
    for g in sorted(todo, key=lambda g: len(C[g, b])):
        mine = {x["aid"] for x in out if x["g"] == g}; n = 0
        for again in (False, True):     # an artist once per genre, if there are enough
            for f, p in sorted(C[g, b], key=lambda z: -z[0]):
                if n == 9: break
                key = (p["aid"], p["t"].lower())
                if key in names or uses[p["aid"]] > 3 or (p["aid"] in mine and not again): continue
                names[key] = 1; mine.add(p["aid"]); uses[p["aid"]] += 1; n += 1; out.append({**{k: p[k] for k in ("g", "b", "t", "a", "aid", "al", "y", "c", "r")}, "fit": round(f, 2)})
print(len(P), "in the pool,", sum(map(len, C.values())), "clean,", len(out), "chosen"); n = Counter((x["g"], x["b"]) for x in out); print("short:", [(g, b[0], n[g, b[0]]) for g in TAGS for b in BANDS if n[g, b[0]] < 7])
for g in todo[:8]: print(g, "|", "; ".join(f"{x['a']} – {x['t']}" for x in out if x["g"] == g and x["b"] != "deep")[:620])
json.dump(out, open("songs.json", "w"), ensure_ascii=False, indent=0)
if "--covers" in sys.argv:
    def cover(s):
        p = f"covers/{s['c']}.jpg"
        if not os.path.exists(p):
            d = get(f"https://coverartarchive.org/release/{s['r']}/{s['c']}-250.jpg", tries=2)
            if not d: return None
            open(p, "wb").write(d)
        return s
    with ThreadPoolExecutor(8) as ex: ok = [s for s in ex.map(cover, out) if s]
    json.dump(ok, open("songs.json", "w"), ensure_ascii=False, indent=0); print(len(ok), "with covers")
