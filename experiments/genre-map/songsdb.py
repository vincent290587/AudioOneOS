#!/usr/bin/env python3
"""All songs whose Spotify address is known: songs.db, for the box.

    python3 songsdb.py [HOST]     HOST: first brings home what the box found

send.sh does this. From the PC's lists (pool, more, tops, setlists, with uris.json), and
from the box's own searches (finds.db there), which stay in songs.db: when both know a
song, the box's word counts, for it asked Spotify itself. Each address has the date it was
filled in, and by whom (box/shelf.py says how). If songs.db is lost, the
box's copy is where they are. It also has whom ListenBrainz was asked about, by the PC or
the box, and who they are, so that neither asks again what the other did. Nothing in it says what was heard or liked."""
import json, os, sqlite3, subprocess, sys, time
sys.path.insert(0, "box"); sys.dont_write_bytecode = True
from songs import key, title, ODD
from shelf import AGAIN, ASKED, SCHEMA, SPOTIFY, short
FILE, GUESTS = "songs.db", "guests.json"      # GUESTS: artists of the line-ups the box found by itself, who aren't in towns.json
NAMESAKES = {"zzz", "kingkhan"}      # the box searches by name, and for these it found somebody else
load = lambda f, d: json.load(open(f)) if os.path.exists(f) else d
# On the box. The songs in its memory are from searches before there was a finds.db; only the songs are read
THERE = r'''
import json, os, sqlite3
g = os.path.expanduser("~/genre-map/"); out = {"song": [], "looked": [], "asked": [], "memory": {}, "guests": {}}
for f in ("site/songs.db", "finds.db"):
    if os.path.exists(g + f):
        c = sqlite3.connect("file:%s?mode=ro" % (g + f), uri=True, timeout=20)
        out["song"] += c.execute("select * from song where src <> 'listenbrainz'").fetchall(); out["looked"] += c.execute("select * from looked").fetchall()
        if f == "finds.db" and c.execute("select 1 from sqlite_master where name = 'asked'").fetchone(): out["asked"] = c.execute("select k, at, mb from asked").fetchall()
try: out["memory"] = {k: m["more"] for k, m in json.load(open(g + "memory.json")).items() if m.get("more")}
except FileNotFoundError: pass
try: out["guests"] = {i: {"k": t["k"], "a": t["a"], "mb": t.get("mb")} for i, t in json.load(open(g + "festivals.json")).items() if t.get("k") and t.get("a") and not t.get("gone")}
except (FileNotFoundError, ValueError): pass
print(json.dumps(out))
'''


def fetch(host):
    r = subprocess.run(["ssh", "-o", "HostKeyAlias=192.168.1.47", "petalinux@" + host, "python3 -"], input=THERE, capture_output=True, text=True, timeout=90)
    if r.returncode: sys.exit("The box doesn't answer; nothing changed: " + r.stderr.strip()[-200:])
    return json.loads(r.stdout)


def lists():
    """(k, n) -> row, from the PC's lists"""
    uris, out = load("uris.json", {}), {}
    def add(a, t, img, r):
        k, n = key(a), title(t); i = uris.get(k + "/" + n)
        if i and ((k, n) not in out or r < out[k, n][5]): out[k, n] = (k, n, t, i, img or (out[k, n][4] if (k, n) in out else ""), r)
    for x in load("tops.json", {}).values():
        for r, s in enumerate(x["s"]): add(x["a"], s[0], s[3], r)
    for p in load("pool.json", []) + load("more.json", []):
        add(p["a"], p["t"], "%s/%s" % (p["r"], p["c"]) if p.get("r") and p.get("c") else "", 20 + 10 * ["known", "between", "deep"].index(p["b"]) + 30 * bool(ODD.search(p["t"])))
    for ys in load("setlists.json", {}).values():
        for y in ys.values():
            for k, l in y.items():
                for t in l: add(k, t, "", 90)
    return out


def people():
    """The map's artists, and those of the line-ups the box found, as main() last fetched them"""
    return {**load(GUESTS, {}), **load("towns.json", {})}


def ids(towns):
    """artist -> MusicBrainz' id, as far as the PC knows it"""
    out, names = {}, {}
    for m, (a, _) in load("names.json", {}).items(): names.setdefault(key(a), []).append(m)
    near, tops, who = load("near.json", {}), load("tops.json", {}), load("who.json", {})
    for t in towns.values(): out[t["k"]] = out.get(t["k"]) or t.get("mb")
    return {k: m for k, x in out.items() if (m := x or (names[k][0] if len(names.get(k, ())) == 1 else None) or (near.get(k) or {}).get("mb") or (tops.get(k) or {}).get("mb") or who.get(k))}


def before(file=FILE):
    """[(artist, when asked about, id)] of songs.db so far"""
    if not os.path.exists(file): return []
    c = sqlite3.connect(file)
    try: return c.execute("select k, at, mb from asked").fetchall() if c.execute("select 1 from sqlite_master where name = 'asked'").fetchone() else []
    finally: c.close()


