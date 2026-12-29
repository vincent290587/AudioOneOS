#!/usr/bin/env python3
"""index.html from page.html, songs.json and the box's last songs."""
import json, os, re, sys, urllib.request as u
BOX = "http://audioone.local"
# where the recent songs lie, by hand: {"title": "genre"}. Listening history,
# so places.json stays out of git
PLACE = json.load(open("places.json")) if os.path.exists("places.json") else {}
norm = lambda s: re.sub(r"[\W_]+", "", s.lower())
home = {norm(x["a"]): x["g"] for x in json.load(open("songs.json"))}
if os.path.exists("mine.json"): home.update({norm(x["a"]): x["g"] for x in json.load(open("mine.json"))["placed"]})
rec = []
for x in json.loads(u.urlopen(BOX + "/api/recent", timeout=10).read()):
    g = PLACE.get(x["title"]) or next((home[norm(a)] for a in [x["artist"], *x["artist"].split(",")] if norm(a) in home), None)
    if not g: continue
    p = "covers/recent-%s.jpg" % re.sub(r"\W", "", x["id"])
    art = x.get("art") or ""
    if art.startswith("https://"): p = art          # Spotify's own address
    elif art and not os.path.exists(p):
        try: pic = u.urlopen(BOX + art, timeout=10).read()
        except OSError: pic = b""
        if pic: open(p, "wb").write(pic)
        else: p = ""
    elif not art: p = ""
    rec.append({"t": x["title"], "a": x["artist"], "g": g, "img": p})
js = lambda v: json.dumps(v, ensure_ascii=False).replace("</", "<\\/")
songs = [{"id": "s%d" % i, **{k: s[k] for k in ("g", "b", "t", "a", "al", "y", "c")}} for i, s in enumerate(json.load(open("songs.json")))]
h = open("page.html").read().replace("/*RECENT*/[]", js(rec))
# python3 build.py [FESTIVALS.txt OUT_FOLDER]: another list of festivals, without touching index.html
FEST, OUT = (sys.argv[1], sys.argv[2] + "/") if len(sys.argv) > 2 else ("festivals.txt", "")
S = json.load(open("similar.json")); L = json.load(open("layout.json"))
# the countries that touch, and how related they are
near = lambda a, z: ((a[0] - z[0]) ** 2 + (a[1] - z[1]) ** 2) ** .5 < 1.02
doors = {t: [[k, round(.03 + S[t].get(k, 0), 3)] for k in L["g"] if k != t and near(L["g"][t], L["g"][k])] for t in L["g"]}
# how near your taste somebody is, 0 to 1
TASTE = json.load(open("taste.json"))["near"] if os.path.exists("taste.json") else {}
most = max((v[0] for v in TASTE.values()), default=1)
like = lambda k: round((TASTE.get(k, (0,))[0] / most) ** .5, 2)
mid = lambda a: "m-" + (re.sub(r"[\W_]+", "-", a.lower()).strip("-") or a.encode().hex())
mine = json.load(open("mine.json"))["placed"] if os.path.exists("mine.json") else []
h = h.replace("MINE = /*MINE*/[]", "MINE = " + js([{"id": mid(m["a"]), **{k: m[k] for k in ("a", "n", "g", "sure", "t", "uri", "img")}} for m in mine]))
h = h.replace('/*LAYOUT*/{"alt":[],"g":{}}', js(L)).replace("/*DOORS*/{}", js(doors))
# the towns for the box: which songs each can play (towns.json, out of git)
sys.path.insert(0, "box"); sys.dont_write_bytecode = True
from songs import key as artist
key = lambda s: artist(s.split(",")[0])
liked = {}
for x in json.load(open("liked.json")) if os.path.exists("liked.json") else []:
    liked.setdefault(key(x["a"][0]), []).append({"t": x["t"], "uri": x["uri"], "img": x["img"]})
