#!/usr/bin/env python3
"""Line-ups per year of the festivals below, from Wikipedia: lineups.json.

    python3 festivals.py [FOLDER]     FOLDER keeps the fetched pages

Three kinds of page: a table of artists with their years, a chapter per year,
and for Lowlands a page per year, which is fuller than its table."""
import json, os, re, sys, time, urllib.parse as q, urllib.request as u
sys.path.insert(0, "box"); sys.dont_write_bytecode = True
from songs import key
PAGES = {"Down The Rabbit Hole": ("nl", "Lijst van optredens op Down The Rabbit Hole", "dtrh"),
         "Lowlands": ("nl", "Lijst van Lowlands-optredens", "low"),
         "Rock en Seine": ("fr", "Programmations de Rock en Seine", "res")}
# where and in which months, to find the concerts on setlist.fm
PLACES = {"Down The Rabbit Hole": ("Beuningen", "NL", (6, 7)), "Lowlands": ("Biddinghuizen", "NL", (8,)), "Rock en Seine": ("Saint-Cloud", "FR", (8, 9))}


def fetch(lang, page, file):
    if file and os.path.exists(file): return open(file).read()
    url = f"https://{lang}.wikipedia.org/w/api.php?action=parse&prop=wikitext&redirects=1&format=json&formatversion=2&page={q.quote(page)}"
    w = json.loads(u.urlopen(u.Request(url, headers={"User-Agent": "genre-map-experiment/0.1"}), timeout=20).read())["parse"]["wikitext"]
    if file: open(file, "w").write(w)
    time.sleep(5)
    return w


def clean(s):
    s = re.sub(r"<ref[^>]*/>|<ref.*?</ref>|<!--.*?-->|<s>.*?</s>|<del>.*?</del>", "", s, flags=re.S)   # struck out: cancelled
    s = re.sub(r"\[\[(?:Fichier|File|Bestand|Image):(?:[^\[\]]|\[\[[^\]]*\]\])*\]\]", "", s)
    s = re.sub(r"\{\{date\|([^}|]*)[^}]*\}\}", r"\1", s)
    s = re.sub(r"\{\{(?:lien|Lien)\|(?:[^}]*?(?:texte|trad|fr)=)?([^}|]*)[^}]*\}\}", r"\1", s)
    s = re.sub(r"\{\{[^{}]*\}\}", "", s)
    s = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", s)
    return re.sub(r"&\s*\n(?=\w)", "& ", re.sub(r"'{2,}|&nbsp;", " ", s))


def name(s):
    """One artist from a piece of text, or None: cancelled, or no artist."""
    if re.search(r"annul|geannuleerd|afgelast", s, re.I): return None
    s = re.sub(r"\((?:en remplacement|groupe mystère|DJ[ -]set|live|band|dj|NL|BE|UK|US|FR)[^)]*\)|\[[^\]]*\]?|<[^>]*>|\((?=[^)]*$).*", "", s, flags=re.I)
    s = re.sub(r"(?<=\w)\s*\((?!\d{4}\)).*?\)\s*$", "", s)        # "Alt-J (Δ)", but "Sunday (1994)" is a name
    s = re.sub(r"\s+", " ", s).strip(" *.:\t")
    return s if s and len(s) < 60 and re.search(r"\w|!", s) else None


def table(w):
    out = {}
    for row in re.split(r"^\|-.*$", clean(w), flags=re.M):
        cells = [re.sub(r"^(?:\s*(?:align|style|data-sort-value|rowspan)=\S+[^|]*\|)", "", c).strip() for c in re.split(r"^\||\|\|", row, flags=re.M)[1:]]
        if len(cells) > 1:
            for y in re.findall(r"\b(?:19|20)\d\d\b", " ".join(cells[1:])): out.setdefault(y, []).append(cells[0])
    return out


def chapters(w):
    out = {}
    for m in re.finditer(r"^====\s*Édition (\d{4})\s*====\n(.*?)(?=^====\s*É|^===?\s|\Z)", clean(w), re.M | re.S):
        for line in m[2].split("\n"):
            if line.startswith(("|+", "!", "{|", "|}", "|-", "=")): continue
            stage = re.match(r"^\s*(?:Grande )?(?:Scène|Stage|Firestone|Club)[^:]{0,40}:(.*)", line)
            day = re.match(r"^\*+(?:[^:,]{0,60}:)?(.*)", line)
            if stage or day: l = re.split(r",|<br ?/?>|;| • ", (stage or day)[1])
            elif line.startswith("|"): l = re.split(r"\|\||<br ?/?>", re.sub(r"^\|\s*(?:(?:align|style|rowspan|colspan|class)=[^|]*\|)?", "", line))
            else: continue
            out.setdefault(m[1], []).extend(l)
    return out


def yearly(pages):
    """Lowlands: the lists under Artiesten and Muziek of each year's page."""
    out = {}
    for t, w in pages.items():
        for m in re.finditer(r"^=+ *([^=\n]*?) *=+[ \t]*\n(.*?)(?=^=|\Z)", clean(w), re.M | re.S):
            if m[1] not in ("Artiesten", "Bevestigde artiesten", "Muziek"): continue
            for line in m[2].split("\n"):
                if line.startswith("*"): out.setdefault(t[-4:], []).append(line.strip("* "))
    return out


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
    "# Name 2019 @ Landgraaf NL 6" (city, country, months)."""
    out = []
    for line in open(file, encoding="utf-8") if os.path.exists(file) else []:
        line = line.strip()
        if m := re.match(r"#\s*(.+?):\s*(\d[\d ]*)$", line):
            d = json.load(open("lineups.json")) if os.path.exists("lineups.json") else {}
            for y in m[2].split():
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
