"""Which song a town plays next. A town is an artist.

Songs come like cards from a shuffled pack: at random, none twice until all
were heard. A gold town draws from the songs the listener likes, and now and
then (NEW) one by the same artist they haven't liked yet. A discovery opens
with the song on the map, then draws from the artist's others on Spotify."""
import json, logging, os, random, re, threading, time, unicodedata, zlib

NEW = 0.25          # chance of a song not liked yet, once a liked one was heard
RECENT = 3 * 86400  # an artist heard this lately gives way to others (s)
KEEP = 15           # songs kept per artist
_ODD = r"remix|mix|live|demo|instrumental|karaoke|session|interlude|intro|edit|version|reprise|rehearsal|commentary|acoustic|remaster(?:ed)?|mono|stereo|sped up|slowed"
ODD = re.compile(r"\b(?:%s)\b" % _ODD, re.I)
EDITION = re.compile(r"\b(?:%s|feat|ft|featuring|with|from|single|album|deluxe|explicit|bonus|original|(?:19|20)\d\d)\b" % _ODD, re.I)
log = logging.getLogger("route")


def key(name):
    """An artist, however written: "Nick Cave & The Bad Seeds". The same rule
    is in page.html (plain)."""
    s = unicodedata.normalize("NFKD", (name or "").lower().replace("&", " and "))
    s = re.sub(r"[\W_]+", " ", "".join(c for c in s if not unicodedata.combining(c))).strip()
    s = s[4:] if s.startswith("the ") else s
    return s.replace(" ", "") or (name or "").strip().lower()


def title(t):
    """The song, whatever the edition: "Out - 2026 Remaster" is "Out", but
    "Part Two" isn't "Part One"."""
    t = t or ""
    s = re.sub(r"\s+-\s+(.*)$", lambda m: "" if EDITION.search(m[1]) else m[0], t)
    s = re.sub(r"\s*[\(\[](.*?)[\)\]]", lambda m: "" if EDITION.search(m[1]) else m[0], s) or t
    return re.sub(r"[\W_]+", "", s.lower()) or t.lower()