aid = {"s%d" % i: s["aid"] for i, s in enumerate(json.load(open("songs.json")))}
mb = json.load(open("mine_tags.json")) if os.path.exists("mine_tags.json") else {}
# Spotify's addresses, so that the box needn't search (uris.py)
URI = {k: "spotify:track:" + v for k, v in (json.load(open("uris.json")) if os.path.exists("uris.json") else {}).items() if v}
from songs import title
uri = lambda a, t: URI.get(artist(a) + "/" + title(t), "")
pool = {}
more = [p for f in ("pool.json", "more.json") if os.path.exists(f) for p in json.load(open(f))]
more = [(p["a"], p["t"], "%s/%s" % (p["r"], p["c"]) if p.get("r") and p.get("c") else "") for p in more]
if os.path.exists("tops.json"): more = [(x["a"], s[0], s[3]) for x in json.load(open("tops.json")).values() for s in x["s"]] + more
for a, t, c in more if URI else []:
    if x := uri(a, t): pool.setdefault(key(a), {}).setdefault(title(t), {"t": t, "uri": x, "img": f"https://coverartarchive.org/release/{c}-250.jpg" if c else ""})
def known_song(s):
    """The map's song, or if it has no address another of the artist that has."""
    x = uri(s["a"], s["t"]); o = next(iter(pool.get(key(s["a"]), {}).values()), None)
    return (s["t"], x) if x or not o else (o["t"], o["uri"])
towns = {s["id"]: {"k": key(s["a"]), "a": s["a"], "t": known_song(s)[0], "uri": known_song(s)[1], "img": f"covers/{s['c']}.jpg", "g": s["g"], "mb": aid[s["id"]], "liked": liked.get(key(s["a"]), [])} for s in songs}
towns.update({mid(m["a"]): {"k": key(m["a"]), "own": True, "a": m["a"], "t": m["t"], "uri": m["uri"], "img": m["img"], "g": m["g"], "mb": (mb.get(m["a"]) or {}).get("mbid"), "liked": liked[key(m["a"])]} for m in mine})
# festivals: see festivals.py for how the list is written
fests, known = [], {}
for t in towns.values():
    if t["k"] not in known or t["liked"] and not known[t["k"]]["liked"]: known[t["k"]] = t
nights = json.load(open("setlists.json")) if os.path.exists("setlists.json") else {}
from festivals import wanted
for name, y, l, _ in wanted(FEST):
    f = next((f for f in fests if f["name"] == name), None)
    if not f: fests.append(f := {"name": name, "years": []})
    if y.endswith("?"): f["years"].append({"y": y[:-1], "towns": [], "coming": 150}); continue
    ts = []
    for a in l:
        k = key(a); i = "f-" + artist(name) + y + "-" + artist(a)
        if i in towns: continue
        o = known.get(k, {})
        towns[i] = {"k": k, "own": True, "a": o.get("a", a), "t": o.get("t", ""), "uri": o.get("uri", ""), "img": o.get("img", ""), "liked": liked.get(k, [])}
        if n := nights.get(name, {}).get(y, {}).get(artist(a)): towns[i]["night"] = n
        ts.append({"id": i, "a": towns[i]["a"], "t": towns[i]["t"], "img": towns[i]["img"], "mine": k in liked, "n": len(liked.get(k, [])), "home": k in known, "f": like(k)})
    f["years"].append({"y": y, "towns": sorted(ts, key=lambda t: (-t["n"], not t["home"]))})
h = h.replace("/*SONGS*/[]", js([{**s, "f": like(key(s["a"]))} for s in songs])).replace("/*FESTIVALS*/[]", js(fests))
open(OUT + "index.html", "w").write(h)
json.dump([{"festival": f["name"], "year": y["y"]} for f in fests for y in f["years"] if y.get("coming")], open(OUT + "coming.json", "w"))
for t in towns.values():         # others by the artist, and the concert's songs with their addresses
    if l := [x for x in pool.get(t["k"], {}).values() if x["t"] != t["t"]][:12]: t["more"] = l
    if t.get("night"): t["uris"] = {n: u for n in t["night"] if (u := uri(t["a"], n))}
json.dump(towns, open(OUT + "towns.json", "w"), ensure_ascii=False)
for f in fests:
    for y in f["years"]: print(f["name"], y["y"] + ":", len(y["towns"]), "artists,", sum(t["mine"] for t in y["towns"]), "of yours,", sum(not t["home"] for t in y["towns"]), "new to the map")
