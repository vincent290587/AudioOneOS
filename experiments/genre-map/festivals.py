#!/usr/bin/env python3
"""Line-ups per year of the festivals below, from Wikipedia: lineups.json.

    python3 festivals.py [FOLDER]     FOLDER keeps the fetched pages

Three kinds of page: a table of artists with their years, a chapter per year,
and for Lowlands a page per year, which is fuller than its table."""
import json, os, re, sys, time, urllib.parse as q, urllib.request as u
sys.path.insert(0, "box"); sys.dont_write_bytecode = True
from songs import key
from lineups import PAGES, chapters, clean, name, table, yearly
# where and in which months, to find the concerts on setlist.fm
PLACES = {"Down The Rabbit Hole": ("Beuningen", "NL", (6, 7)), "Lowlands": ("Biddinghuizen", "NL", (8,)), "Rock en Seine": ("Saint-Cloud", "FR", (8, 9))}


def fetch(lang, page, file):
    if file and os.path.exists(file): return open(file).read()
    url = f"https://{lang}.wikipedia.org/w/api.php?action=parse&prop=wikitext&redirects=1&format=json&formatversion=2&page={q.quote(page)}"
    w = json.loads(u.urlopen(u.Request(url, headers={"User-Agent": "genre-map-experiment/0.1"}), timeout=20).read())["parse"]["wikitext"]
    if file: open(file, "w").write(w)
    time.sleep(5)
    return w


def fetch_years(titles, file):
    if file and os.path.exists(file): return json.load(open(file))
    url = "https://nl.wikipedia.org/w/api.php?action=query&prop=revisions&rvprop=content&rvslots=main&format=json&formatversion=2&titles=" + q.quote("|".join(titles))
    r = json.loads(u.urlopen(u.Request(url, headers={"User-Agent": "genre-map-experiment/0.1"}), timeout=25).read())
    d = {p["title"]: p["revisions"][0]["slots"]["main"]["content"] for p in r["query"]["pages"] if "revisions" in p}
    if file: json.dump(d, open(file, "w"))
    return d


def wanted(file="festivals.txt"):
    """The islands of a list: (festival, year, artists, place). Either
    "# Name: 2018 2019", whose line-ups come from lineups.json, or "# Name 2019"
    with the artists below it, and if wanted where it was, for setlists.py:
    "# Name 2019 @ Landgraaf NL 6" (city, country, months). A year with a
    question mark, "2027?", is still to come."""
    out = []
    for line in open(file, encoding="utf-8") if os.path.exists(file) else []:
        line = line.strip()
        if m := re.match(r"#\s*(.+?):\s*(\d[\d? ]*)$", line):
            d = json.load(open("lineups.json")) if os.path.exists("lineups.json") else {}
            for y in m[2].split():
                if y.endswith("?"):             # still to come: the box looks for its line-up itself
                    if m[1] not in PAGES: sys.exit(f"{file}: {m[1]} {y}: I don't know where its line-up is; write the artists below a line '# {m[1]} {y[:-1]}'")
                    out.append((m[1], y, [], None)); continue
                if y not in d.get(m[1], {}): sys.exit(f"{file}: no line-up of {m[1]} {y}. Run festivals.py; if it doesn't find it, write the artists below a line '# {m[1]} {y}'")
                out.append((m[1], y, list(d[m[1]][y]), PLACES.get(m[1])))
        elif m := re.match(r"#\s*(.+?)\s+(\d{4})(?:\s*@\s*(.+?)\s+([A-Z]{2})\s+([\d ]+))?$", line):
            out.append((m[1], m[2], [], (m[3], m[4], tuple(map(int, m[5].split()))) if m[3] else PLACES.get(m[1])))
        elif line.startswith("#"): sys.exit(f"{file}: can't read '{line}'")
        elif line and not out: sys.exit(f"{file}: the first line must be a festival, '# Name 2023'")
        elif line: out[-1][2].extend(x.strip() for x in line.split(";") if x.strip())
    return out


if __name__ == "__main__":
    folder = sys.argv[1] if len(sys.argv) > 1 else ""; res = {}
    gold = {key(x["a"][0]) for x in json.load(open("liked.json"))} if os.path.exists("liked.json") else set()
    for fest, (lang, page, short) in PAGES.items():
        w = fetch(lang, page, folder and f"{folder}/{short}.wiki"); years = (table if lang == "nl" else chapters)(w)
        if fest == "Lowlands": years.update(yearly(fetch_years([f"Lowlands {y}" for y in range(2005, time.gmtime().tm_year + 2)], folder and folder + "/low_years.json")))
        for y, l in sorted(years.items()):
            seen = {}
            for a in filter(None, map(name, l)): seen.setdefault(key(a), a)
            if len(seen) < 5: continue
            res.setdefault(fest, {})[y] = list(seen.values())
            print(fest, y, len(seen), "artists,", sum(k in gold for k in seen), "of yours:", ", ".join([a for k, a in seen.items() if k in gold][:6]))
    json.dump(res, open("lineups.json", "w"), ensure_ascii=False, indent=0)
