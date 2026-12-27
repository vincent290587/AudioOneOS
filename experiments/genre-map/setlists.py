#!/usr/bin/env python3
"""What was played at the festivals of festivals.txt, from setlist.fm: setlists.json.

    python3 setlists.py [again]      again: also the editions already fetched

Needs a free key for non-commercial use, in ~/setlistfm.key. The lists are
setlist.fm's: they stay out of git, and the page links to the site."""
import json, os, re, sys, time, urllib.error, urllib.parse as q, urllib.request as u
sys.path.insert(0, "box"); sys.dont_write_bytecode = True
from songs import key, title
PLACES = {"Down The Rabbit Hole": ("Beuningen", "NL", (6, 7)), "Lowlands": ("Biddinghuizen", "NL", (8,)), "Rock en Seine": ("Saint-Cloud", "FR", (8, 9))}


def ask(k, **a):
    url = "https://api.setlist.fm/rest/1.0/search/setlists?" + q.urlencode(a)
    for n in range(5):
        time.sleep(.6 + 2 * n)
        try:
            with u.urlopen(u.Request(url, headers={"x-api-key": k, "Accept": "application/json", "User-Agent": "genre-map-experiment/0.1"}), timeout=20) as f: return json.loads(f.read())
        except urllib.error.HTTPError as e:
            if e.code == 404: return {}             # no more pages
            err = e
        except OSError as e: err = e
    raise SystemExit(f"setlist.fm: {err}")


def played(s):
    """The songs of a setlist, without what came from tape; the first of a medley."""
    out = {}
    for part in (s.get("sets") or {}).get("set", []):
        for x in part.get("song", []):
            t = re.split(r"\s+/\s+", x.get("name") or "")[0].strip()
            if t and not x.get("tape"): out.setdefault(title(t), t)
    return list(out.values())


if __name__ == "__main__":
    k = open(os.path.expanduser("~/setlistfm.key")).read().strip()
    have = json.load(open("setlists.json")) if os.path.exists("setlists.json") and "again" not in sys.argv else {}
    lineups = json.load(open("lineups.json"))
    for m in re.finditer(r"^#\s*(.+?):\s*([\d ]+)$", open("festivals.txt").read(), re.M):
        city, country, months = PLACES[m[1]]
        for y in m[2].split():
            if y in have.setdefault(m[1], {}): continue
            there, out, p = {key(a) for a in lineups[m[1]][y]}, {}, 1
            others = set()
            while True:
                r = ask(k, cityName=city, countryCode=country, year=y, p=p)
                for s in r.get("setlist", []):
                    if int(s["eventDate"][3:5]) not in months: continue
                    a, l = key(s["artist"]["name"]), played(s)
                    if a not in there:              # "Arp Frique & The Perpetual Singers" is Arp Frique
                        near = [x for x in there if min(len(x), len(a)) > 3 and (x.startswith(a) or a.startswith(x))]
                        if len(near) == 1: a = near[0]
                    if a not in there: others.add(s["artist"]["name"]); continue
                    if len(l) > len(out.get(a, [])): out[a] = l
                if p * r.get("itemsPerPage", 20) >= r.get("total", 0): break
                p += 1
            have[m[1]][y] = out
            json.dump(have, open("setlists.json", "w"), ensure_ascii=False, indent=0)
            print(m[1], y + ":", len(out), "of", len(there), "artists with their songs,", sum(map(len, out.values())), "songs | not in the line-up:", ", ".join(sorted(others)[:6]), flush=True)
