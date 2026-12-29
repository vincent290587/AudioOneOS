#!/usr/bin/env python3
"""Songs for the map's artists who have few with a known Spotify address: tops.json.

    python3 tops.py [MINUTES]     asks only what it doesn't know yet, for so long at most
                                  (15); run it again until nothing is left

For each their most played songs, from ListenBrainz, and then those songs'
addresses (uris.py), so that the box needn't search. One request at a time. It needs a
(free) ListenBrainz account's user token in ~/listenbrainz.token: they ask for it since
scrapers overran them. When they are busy it rests, and goes on (collect_lib.py)."""
import json, os, sys, time, urllib.error
sys.path.insert(0, "box"); sys.dont_write_bytecode = True
from collect_lib import LB, Later, fetch
from songs import key, title, ODD
import uris
from living import Web
FEW, SONGS = 6, 15       # artists with fewer known songs than this; how many to ask for
TOKEN = open(os.path.expanduser("~/listenbrainz.token")).read().strip() if os.path.exists(os.path.expanduser("~/listenbrainz.token")) else ""
load = lambda f, d: json.load(open(f)) if os.path.exists(f) else d


def ask(url):
    """What it says; None: nothing about this artist"""
    r = fetch(url, headers={"Authorization": "Token " + TOKEN} if url.startswith(LB) else {}); return None if r is None else json.loads(r)


class Who(Web):
    """MusicBrainz knows who an artist is; asked as calmly."""
    def ask(self, url, body=None): return ask(url)


def songs(mbid):
    """[title, album, recording, "release/cover"], the most played first, plain editions only if there are enough"""
    out = {}
    for x in ask(LB + "/popularity/top-recordings-for-artist/" + mbid) or []:
        if not x.get("recording_name") or (x.get("artist_mbids") or [mbid])[0] != mbid: continue       # as a guest
        out.setdefault(title(x["recording_name"]), [x["recording_name"], x.get("release_name") or "", x["recording_mbid"], "%s/%s" % (x["caa_release_mbid"], x["caa_id"]) if x.get("caa_id") and x.get("caa_release_mbid") else ""])
        if len(out) >= 3 * SONGS: break
    l = list(out.values()); plain = [s for s in l if not ODD.search(s[0])]
    return (plain if len(plain) >= FEW else l)[:SONGS]


def save(tops):
    with open("tops.json.new", "w") as f: json.dump(tops, f, ensure_ascii=False)
    os.replace("tops.json.new", "tops.json")


def main():
    if not TOKEN: sys.exit("No ~/listenbrainz.token: see GUIDE.md, Spotify's addresses")
    end = time.time() + 60 * float(sys.argv[1] if sys.argv[1:] else 15)
    towns, have, tops = load("towns.json", {}), load("uris.json", {}), load("tops.json", {})
    pool, artist = {}, {}
    for p in load("pool.json", []) + load("more.json", []):
        if have.get(uris.ident(p["a"], p["t"])): pool.setdefault(key(p["a"]), set()).add(title(p["t"]))
    for t in towns.values():
        a = artist.setdefault(t["k"], {"a": t["a"], "mb": None, "liked": 0}); a["mb"] = a["mb"] or t.get("mb"); a["liked"] = len(t["liked"]) or a["liked"]
    ids, near, web, n = {}, load("near.json", {}), Who(), 0
    for m, (a, _) in load("names.json", {}).items(): ids.setdefault(key(a), []).append(m)
    who = lambda k: artist[k]["mb"] or (ids[k][0] if len(ids.get(k, ())) == 1 else None) or (near.get(k) or {}).get("mb")
    todo = sorted((k for k in artist if k not in tops and len(pool.get(k, ())) < FEW), key=lambda k: (not who(k), -artist[k]["liked"], len(pool.get(k, ()))))
    print(len(todo), "artists to ask about,", sum(not who(k) for k in todo), "of them first who they are", flush=True)
    try:
        for k in todo:
            if time.time() > end: break
            m = who(k) or web.who(artist[k]["a"]); tops[k] = {"a": artist[k]["a"], "mb": m, "s": songs(m) if m else []}; n += 1
            if n % 25 == 0: save(tops)
            if n % 100 == 0: print(time.strftime("%H:%M"), n, flush=True)
    except (Later, urllib.error.HTTPError, ValueError) as e: print("Enough for today:", e, flush=True)
    save(tops)
    print(n, "asked;", len([k for k in todo if k not in tops]), "left", flush=True)
    l = [(x["a"], s[1], s[0], s[2]) for x in tops.values() for s in x["s"]]
    print(uris.fill(have, l), "songs' addresses asked;", sum(bool(have.get(uris.ident(a, t))) for a, _, t, _ in l), "of", len(l), "known", flush=True)
    # by name what isn't known by its recording, once
    F = "asked_tops.json"; asked = set(load(F, [])); miss = [(a, al, t, None) for a, al, t, _ in l if not have.get(i := uris.ident(a, t)) and i not in asked]
    for x in miss: have.pop(uris.ident(x[0], x[2]), None)
    print(uris.fill(have, miss), "again by name;", sum(bool(have.get(uris.ident(a, t))) for a, _, t, _ in miss), "found", flush=True)
    json.dump(sorted(asked | {i for a, _, t, _ in miss if (i := uris.ident(a, t)) in have}), open(F, "w"))


if __name__ == "__main__": main()