class Songs:
    def __init__(self, client, towns, file=None, rng=None, shelf=None):
        self.c, self.towns, self.file, self.rng = client, towns, file, rng or random.Random()
        self.lock, self.mem, self.changed = threading.RLock(), {}, False
        self.shelf = shelf      # songs known by their address (shelf.py)
        self.stars = {}         # artist -> songs starred on the box
        self.new = {}           # towns founded since the map was made (living.py)
        self.by = {}
        for i, t in towns.items():
            self.by.setdefault(t["k"], []).append(i)
        if file and os.path.exists(file):
            try:
                with open(file) as f:
                    self.mem = {k: {**self.blank(), **m, "more": m.get("more") or None} for k, m in json.load(f).items()}     # nothing found: look again
            except (OSError, ValueError, AttributeError, TypeError):
                log.warning("%s can't be read: starting anew", file)
        for t in towns.values():        # a new map knows more songs of an artist
            m = self.mem.get(t["k"])
            if m and m["more"] and len(m["more"]) < KEEP:
                have = {title(s["t"]) for s in m["more"]}
                m["more"] += [dict(s) for s in self.ready(t) if title(s["t"]) not in have][:KEEP - len(m["more"])]

    def ready(self, t):
        """The songs of a town's artist that need no search."""
        l = self.shelf.songs(t["k"])[:KEEP] if self.shelf else []
        return l if len(l) >= 3 or not t.get("more") else t["more"]

    def settle(self, i, t):
        """A new town, or a change to one."""
        with self.lock:
            self.towns[i], self.new[i] = t, t
            if i not in self.by.setdefault(t["k"], []):
                self.by[t["k"]].append(i)

    def found(self, k, more):
        """An artist's songs, looked up already."""
        with self.lock:
            self.of(k)["more"], self.changed = more, True

    def liked(self, t):
        """The liked songs of a town: from the list, and starred since."""
        l = t.get("liked") or []
        return l + [s for s in self.stars.get(t["k"], []) if all(title(s["t"]) != title(x["t"]) for x in l)]

    def star(self, items):
        """The box's starred songs, as it lists them."""
        new = {}
        for s in items:
            k = key((s.get("artist") or "").split(",")[0])
            if k in self.by and s.get("title"):
                uri = s.get("spotify_uri") or ""
                new.setdefault(k, []).append({"t": s["title"], "uri": uri if uri.startswith("spotify:track:") else "", "img": "", "id": s.get("id")})
        with self.lock:
            if new != self.stars:
                self.stars = new

    def world(self):
        """What the map shows of the listener: the towns heard and starred."""
        with self.lock:
            ids = lambda ks: [i for k in ks for i in self.by.get(k, [])]
            return {"heard": ids(k for k, m in self.mem.items() if m["at"]), "starred": ids(self.stars),
                    "new": [{"id": i, "mine": bool(t.get("liked")), **{x: t[x] for x in ("a", "g", "isle", "t", "img", "why", "at", "gone", "voyage", "x", "y") if x in t}} for i, t in self.new.items()]}

    def age(self):
        """Changes when world() does."""
        with self.lock:
            return "%d.%d.%s.%s" % (sum(1 for m in self.mem.values() if m["at"]), len(self.new), *(zlib.crc32(" ".join(sorted(l)).encode()) for l in ((i for i, t in self.new.items() if t.get("gone")), self.stars)))

    @staticmethod
    def blank():
        """heard, gone (not on Spotify): titles. next: town -> its drawn song.
        more: other songs, None until looked for. at: when last heard."""
        return {"heard": [], "gone": [], "next": {}, "more": None, "at": 0}

    def of(self, k):
        return self.mem.setdefault(k, self.blank())

    def gone(self, k, m):
        """Titles not to choose. One that has got an address since may come back."""
        have = self.shelf.rows(k) if self.shelf and m["gone"] else {}
        return {n for n in m["gone"] if not (have.get(n) or (0, 0))[1]}

    def good(self, k, s):
        """The song, with another address if its own doesn't play."""
        return {**s, "uri": self.shelf.uri(k, s["t"]) or ""} if self.shelf and s.get("uri") and self.shelf.bad(s["uri"]) else s

    def pack(self, i, m):
        """(liked, others): what is left for this town. Without the songs
        drawn for the artist's other towns, if they have any."""
        t = self.towns[i]
        used = set(m["heard"]) | self.gone(t["k"], m) | {title(s["t"]) for x, s in m["next"].items() if x != i}
        own = {title(s["t"]) for s in self.liked(t)}
        liked, others = {}, {}
        for s in self.liked(t):
            liked.setdefault(title(s["t"]), s)
        for s in ([] if t.get("own") else [t]) + (m["more"] or []):
            if title(s["t"]) not in own:
                others.setdefault(title(s["t"]), s)
        left = lambda d: [{x: s.get(x, "") for x in ("t", "uri", "img")} for n, s in ((n, self.good(t["k"], s)) for n, s in d.items() if n not in used)]
        return left(liked), left(others)

    def night(self, i, m):
        """What is left of the songs the artist played on this island."""
        t = self.towns[i]
        first = t.get("night") or t.get("live")         # or what they play these days, before a festival
        if not first:
            return []
        used = set(m["heard"]) | self.gone(t["k"], m) | {title(s["t"]) for x, s in m["next"].items() if x != i}
        known = {title(s["t"]): s for s in (m["more"] or []) + self.liked(t)}
        for s in self.shelf.songs(t["k"]) if self.shelf else []:
            known.setdefault(title(s["t"]), s)
        return [self.good(t["k"], {"t": n, "uri": known.get(title(n), {}).get("uri") or (t.get("uris") or {}).get(n, ""), "img": known.get(title(n), {}).get("img", ""), "night": True if t.get("night") else "live"}) for n in first if title(n) not in used]

    def draw(self, i, ask, concert=True):
        """The town's next song, the same until it was heard. ask: may look
        on Spotify; without, None if that would be needed. Also None if
        Spotify has nothing by the artist. concert: may be one of the songs
        played at the festival."""
        t = self.towns[i]
        with self.lock:
            m = self.of(t["k"])
            if m["more"] is None and (l := self.ready(t)):      # no search
                m["more"], self.changed = [dict(x) for x in l], True
            night, n = self.night(i, m) if concert else [], m["next"].get(i)
            if n and (n.get("night") or not night):     # else drawn before the concert was known
                return n
            if night:                                   # at a festival: what was played that day
                return self.keep(i, m, self.rng.choice(night))
            liked, others = self.pack(i, m)
            opening = not self.liked(t) and others and title(others[0]["t"]) == title(t["t"])
            if opening:                                 # a discovery: the map's song first
                return self.keep(i, m, others[0])
            if liked and (not m["heard"] or self.rng.random() >= NEW):
                return self.keep(i, m, self.rng.choice(liked))
            if m["more"] is None and not ask:
                return None
        if m["more"] is None:
            more = self.c.songs_of(t)                   # slow: not under the lock
            with self.lock:
                m["more"], self.changed = more, True
        with self.lock:
            liked, others = self.pack(i, m)
            if not liked and not others and m["heard"]:
                # the pack is through: shuffle, but the last third rests
                m["heard"] = m["heard"][-max(1, len(m["heard"]) // 3):]
                liked, others = self.pack(i, m)
                if not liked and not others:            # an artist with a song or two
                    m["heard"] = []
                    liked, others = self.pack(i, m)
                if liked and self.rng.random() >= NEW:
                    others = []
            l = others or liked
            return self.keep(i, m, self.rng.choice(l)) if l else None

    def known(self, i):
        """A song that needs no search, or None. Like draw, but only among
        those whose address is known."""
        with self.lock:
            p = self.draw(i, False)
            if p and p.get("uri"):
                return p
            m = self.of(self.towns[i]["k"])
            for l in (self.night(i, m), *self.pack(i, m)):
                l = [s for s in l if s.get("uri")]
                if l:
                    return self.keep(i, m, self.rng.choice(l))
            return None

    def keep(self, i, m, s):
        m["next"][i], self.changed = s, True
        return s

    def lost(self, i, s):
        """Not on Spotify, or not taken: never again."""
        with self.lock:
            m = self.of(self.towns[i]["k"])
            m["next"].pop(i, None)
            self.changed = True
            if title(s["t"]) not in m["gone"]:
                m["gone"].append(title(s["t"]))

    def dead(self, i, s, sure):
        """Its address didn't play."""
        k = self.towns[i]["k"]
        with self.lock:
            if self.shelf:
                self.shelf.fail(k, s["uri"], sure)
            self.lost(i, s)
            m = self.of(k)
            m["next"] = {x: n for x, n in m["next"].items() if n.get("uri") != s["uri"]}

    def heard(self, k, name):
        """Some song began, from the map or not."""
        if k not in self.by:
            return
        with self.lock:
            m = self.of(k); n = title(name)
            if n in m["heard"]:
                m["heard"].remove(n)
            m["heard"].append(n); m["at"] = int(time.time()); self.changed = True
            m["next"] = {i: s for i, s in m["next"].items() if title(s["t"]) != n}

    def lately(self):
        """The towns whose artist was heard in the last days."""
        with self.lock:
            now = time.time()
            return [i for k, m in self.mem.items() if now - m["at"] < RECENT for i in self.by.get(k, [])]

    def save(self):
        with self.lock:
            if not self.file or not self.changed:
                return
            d = json.dumps(self.mem, ensure_ascii=False)
            self.changed = False
        try:
            write(self.file, d)
        except OSError:
            self.changed = True
            raise


def write(file, text):
    """Whole or not at all, also when the power goes."""
    os.makedirs(os.path.dirname(file), exist_ok=True)
    with open(file + ".new", "w") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(file + ".new", file)


def sift(tracks, artist):
    """One of each song by that artist, the plain edition before others."""
    out = {}
    for x in tracks:
        if not x or not x.get("uri") or not x.get("artists") or x["artists"][0].get("id") != artist:
            continue
        n, odd = title(x["name"]), bool(ODD.search(x["name"])); im = (x.get("album") or {}).get("images") or []
        if n not in out or out[n][0] and not odd:
            out[n] = (odd, {"t": x["name"], "uri": x["uri"], "img": im[min(1, len(im) - 1)]["url"] if im else ""})
    plain = [s for odd, s in out.values() if not odd]
    return (plain if len(plain) >= 3 else [s for _, s in out.values()])[:KEEP]