def answered(tops, uris, who, was, box, now):
    """artist -> (when ListenBrainz was asked about them, id). at 0: not yet, but who it is, is known"""
    out = {}
    for k, at, mb in [*was, *box]:
        o = out.get(k, (0, None))
        if at: out[k] = max(at, o[0]), mb or o[1]
    for k, x in tops.items():       # asked only if its songs' addresses were asked for as well
        if k not in out and all(key(x["a"]) + "/" + title(s[0]) in uris for s in x["s"]): out[k] = int(now), x["mb"]
    for k, m in who.items(): out[k] = (out[k][0], out[k][1] or m) if k in out else (0, m)
    return out


def merge(out, was, box, now):
    """out: the lists' rows, without a date, to which the box's are added. was:
    songs.db so far, (songs, looked); box: what fetch says."""
    now, looked = int(now), {}
    was = [r for r in was[0] if r[0] not in NAMESAKES or len(r) > 7 and r[7] == "listenbrainz"], was[1]
    box = {**box, "song": [r for r in box["song"] if r[0] not in NAMESAKES or r[7] == "nightly"], "memory": {k: l for k, l in box["memory"].items() if k not in NAMESAKES}}
    # until 2026-12-29 there were no dates, only 0 for the lists' songs
    was = [r if len(r) > 7 else (*r[:6], now, "box" if r[6] else "listenbrainz", 0) for r in was[0]], was[1]
    old = {(r[0], r[1]): r for r in was[0] if r[7] == "listenbrainz"}
    for i, r in out.items():        # the same address keeps its date
        o = old.get(i); out[i] = (*r, *(o[6:] if o and o[3] == r[3] else (now, "listenbrainz", int(bool(was[0])))))
    for x in sorted([r for r in was[0] if r[7] != "listenbrainz"] + [tuple(r) for r in box["song"]], key=lambda r: (r[7] == "box", r[6])):       # the later word counts, and a search most
        if x[3]: out[x[0], x[1]] = x
        elif now - x[6] < AGAIN and (x[0], x[1]) not in out: out[x[0], x[1]] = x         # Spotify hasn't got it
    for k, at in [*was[1], *box["looked"]]: looked[k] = max(at, looked.get(k, 0))
    for k, l in box["memory"].items():
        for r, s in enumerate(l):
            i = (s.get("uri") or "").rpartition(":")[2]
            if i and (k, title(s["t"])) not in out: out[k, title(s["t"])] = (k, title(s["t"]), s["t"], i, short(s.get("img") or ""), r, now, "box", 0)
    return out, looked


def write(file, out, looked, asked={}):
    new = file + ".new"
    if os.path.exists(new): os.remove(new)
    c = sqlite3.connect(new)
    with c:
        c.executescript(SCHEMA + ASKED)
        c.executemany("insert into song values (?, ?, ?, ?, ?, ?, ?, ?, ?)", out.values()); c.executemany("insert into looked values (?, ?)", looked.items())
        c.executemany("insert into asked values (?, ?, ?)", [(k, *x) for k, x in asked.items()])
    c.execute("vacuum"); c.close(); os.replace(new, file)


def main():
    was = [], []
    if os.path.exists(FILE):
        c = sqlite3.connect(FILE); was = c.execute("select * from song").fetchall(), c.execute("select * from looked").fetchall(); c.close()
    box = fetch(sys.argv[1]) if sys.argv[1:] else {"song": [], "looked": [], "asked": [], "memory": {}}
    if box.get("guests"):
        with open(GUESTS + ".new", "w") as f: json.dump(box["guests"], f, ensure_ascii=False)
        os.replace(GUESTS + ".new", GUESTS)
    out, looked = merge(lists(), was, box, time.time())
    if len(out) < .8 * len(was[0]): sys.exit("Only %d songs, there were %d: is a list missing? songs.db is as it was" % (len(out), len(was[0])))
    asked = answered(load("tops.json", {}), load("uris.json", {}), ids(people()), before(), box["asked"], time.time())
    write(FILE, out, looked, asked)
    print(len(out), "songs by", len({k for k, _ in out}), "artists;", sum(r[7] == "box" for r in out.values()), "found by the box,", sum(r[7] == "nightly" for r in out.values()), "at night,", sum(not r[3] for r in out.values()), "not on Spotify;", os.path.getsize(FILE) // 1024, "KB")
    print(sum(bool(at) for at, _ in asked.values()), "artists asked about,", sum(not at for at, _ in asked.values()), "more whose id is known")
    day = lambda t: time.strftime("%Y-%m-%d", time.localtime(t)); l = [r[6] for r in out.values()]
    print("filled in from", day(min(l)), "to", day(max(l)) + ";", sum(r[6] >= time.time() - 86400 and r[8] for r in out.values()), "in the last day;", sum(not r[8] for r in out.values()), "then or earlier")


if __name__ == "__main__": main()
