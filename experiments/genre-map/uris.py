#!/usr/bin/env python3
"""Spotify's addresses of the map's songs, without asking Spotify: uris.json.

    python3 uris.py        only what it doesn't know yet; a few minutes at first

Spotify allows an account only so many searches a day. ListenBrainz knows which
recording is which track there, so the box needn't search for these: the
discoveries' songs, others by the same artists, and the concerts' songs."""
import json, os, sys, urllib.parse
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, "box"); sys.dont_write_bytecode = True
from collect_lib import get
from songs import key, title
LABS = "https://labs.api.listenbrainz.org/"


def ident(a, t): return key(a) + "/" + title(t)


def ask(part):
    """part: [(artist, album, title, recording id or None)] -> {ident: track id or ""}; {} if there's no answer"""
    out = {ident(a, t): "" for a, _, t, _ in part}
    if part[0][3]:
        r = get(LABS + "spotify-id-from-mbid/json", [{"recording_mbid": p[3]} for p in part], tries=3); names = {p[3]: ident(p[0], p[2]) for p in part}
        if r is None: return {}
        for x in json.loads(r):
            if x.get("spotify_track_ids") and x["recording_mbid"] in names: out[names[x["recording_mbid"]]] = x["spotify_track_ids"][0]
        return out
    r = get(LABS + "spotify-id-from-metadata/json", [{"artist_name": a, "release_name": al, "track_name": t} for a, al, t, _ in part], tries=3)
    if r is None: return {}
    for x in json.loads(r):
        if x.get("spotify_track_ids") and ident(x["artist_name"], x["track_name"]) in out: out[ident(x["artist_name"], x["track_name"])] = x["spotify_track_ids"][0]
    return out


def fill(have, l, size=100):
    """Ask about those of the list that aren't known; an answer "" is one too."""
    todo = list({ident(x[0], x[2]): x for x in l if ident(x[0], x[2]) not in have}.values()); parts = [todo[i:i + size] for i in range(0, len(todo), size)]
    with ThreadPoolExecutor(3) as ex:
        for n, r in enumerate(ex.map(ask, parts)):
            have.update(r)
            if n % 5 == 4 or n == len(parts) - 1: json.dump(have, open("uris.json.new", "w"), ensure_ascii=False); os.replace("uris.json.new", "uris.json")
    return len(todo)


if __name__ == "__main__":
    have = json.load(open("uris.json")) if os.path.exists("uris.json") else {}
    S, P = json.load(open("songs.json")), [p for f in ("pool.json", "more.json") if os.path.exists(f) for p in json.load(open(f))]; rec = {(p["aid"], p["t"]): p["id"] for p in P}
    first = [(s["a"], s["al"] or "", s["t"], rec.get((s["aid"], s["t"]))) for s in S]
    print(fill(have, [x for x in first if x[3]]), "asked by recording", flush=True)
    miss = [(a, al, t, None) for a, al, t, i in first if not have.get(ident(a, t))]
    for x in miss: have.pop(ident(x[0], x[2]), None)
    print(fill(have, miss), "again by name;", sum(bool(have.get(ident(a, t))) for a, _, t, _ in first), "of", len(first), "discoveries' songs known", flush=True)
    if "first" in sys.argv: sys.exit()
    here = {s["aid"] for s in S}
    if os.path.exists("towns.json"): names = {t["k"] for t in json.load(open("towns.json")).values()}; here |= {p["aid"] for p in P if key(p["a"]) in names}      # your artists, and the islands'
    more = [(p["a"], p["al"] or "", p["t"], p["id"]) for p in P if p["aid"] in here]
    print(fill(have, more), "others by the same artists;", sum(bool(have.get(ident(a, t))) for a, _, t, _ in more), "known", flush=True)
    if os.path.exists("setlists.json"):
        names = {}
        for f, ys in json.load(open("lineups.json")).items():
            for l in ys.values(): names.update({key(a): a for a in l})
        live = [(names.get(k, k), "", t, None) for ys in json.load(open("setlists.json")).values() for y in ys.values() for k, l in y.items() for t in l]
        print(fill(have, live), "concert songs;", sum(bool(have.get(ident(a, t))) for a, _, t, _ in live), "of", len(live), "known", flush=True)
