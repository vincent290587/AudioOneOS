#!/usr/bin/env python3
"""index.html from page.html, songs.json and the box's last songs."""
import json, os, re, sys, urllib.request as u
BOX = "http://192.168.1.33"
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
h = open("page.html").read().replace("/*SONGS*/[]", js(songs)).replace("/*RECENT*/[]", js(rec))
# python3 build.py [FESTIVALS.txt OUT_FOLDER]: another list of festivals, without touching index.html
FEST, OUT = (sys.argv[1], sys.argv[2] + "/") if len(sys.argv) > 2 else ("festivals.txt", "")
S = json.load(open("similar.json")); L = json.load(open("layout.json"))
kin = {t: [k for k, v in sorted(S[t].items(), key=lambda z: -z[1])[:4] if v > .03] for t in S}
mid = lambda a: "m-" + (re.sub(r"[\W_]+", "-", a.lower()).strip("-") or a.encode().hex())
mine = json.load(open("mine.json"))["placed"] if os.path.exists("mine.json") else []
h = h.replace("MINE = /*MINE*/[]", "MINE = " + js([{"id": mid(m["a"]), **{k: m[k] for k in ("a", "n", "g", "sure", "t", "uri", "img")}} for m in mine]))
h = h.replace('/*LAYOUT*/{"alt":[],"g":{}}', js(L)).replace("/*KIN*/{}", js(kin))
# the towns for the box: which songs each can play (towns.json, out of git)
sys.path.insert(0, "box"); sys.dont_write_bytecode = True
from songs import key as artist
key = lambda s: artist(s.split(",")[0])
liked = {}
for x in json.load(open("liked.json")) if os.path.exists("liked.json") else []:
    liked.setdefault(key(x["a"][0]), []).append({"t": x["t"], "uri": x["uri"], "img": x["img"]})
towns = {s["id"]: {"k": key(s["a"]), "a": s["a"], "t": s["t"], "uri": "", "img": f"covers/{s['c']}.jpg", "liked": liked.get(key(s["a"]), [])} for s in songs}
towns.update({mid(m["a"]): {"k": key(m["a"]), "own": True, "a": m["a"], "t": m["t"], "uri": m["uri"], "img": m["img"], "liked": liked[key(m["a"])]} for m in mine})
# festival islands: "# Name Year", then the artists, one per line or between semicolons
fests, known = [], {}
for t in towns.values():
    if t["k"] not in known or t["liked"] and not known[t["k"]]["liked"]: known[t["k"]] = t
for line in open(FEST, encoding="utf-8") if os.path.exists(FEST) else []:
    line = line.strip()
    if line.startswith("#"): fests.append({"name": line.lstrip("# "), "towns": []}); continue
    for a in filter(None, (x.strip() for x in line.split(";"))):
        if not fests: sys.exit(f"{FEST}: the first line must be a festival, '# Name Year'")
        f, k = fests[-1], key(a); i = "f-" + artist(f["name"]) + "-" + artist(a)
        if i in towns: continue
        o = known.get(k, {})
        towns[i] = {"k": k, "own": True, "a": o.get("a", a), "t": o.get("t", ""), "uri": o.get("uri", ""), "img": o.get("img", ""), "liked": liked.get(k, [])}
        f["towns"].append({"id": i, "a": towns[i]["a"], "t": towns[i]["t"], "img": towns[i]["img"], "mine": k in liked})
h = h.replace("/*FESTIVALS*/[]", js(fests))
open(OUT + "index.html", "w").write(h)
json.dump(towns, open(OUT + "towns.json", "w"), ensure_ascii=False)
for f in fests: print(f["name"] + ":", len(f["towns"]), "artists,", sum(t["mine"] for t in f["towns"]), "of yours,", sum(not t["t"] for t in f["towns"]), "new to the map")
print(len(songs), "songs,", len(mine), "artists of yours,", len(rec), "recent")
