#!/usr/bin/env python3
"""Who the map's artists are, from MusicBrainz' own list instead of its busy server: who.json.

    python3 whois.py artist.tar.xz     https://data.metabrainz.org/pub/musicbrainz/data/json-dumps/
                                       (2 GB, twice a week; read as it is, some minutes)

Only artists whose id isn't known yet: the map's, and those of the line-ups the box found
(guests.json; `python3 songsdb.py HOST` fetches them first). One of that name: it is them. Several: the one far
more listened to than the others (ListenBrainz), else nobody, for a wrong artist is worse than
none. By another name of theirs (alias) only if nobody has it as the first name. A duo
("A b2b B") is found only if the list has it as such. tops.py and songsdb.py use what it finds,
and don't ask the server about the rest, which would take any of that name."""
import json, os, subprocess, sys, threading
from multiprocessing import Pool
sys.path.insert(0, "box"); sys.dont_write_bytecode = True
from songs import key
import songsdb
# Looked at by hand (30 December 2026): line-ups of Dutch and French festivals, so often the less
# famous one. None: it isn't clear who
HAND = {"antal": "8db522dd-6eab-4515-b67f-f9e42c5940da", "batu": "b46f48c4-dc1b-4ad6-be17-077fa78749eb", "clara": "75bcefee-8cae-4b54-b2e0-3b14d446dc30",
        "douchka": "ea364c96-e652-48ce-bf89-7d2273b02741", "eycee": "ee657c2a-c95d-4c1b-94c5-a8e901948b56", "heartworms": "be045651-fddf-4a05-9c5f-4384b389f73a",
        "jasmin": "64db543c-f203-41e7-895d-7a7ac159562e", "lupe": "a33169bd-8d4f-4a5c-980a-9efa175e06d6", "marylake": "98f66a1b-4425-48b7-a9cc-df4b0ace8380",
        "oceanic": "aae62ad0-8c48-4438-b04c-4cedc9cb7d17", "pariah": "1c6c610d-0b8a-4076-9600-52c74c6f901f", "saoirse": "4dcb5fd1-53b9-4c2c-a3f8-53c11647daa4",
        "sef": "8ba249ad-5b51-4fb0-9747-d5fa640d163d", "sons": "e1196139-f0d6-4794-b396-7d17802d536e", "soapbox": "f0007987-8bc1-4015-9ee4-66e61c12157f",
        "torus": "cee42ab9-8680-4b03-b6d2-21554d249e6f", "verity": "d539ac20-4364-4116-b9db-1ea9f61fea28", "virginia": "a020cce0-a464-490b-a1a6-992ac452eee2",
        "volvox": "3d478c77-40e9-4415-83d7-f71c14f7d9c2", "zzz": "1248f063-961c-4d66-9327-23441d66b293", "marathon": "2b0d02d0-caf8-467a-a6b6-eae4d2b2e2de",
        "kele": "20b93f37-ab3c-4ed0-bf70-b61978f00e99", "zohar": "4b39f870-9755-40f4-995e-1bfc2e9caf6e", "maha": "a58269a2-0d1e-4ea6-9bb5-1ed842b01434",
        "chamos": "25530468-2b01-45a0-a322-cf7d6c51bcb0", "grca": "ed888731-c3f3-452a-a597-26364d917855", "carlosvaldes": "fc532018-b9de-4bba-9fa6-54592326554a",
        "nala": "a4c494f6-4109-4a35-b5ce-3e26ca80afc6", "harrymack": "7195d59c-423c-4122-a2cb-404e2bf9c902", "cinnaman": "cf75d2a8-58e3-4df8-86c2-6559800ef4d8",
        "spray": "e599a8e0-3082-45b2-8eab-2ae0c7919cfc", "elmer": "60a1bba7-3af6-4426-be83-84366b8f7097", "dreamboat": "bbcca699-3779-4598-b394-44849ad252fa",      # Down The Rabbit Hole 2027, by the festival's own pages
        **dict.fromkeys("kat arnold bella versus vasco darwin sese salome alia deathfromabove fulco mendel lewisevans bronka srene denachtwacht mrjoe".split())}
FAR = 10        # so many times as much listened to


def of(lines, want):
    """[(k, id, by its first name?, name, what it says about them)] of a piece of the list"""
    out = []
    for l in lines:
        x = json.loads(l); names = {key(a["name"]): 0 for a in x.get("aliases") or []}; names[key(x["name"])] = 1
        out += [(k, x["id"], first, x["name"], x.get("disambiguation") or "") for k, first in names.items() if k in want]
    return out


def start(w): global WANT; WANT = w
def piece(lines): return of(lines, WANT)


def pieces(f, room, size=1 << 25):
    while room.acquire() and (l := f.readlines(size)): yield l      # room: not all 18 GB into memory at once


def choose(found, heard):
    """k -> id. found: as of(), heard: id -> how often listened to"""
    out, by = {}, {}
    for k, m, first, *_ in found: by.setdefault(k, {}).setdefault(first, set()).add(m)
    for k, x in by.items():
        l = sorted(x.get(1) or x[0], key=lambda m: -heard.get(m, 0))
        if len(l) == 1 or heard.get(l[0], 0) >= FAR * max(1, heard.get(l[1], 0)): out[k] = l[0]
    return {k: m for k, m in {**out, **{k: m for k, m in HAND.items() if k in by}}.items() if m}


def main():
    from collect_lib import LB, fetch
    towns, asked = songsdb.people(), {k for k, at, _ in songsdb.before() if at}
    known = songsdb.ids(towns); want = {t["k"]: t["a"] for t in towns.values() if t["k"] not in known and t["k"] not in asked}
    print(len(want), "artists to look for", flush=True)
    p = subprocess.Popen(["tar", "xJOf", sys.argv[1], "mbdump/artist"], stdout=subprocess.PIPE); found, room = [], threading.Semaphore(6)
    with Pool(3, start, (want,)) as pool:
        for r in pool.imap_unordered(piece, pieces(p.stdout, room)): found += r; room.release()
    if p.wait(): sys.exit("The list can't be read; nothing changed")
    n = {}
    for k, m, *_ in found: n.setdefault(k, set()).add(m)
    l, heard = sorted({m for x in n.values() if len(x) > 1 for m in x}), {}
    for i in range(0, len(l), 500):
        for x in json.loads(fetch(LB + "/popularity/artist", {"artist_mbids": l[i:i + 500]}) or b"[]"): heard[x["artist_mbid"]] = x.get("total_listen_count") or 0
    with open("who_found.json", "w") as f: json.dump([(*x, heard.get(x[1])) for x in sorted(found)], f, ensure_ascii=False, indent=0)     # to look at
    got = choose(found, heard); who = {**songsdb.load("who.json", {}), **dict.fromkeys(want), **got}     # None: looked for, not clear
    with open("who.json.new", "w") as f: json.dump(who, f)
    os.replace("who.json.new", "who.json")
    print(len(got), "found;", len(set(n) - set(got)), "names with several artists and none far ahead;", len(set(want) - set(n)), "not in the list")


if __name__ == "__main__": main()
