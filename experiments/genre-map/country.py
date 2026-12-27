#!/usr/bin/env python3
"""A new country on the map, without moving the others.

    python3 country.py GENRE              looks the genre up; the free places, best first
    python3 country.py GENRE X Y [alt]    puts it there and builds the map
                                          alt: a part of the Alternative continent

GENRE is a tag of MusicBrainz/ListenBrainz, in lower case: "krautrock"."""
import json, math, os, subprocess, sys
from collections import Counter
if len(sys.argv) not in (2, 4, 5): sys.exit(__doc__)
new = sys.argv[1].lower(); L = json.load(open("layout.json")); g = L["g"]
if new in g: sys.exit(f"{new} is on the map already")


def run(*a):
    print("\n==", *a, flush=True)
    subprocess.run([sys.executable, *a], check=True, env={**os.environ, "NEW_GENRE": new})


def free():
    """The cells of the honeycomb that touch a country and hold none, with their neighbours."""
    out = []
    for row in range(6):
        for k in range(23):
            x, y = k / 2, round(row * .866, 3); d = {n: math.hypot(v[0] - x, v[1] - y) for n, v in g.items()}
            if min(d.values()) > .98 and min(d.values()) < 1.02: out.append((x, y, [n for n in d if d[n] < 1.02]))
    return out


if len(sys.argv) == 2:
    run("pool.py", new); S = json.load(open("similar.json"))[new]
    n = sum(p["g"] == new for p in json.load(open("pool.json"))); print(f"\n{n} songs found" + (": too few for a country, 27 clean ones are needed" if n < 90 else ""))
    print("Closest to:", ", ".join(f"{k} ({v:.2f})" for k, v in sorted(S.items(), key=lambda z: -z[1])[:6]), "\n\nFree places, best first:")
    for v, x, y, near in sorted(((sum(S[k] for k in near), x, y, near) for x, y, near in free()), reverse=True)[:8]: print(f"  {x:<5} {y:<6} beside {', '.join(near)} ({v:.2f})")
    print(f'\nNow: python3 country.py "{new}" X Y')
else:
    x, y = float(sys.argv[2]), float(sys.argv[3]); near = next((c[2] for c in free() if abs(c[0] - x) < .01 and abs(c[1] - y) < .01), None)
    if near is None: sys.exit(f"{x} {y} isn't a free place beside a country: python3 country.py \"{new}\" lists them")
    if not any(p["g"] == new for p in json.load(open("pool.json"))): run("pool.py", new)
    about = [v[3] for v in g.values() if math.hypot(v[0] - x, v[1] - y) < 1.02]; used = Counter(v[3] for v in g.values())
    colour = min((c for c in range(7)), key=lambda c: (about.count(c), used[c])); g[new] = [x, y, max(v[2] for v in g.values()) + 1, colour]
    if "alt" in sys.argv[4:]: L["alt"] = sorted(L["alt"] + [new])
    old = open("layout.json").read(); json.dump(L, open("layout.json", "w"), ensure_ascii=False, indent=0)
    try:
        run("choose.py", "--keep", "--covers")
        if os.path.exists("mine_tags.json"): run("mine.py", "place")
        run("uris.py")
        run("build.py")
    except BaseException:
        open("layout.json", "w").write(old); print("layout.json is as it was; songs.json: git checkout songs.json"); raise
    print(f"\n{new} is on the map. Look at index.html, then ./send.sh")
