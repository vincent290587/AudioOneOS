"""Which song a town plays next. A town is an artist.

Songs come like cards from a shuffled pack: at random, none twice until all
were heard. A gold town draws from the songs the listener likes, and now and
then (NEW) one by the same artist they haven't liked yet. A discovery opens
with the song on the map, then draws from the artist's others on Spotify."""
import json, logging, os, random, re, threading, time

NEW = 0.25          # chance of a song not liked yet, once a liked one was heard
RECENT = 3 * 86400  # an artist heard this lately gives way to others (s)
KEEP = 15           # songs kept per artist
ODD = re.compile(r"\b(remix|mix|live|demo|instrumental|karaoke|session|interlude|intro|edit|version|reprise|rehearsal|commentary|acoustic|remaster(ed)?|mono|stereo|sped up|slowed)\b", re.I)
log = logging.getLogger("route")


def title(t):
    """The song, whatever the edition: "Out - 2026 Remaster" is "Out"."""
    t = re.sub(r"\s+-\s+.*$|\s*[\(\[].*?[\)\]]", "", t or "") or t or ""
    return re.sub(r"[\W_]+", "", t.lower()) or t.lower()


class Songs:
    def __init__(self, client, towns, file=None, rng=None):
        self.c, self.towns, self.file, self.rng = client, towns, file, rng or random.Random()
        self.lock, self.mem, self.changed = threading.RLock(), {}, False
        self.by = {}
        for i, t in towns.items():
            self.by.setdefault(t["k"], []).append(i)
        if file and os.path.exists(file):
            try:
                with open(file) as f:
                    self.mem = json.load(f)
            except ValueError:
                log.warning("%s can't be read: starting anew", file)

    def of(self, k):
        return self.mem.setdefault(k, {"heard": [], "next": {}, "more": None, "at": 0})

    def pack(self, i, m):
        """(liked, others) of this town that weren't heard yet."""
        t = self.towns[i]; heard = set(m["heard"]); seen, liked, others = set(heard), [], []
        for s in t.get("liked") or []:
            if title(s["t"]) not in seen:
                seen.add(title(s["t"])); liked.append(s)
        own = {title(s["t"]) for s in t.get("liked") or []}
        for s in ([t] if not t.get("own") else []) + (m["more"] or []):
            if title(s["t"]) not in seen | own:
                seen.add(title(s["t"])); others.append({x: s.get(x, "") for x in ("t", "uri", "img")})
        return liked, others

    def draw(self, i, ask):
        """The town's next song, the same until it was heard. ask: may look
        on Spotify; without, None if that would be needed."""
        with self.lock:
            t, m = self.towns[i], self.of(self.towns[i]["k"])
            if m["next"].get(i):
                return m["next"][i]
            liked, others = self.pack(i, m)
            first = not m["heard"]
            if t.get("liked"):
                new = not liked or (not first and self.rng.random() < NEW)
                s = None if new else self.rng.choice(liked)
            else:
                new, s = not first, others[0] if first and others else None
        if s is None:
            if m["more"] is None:
                if not ask:
                    return None
                more = self.c.songs_of(t)
                with self.lock:
                    m["more"] = more; self.changed = True
            with self.lock:
                liked, others = self.pack(i, m)
                s = self.rng.choice(others) if others else self.rng.choice(liked) if liked else None
                if s is None and m["heard"]:    # the pack is through: shuffle again, but for the last one
                    m["heard"] = m["heard"][-1:]; liked, others = self.pack(i, m)
                    l = liked or others; s = self.rng.choice(l) if l else self.again(t)
        with self.lock:
            if s:
                m["next"][i] = dict(s); self.changed = True
                return m["next"][i]
        return None

    @staticmethod
    def again(t):
        """An artist with a single song."""
        s = (t.get("liked") or [t])[0]
        return {x: s.get(x, "") for x in ("t", "uri", "img")}

    def lost(self, i, s):
        """Not on Spotify: as good as heard, so that another one comes."""
        with self.lock:
            m = self.of(self.towns[i]["k"]); m["next"].pop(i, None); self.changed = True
            if title(s["t"]) not in m["heard"]:
                m["heard"].append(title(s["t"]))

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
            self.changed = False; d = json.dumps(self.mem, ensure_ascii=False)
        os.makedirs(os.path.dirname(self.file), exist_ok=True)
        with open(self.file + ".new", "w") as f:
            f.write(d)
        os.replace(self.file + ".new", self.file)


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
