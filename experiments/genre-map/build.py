#!/usr/bin/env python3
"""index.html from page.html, songs.json and the box's last songs."""
import json, os, re, urllib.request as u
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
    if x.get("art") and not os.path.exists(p):
        try: open(p, "wb").write(u.urlopen(BOX + x["art"], timeout=10).read())
        except OSError: p = ""
    rec.append({"t": x["title"], "a": x["artist"], "g": g, "img": p})
js = lambda v: json.dumps(v, ensure_ascii=False).replace("</", "<\\/")
songs = [{k: s[k] for k in ("g", "b", "t", "a", "al", "y", "c")} for s in json.load(open("songs.json"))]
h = open("page.html").read().replace("/*SONGS*/[]", js(songs)).replace("/*RECENT*/[]", js(rec))
S = json.load(open("similar.json")); L = json.load(open("layout.json"))
kin = {t: [k for k, v in sorted(S[t].items(), key=lambda z: -z[1])[:4] if v > .03] for t in S}
mine = json.load(open("mine.json"))["placed"] if os.path.exists("mine.json") else []
h = h.replace("MINE = /*MINE*/[]", "MINE = " + js([{k: m[k] for k in ("a", "n", "g", "sure", "t", "uri", "img")} for m in mine]))
h = h.replace('/*LAYOUT*/{"alt":[],"g":{}}', js(L)).replace("/*KIN*/{}", js(kin))
open("index.html", "w").write(h); print(len(songs), "songs,", len(mine), "artists of yours,", len(rec), "recent")
