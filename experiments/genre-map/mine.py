#!/usr/bin/env python3
"""Puts the artists of liked.json on the map: mine.json (out of git).

    python3 mine.py look     finds the artists' tags at MusicBrainz (sends their names)
    python3 mine.py like     asks ListenBrainz who is listened to alongside the rest
    python3 mine.py place    gives every artist a genre of the map

An artist's genre comes from its own tags. Tags that aren't genres of the
map ("psychedelic rock") count for the map's genres they go along with
among the 13,500 songs of pool.json."""
import json, math, os, re, sys, time, unicodedata, urllib.error, urllib.parse, urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from collect_lib import get, LB, TAGS, UA
def norm(s):
    s = re.sub("[\u2010-\u2015]", "-", s.replace("&", " and "))
    return re.sub(r"[^\w]+", " ", unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower().strip() or s.lower()).strip()
MB = "https://musicbrainz.org/ws/2/artist?"
def look():
    """Many artists per question, one question at a time: MusicBrainz is a
    shared service, often busy."""
    L = json.load(open("liked.json")); old = json.load(open("mine_tags.json")) if os.path.exists("mine_tags.json") else {}
    names = sorted({s["a"][0] for s in L} - set(old)); end = time.time() + 95; n = busy = 0
    for i in range(0, len(names), 12):
        part = names[i:i+12]; q = " OR ".join('artist:"%s"' % re.sub(r'(["\\\\])', r"\\\1", a) for a in part)
        while time.time() < end:
            try:
                with urllib.request.urlopen(urllib.request.Request(MB + urllib.parse.urlencode({"query": q, "limit": 100, "fmt": "json"}), headers=UA), timeout=30) as f: r = json.loads(f.read())
                break
            except urllib.error.HTTPError as e:
                if e.code != 503: raise
                busy += 1; time.sleep(max(2, int(e.headers.get("Retry-After") or 2)))
        else: break
        best = {}
        for x in r.get("artists", []):
            for k in {norm(x["name"])} | {norm(a["name"]) for a in x.get("aliases") or []}:
                t = {g["name"].lower(): g["count"] for g in x.get("tags") or [] if g["count"] > 0}
                if k not in best or sum(t.values()) > sum(best[k]["tags"].values()): best[k] = {"mbid": x["id"], "tags": t}
        for a in part:
            if norm(a) in best: old[a] = best[norm(a)]; n += 1
            elif len(r.get("artists", [])) < 100: old[a] = {"mbid": None, "tags": {}}
        time.sleep(1.3)
    json.dump(old, open("mine_tags.json", "w"), ensure_ascii=False)
    print(len(names), "to find,", n, "found now, busy", busy, "times;", len(old), "done,", sum(bool(v["tags"]) for v in old.values()), "with tags,", sum(bool(v["mbid"]) for v in old.values()), "known")
def learn():
    """What each tag says about the map's genres, from pool.json's artists."""
    art = {}
    for p in json.load(open("pool.json")):
        if p["aid"] and p["aid"] not in art:
            t = {k: n for k, v in p["tags"].items() for l, i, n in v if l == "artist"}
            if t: art[p["aid"]] = (norm(p["a"]), t)
    co, seen = defaultdict(Counter), Counter()
    for _, t in art.values():
        g = {k: n for k, n in t.items() if k in TAGS}; s = sum(g.values())
        if not s: continue
        for k in t:
            seen[k] += 1
            for x, n in g.items(): co[k][x] += n / s
    base = Counter(); [base.update({x: n for x, n in c.items()}) for c in co.values()]; tot = sum(base.values())
    say = {k: {x: (n / seen[k]) * min(3, (n / sum(c.values())) / (base[x] / tot)) for x, n in c.items() if n / seen[k] > .08} for k, c in co.items() if seen[k] >= 4}
    return say, {n: t for n, t in art.values()}
