#!/usr/bin/env python3
"""Who can come along on a voyage: crew.json, for the box.

    python3 crew.py            asks only what it doesn't know yet
    python3 crew.py 4          first looks for more people, four rounds (more.json); some minutes
    python3 crew.py 4 dub ...  only in these countries

Everybody of the pool (pool.py) and of those rounds who is an artist by themselves, with the genres
their listeners give them and a few songs whose Spotify address is known, so that
charting a voyage never searches. Nothing about the listener is in it: the box
leaves out who is on the map, liked or heard."""
import json, os, re, sys, urllib.parse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, "box"); sys.dont_write_bytecode = True
from collect_lib import gather, get, LB, TAGS
from songs import key, title, ODD
import uris
FAMOUS, HIDDEN = 60000, 20000        # listeners on ListenBrainz
SONGS, LEAST = 8, .34      # songs kept per artist; a genre counts from this share of their first genre's votes
BANDS = ["known", "between", "deep"]
band = lambda users: "known" if users >= FAMOUS else "between" if users >= HIDDEN else "deep"


def names(ids):
    """id -> [the artist's own name, how many listen to them]: a credit like "A feat. B" isn't a name"""
    r = get(LB + "/metadata/artist/?" + urllib.parse.urlencode({"artist_mbids": ",".join(ids), "inc": "tag"})); n = get(LB + "/popularity/artist", {"artist_mbids": ids})
    try: r, n = json.loads(r or b""), json.loads(n or b"")
    except ValueError: return {}        # no answer, or half of one: the next run asks again
    users = {x["artist_mbid"]: x.get("total_user_count") or 0 for x in n}
    return {x["artist_mbid"]: [x["name"], users.get(x["artist_mbid"], 0)] for x in r}


def main():
    load = lambda f, d: json.load(open(f)) if os.path.exists(f) else d
    P, M = load("pool.json", []), load("more.json", [])
    for _ in range(int(sys.argv[1]) if sys.argv[1:] else 0):
        M += gather(sys.argv[2:] or TAGS, {p["id"] for p in P + M})[0]; print(len(M), "songs more", flush=True)
        json.dump(M, open("more.json", "w"), ensure_ascii=False)
    P = [p for p in P + M if p["aid"] and p["a"] not in ("Various Artists", "[unknown]")]
    N = load("names.json", {}); todo = sorted({p["aid"] for p in P} - set(N)); parts = [todo[i:i + 40] for i in range(0, len(todo), 40)]
    with ThreadPoolExecutor(2) as ex:
        for r in ex.map(names, parts): N.update(r)
    json.dump(N, open("names.json", "w"), ensure_ascii=False)
    if len(N) < .9 * len({p["aid"] for p in P}): sys.exit("ListenBrainz doesn't answer: the crew is as it was, try again later")
    P = [p for p in P if key(N.get(p["aid"], [""])[0]) == key(p["a"])]; n = Counter(); few = []
    for p in sorted(P, key=lambda p: (bool(ODD.search(p["t"])), BANDS.index(p["b"]))):      # no more songs than are kept
        n[p["aid"]] += 1
        if n[p["aid"]] <= SONGS + 2: few.append(p)
    have = json.load(open("uris.json")) if os.path.exists("uris.json") else {}
    print(uris.fill(have, [(p["a"], p["al"] or "", p["t"], p["id"]) for p in few]), "songs asked", flush=True)
    # nobody knows these by their recording: three songs each by name, once
    got = {p["aid"] for p in few if have.get(uris.ident(p["a"], p["t"]))}; F = "asked.json"; asked = set(load(F, [])); n, miss = Counter(), []
    for p in few:
        n[p["aid"]] += 1
        if p["aid"] not in got | asked and n[p["aid"]] <= 3: miss.append((p["a"], p["al"] or "", p["t"], None))
    for x in miss: have.pop(uris.ident(x[0], x[2]), None)
    print(uris.fill(have, miss), "again by name;", sum(bool(have.get(uris.ident(a, t))) for a, _, t, _ in miss), "found", flush=True)
    json.dump(sorted(asked | {p["aid"] for p in few} - got), open(F, "w"))
    by = defaultdict(list)
    for p in P: by[p["aid"]].append(p)
    out, G = {}, set(TAGS)
    for aid, l in by.items():
        v = Counter()
        for p in l:
            for g, x in p["tags"].items():
                if g in G: v[g] = max([v[g]] + [n for lvl, _, n in x if lvl == "artist"])
        most = max(v.values(), default=0)
        w = {g: round(n / most, 2) for g, n in v.items() if most and n / most >= LEAST}
        got = {}
        for p in sorted(l, key=lambda p: (bool(ODD.search(p["t"])), BANDS.index(p["b"]))):
            u = have.get(uris.ident(p["a"], p["t"]))
            if u: got.setdefault(title(p["t"]), [p["t"], u, "%s/%s" % (p["r"], p["c"]) if p.get("r") and p.get("c") else "", p["g"]])
        if w and got:
            out[key(l[0]["a"])] = {"a": N[aid][0], "mb": aid, "b": band(N[aid][1]), "g": w, "s": list(got.values())[:SONGS]}
    S, L = json.load(open("similar.json")), json.load(open("layout.json"))["g"]
    touch = lambda a, z: ((a[0] - z[0]) ** 2 + (a[1] - z[1]) ** 2) ** .5 < 1.02       # as in build.py
    ways = {t: {k: round(S[t].get(k, 0), 3) for k in L if k != t and touch(L[t], L[k])} for t in L}
    json.dump({"ways": ways, "crew": out}, open("crew.json", "w"), ensure_ascii=False, separators=(",", ":"))
    n = Counter(g for a in out.values() for g in a["g"]); print(len(out), "artists;", Counter(a["b"] for a in out.values())); print("fewest:", n.most_common()[:-9:-1])
    print("borders without a bridge:", [(a, z) for a in ways for z in ways[a] if a < z and not any(a in x["g"] and z in x["g"] for x in out.values())])


if __name__ == "__main__": main()
