"""Reads festival line-ups: on Wikipedia, and for a festival to come first on its
own site, which has the names months earlier. Used on the PC by festivals.py,
and on the box, where line-ups grow bit by bit."""
import html, re
from songs import key
PAGES = {"Down The Rabbit Hole": ("nl", "Lijst van optredens op Down The Rabbit Hole", "dtrh"),
         "Lowlands": ("nl", "Lijst van Lowlands-optredens", "low"),
         "Rock en Seine": ("fr", "Programmations de Rock en Seine", "res")}


def clean(s):
    s = re.sub(r"<ref[^>]*/>|<ref.*?</ref>|<!--.*?-->|<s>.*?</s>|<del>.*?</del>", "", s, flags=re.S)   # struck out: cancelled
    s = re.sub(r"\{\{\s*Kolommen lijst[^\n]*\n(?:[^\n*]*inhoud\s*=[^\n]*\n)?", "\n", s)      # a list in columns: keep the list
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


def programme(w, year):
    """The year's own chapter with its tables, as on Down The Rabbit Hole's page:
    artists after a flag or a <br />."""
    m = re.search(r"^===?\s*%s\s*===?[ \t]*\n(.*?)(?=^===?[^=]|\Z)" % year, w, re.M | re.S)
    out = []
    for line in clean(m[1]).split("\n") if m else []:
        if line.startswith("|") and not line.startswith(("|-", "|}", "|+")):
            l = re.split(r"\|\||<br ?/?>", re.sub(r"^\|\s*(?:(?:align|style|rowspan|colspan|class)=[^|]*\|)?", "", line))
            out += [x for x in l if not re.match(r"\s*(?:vrijdag|zaterdag|zondag|donderdag|vendredi|samedi|dimanche|jeudi|mercredi)\b", x, re.I)]
    return out


# the festivals' own programme pages, and what stands before each name there
SITES = {"Down The Rabbit Hole": ("https://downtherabbithole.nl/programma", r'<a href="[^"]*/programma/[^"/]+"[^>]*?\stitle="([^"]+)"'),
         "Lowlands": ("https://lowlands.nl/acts/", r'<a href="/acts/[^"/]+/"(?:(?!</a>).)*?class="visually-hidden"[^>]*>([^<]+)<')}


def site(festival, year, page):
    """The names on the festival's own page, or [] if it is about another year:
    it must mention the year, and none after it."""
    years = set(re.findall(r"(?<!\d)20[2-9]\d(?!\d)", page or ""))
    if year not in years or any(int(year) < int(y) <= int(year) + 2 for y in years):
        return []
    # "FJAAK HYBRID LIVE" is on Spotify as FJAAK
    return [re.sub(r"\s+(?:hybrid live|live band|live set|live|dj[- ]set)$", "", html.unescape(x).strip(), flags=re.I) for x in re.findall(SITES[festival][1], page, re.S)]


def titles(festival, year):
    """The pages (language, title) that may tell a line-up."""
    lang, page, _ = PAGES[festival]
    return [(lang, page), *([(lang, "Lowlands " + year)] if festival == "Lowlands" else []), *([(lang, festival)] if festival == "Down The Rabbit Hole" else [])]


def lineup(festival, year, pages, first=()):
    """{key: name} from the pages {title: text}, after the names of `first`."""
    l = list(first)
    for t, w in pages.items():
        if t.endswith(" " + year): l += yearly({t: w}).get(year, [])
        elif t == festival: l += programme(w, year)
        else: l += (table if PAGES[festival][0] == "nl" else chapters)(w).get(year, [])
    out = {}
    for a in filter(None, map(name, l)):
        k = key(a)
        # "Arp Frique" and "Arp Frique & The Perpetual Singers" are one; the first stays
        if k not in out and not re.match(r"Rabbit Radio\b", a) and not any(min(len(k), len(x)) > 5 and (k.startswith(x) or x.startswith(k)) for x in out): out[k] = a
    return out