ALIAS = {"electronica": {"downtempo": .4, "indietronica": .4}, "electronic": {"indietronica": .25, "downtempo": .2}, "indie": {"indie rock": .6, "indie pop": .3}, "alternative": {"alternative rock": .8}, "rock": {"alternative rock": .15}, "hip-hop": {"hip hop": 1}, "synthpop": {"synth-pop": 1}, "rnb": {"soul": .7}, "r&b": {"soul": .7}, "contemporary r&b": {"soul": .7}, "chanson française": {"chanson": 1}, "neo-psychedelia": {"psychedelic rock": 1.3}, "psychedelic": {"psychedelic rock": .8}, "psychedelic pop": {"psychedelic rock": .7}, "garage rock revival": {"garage rock": 1.2}, "math rock": {"indie rock": .5, "post-rock": .4}, "electropop": {"synth-pop": .6, "indietronica": .4}}
def scores(tags, say):
    s = Counter(); m = max(tags.values(), default=1)
    for t, n in tags.items():
        w = (n / m) ** .5
        if t in TAGS: s[t] += 2 * w
        for x, v in (ALIAS.get(t) or say.get(t, {}) if t not in TAGS else {}).items(): s[x] += w * v
    # the broad genres only win when nothing more precise is there
    for g, w in (("pop", .6), ("indie rock", .62), ("alternative rock", .72), ("ambient", .8), ("folk", .85)): s[g] *= w
    return +s
def like():
    """For artists without tags: who is listened to alongside them."""
    T = json.load(open("mine_tags.json")); say, _ = learn(); old = json.load(open("mine_like.json")) if os.path.exists("mine_like.json") else {}
    ids = [v["mbid"] for v in T.values() if v["mbid"] and v["mbid"] not in old and sum(scores(v["tags"], say).values()) < .5]
    home = {}
    for p in json.load(open("pool.json")):
        if p["aid"] and p["aid"] not in home:
            t = scores({k: n for k, v in p["tags"].items() for l, i, n in v if l == "artist"}, say)
            if t: home[p["aid"]] = t.most_common(1)[0][0]
    for v in T.values():
        t = scores(v["tags"], say)
        if v["mbid"] and t: home.setdefault(v["mbid"], t.most_common(1)[0][0])
    U = "https://labs.api.listenbrainz.org/similar-artists/json?" ; A = "session_based_days_7500_session_300_contribution_5_threshold_10_limit_100_filter_True_skip_30"
    def one(i): return i, json.loads(get(U + urllib.parse.urlencode({"artist_mbids": i, "algorithm": A}), tries=3) or b"null")
    with ThreadPoolExecutor(3) as ex:
        for i, r in ex.map(one, ids):
            if r is None: continue
            c = Counter()
            for x in r:
                if x["artist_mbid"] in home: c[home[x["artist_mbid"]]] += x["score"]
            for g, w in (("pop", .6), ("indie rock", .7), ("alternative rock", .7)): c[g] *= w
            n = sum(c.values()); old[i] = {g: round(v / n, 2) for g, v in c.most_common(3) if v} if n else {}
    json.dump(old, open("mine_like.json", "w")); print(len(ids), "asked,", sum(bool(v) for v in old.values()), "with kin")
def place():
    K = json.load(open("mine_like.json")) if os.path.exists("mine_like.json") else {}
    L = json.load(open("liked.json")); T = json.load(open("mine_tags.json")); say, known = learn(); by = defaultdict(list)
    for s in L: by[s["a"][0]].append(s)
    out, lost = [], []
    for a, songs in by.items():
        tags = Counter(known.get(norm(a), {})); tags.update((T.get(a) or {}).get("tags") or {}); s = scores(tags, say); top = s.most_common(3); how = "tags"
        if not top or top[0][1] < .3: top = [(g, v) for g, v in K.get((T.get(a) or {}).get("mbid"), {}).items() if g in TAGS]; how = "kin"
        if not top or top[0][1] < (.3 if how == "tags" else .2): lost.append(a); continue
        x = songs[0]; out.append({"a": a, "how": how, "n": len(songs), "g": top[0][0], "sure": round(top[0][1], 2), "alt": [t for t, v in top[1:] if v > .5 * top[0][1]], "t": x["t"], "al": x["al"], "y": x["y"], "uri": x["uri"], "img": x["img"]})
    json.dump({"placed": out, "lost": lost}, open("mine.json", "w"), ensure_ascii=False, indent=0)
    c = Counter(x["g"] for x in out); print(len(out), "placed,", len(lost), "without a genre;", c.most_common())
    free = Counter(t for a in by for t in ((T.get(a) or {}).get("tags") or {}) if t not in TAGS); print("tags that aren't on the map:", free.most_common(45))
    for g, _ in c.most_common(14): print(g, "|", ", ".join(x["a"] for x in sorted(out, key=lambda x: (-x["n"], -x["sure"])) if x["g"] == g)[:330])
if __name__ == "__main__":
    if sys.argv[1:] == ["look"]: look()
    elif sys.argv[1:] == ["like"]: like()
    elif sys.argv[1:] == ["place"]: place()
    else: sys.exit(__doc__)
