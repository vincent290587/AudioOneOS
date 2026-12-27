"""What grows on the map by itself. Settlers: artists who come to live near
the ones you starred.

A star brings up to three of them, one a day or so, seven a week at most.
They are chosen among those whom the star's listeners also love: the nearer to
your other artists the better, the more famous the worse. Who is skipped three
times in a row leaves for good."""
import json, logging, math, os, random, re, threading, time, urllib.error, urllib.parse, urllib.request
import songs

WEEK, PER_STAR, SKIPS = 7, 3, 3
DAY = 20 * 3600             # a "day" between two arrivals
log = logging.getLogger("route")
KIN = "https://labs.api.listenbrainz.org/similar-artists/json?"
HOW = "session_based_days_7500_session_300_contribution_5_threshold_10_limit_100_filter_True_skip_30"
LB, MB = "https://api.listenbrainz.org/1", "https://musicbrainz.org/ws/2/artist?"


class Web:
    """ListenBrainz and MusicBrainz: artists' names go out, nothing about you."""

    def ask(self, url, body=None):
        r = urllib.request.Request(url, None if body is None else json.dumps(body).encode(),
                                   {"User-Agent": "genre-map-experiment/0.3", "Content-Type": "application/json", "Accept": "application/json"})
        with urllib.request.urlopen(r, timeout=40) as f:
            return json.loads(f.read() or b"null")

    def who(self, name):
        """The artist's id, or None: nobody, or it isn't clear who."""
        r = self.ask(MB + urllib.parse.urlencode({"query": 'artist:"%s"' % re.sub(r'(["\\])', r"\\\1", name), "limit": 10, "fmt": "json"}))
        l = [x for x in r.get("artists") or [] if songs.key(x["name"]) == songs.key(name)]
        return l[0]["id"] if l and (len(l) == 1 or l[0].get("score", 0) > l[1].get("score", 0)) else None

    def kin(self, mbid):
        """[(id, name)] of those listened to alongside, the closest first."""
        r = self.ask(KIN + urllib.parse.urlencode({"artist_mbids": mbid, "algorithm": HOW}))
        return [(x["artist_mbid"], x["name"]) for x in r or []]

    def tags(self, mbids):
        """id -> {tag: votes}"""
        r = self.ask(LB + "/metadata/artist/?" + urllib.parse.urlencode({"artist_mbids": ",".join(mbids), "inc": "tag"}))
        return {x.get("artist_mbid"): {t["tag"].lower(): t.get("count") or 0 for t in ((x.get("tag") or {}).get("artist") or []) if t.get("tag")} for x in r or []}

    def users(self, mbids):
        """id -> how many people listen to them"""
        return {x["artist_mbid"]: x.get("total_user_count") or 0 for x in self.ask(LB + "/popularity/artist", {"artist_mbids": mbids}) or []}


class Taste:
    """taste.json, made on the PC: who is near your artists, and what a tag
    says about the map's genres."""

    def __init__(self, file=None):
        d = {}
        try:
            if file:
                with open(file) as f:
                    d = json.load(f)
        except (OSError, ValueError) as e:
            log.warning("%s: %s", file, e)
        self.near, self.tags, self.kin = d.get("near") or {}, d.get("tags") or {}, d.get("kin") or {}
        self.most = max((v[0] for v in self.near.values()), default=1) or 1

    def score(self, k, users=None):
        """0 to 1 or so: near your artists, but not because everybody hears them."""
        near, known = self.near.get(k) or (0, 0)
        return (.15 + (near / self.most) ** .5) / (1 + (users or known) / 12000)       # half at 12,000 listeners

    def fits(self, g, star):
        """Is a country near the star's? 1: the same; a third: strangers."""
        if not g or not star or g == star:
            return 1.0
        return max(1 / 3, min(1.0, (self.kin.get(star) or {}).get(g, 0) * 5)) if self.kin else 1.0

    def genre(self, tags, among):
        """The country an artist belongs to by their tags, or None."""
        most, s = max(tags.values(), default=0) or 1, {}
        for t, n in tags.items():
            for g, w in (self.tags.get(t) or {}).items():
                if g in among and n > 0:
                    s[g] = s.get(g, 0) + w * (n / most) ** .5
        g = max(s, key=s.get, default=None)
        return g if g and s[g] >= .3 else None


class Settlers:
    def __init__(self, pick, taste, countries, file=None, web=None, rng=None):
        self.pick, self.taste, self.countries, self.file = pick, taste, set(countries), file
        self.web, self.rng, self.lock = web or Web(), rng or random.Random(), threading.RLock()
        self.d, self.wait = {"towns": {}, "none": [], "skips": {}}, 0.0
        try:
            if file:
                with open(file) as f:
                    d = json.load(f)
                self.d = {"towns": dict(d["towns"]), "none": list(d["none"]), "skips": dict(d["skips"])}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError) as e:
            log.warning("%s can't be read: %s", file, e)
        home = self.home()          # on the map since: a new map has them
        for i, t in list(self.d["towns"].items()):
            if t["k"] in home or t["g"] not in self.countries:
                del self.d["towns"][i]
            else:
                pick.settle(i, t)

    def home(self):
        """The artists of the mainland."""
        return {t["k"] for i, t in self.pick.towns.items() if not i.startswith("f-")}

    def save(self):
        if self.file:
            songs.write(self.file, json.dumps(self.d, ensure_ascii=False))

    # -- coming --

    def due(self, stars, now):
        """The star that may bring somebody now, or None. stars: artists'
        keys, the latest first."""
        here = list(self.d["towns"].values())
        if sum(now - t["at"] < 7 * 86400 for t in here) >= WEEK:
            return None
        n = {k: sum(t["from"] == k for t in here) for k in stars}
        open_ = [k for k in stars if n[k] < PER_STAR and k not in self.d["none"]]
        if not open_:
            return None
        k = min(open_, key=lambda k: n[k])          # min keeps the latest first
        day = sum(now - t["at"] < DAY for t in here)
        return k if day == 0 or day == 1 and n[k] == 0 else None    # a new star needn't wait

    def tick(self, stars, now):
        """Once a minute or so. stars: {key: name}, the latest first."""
        with self.lock:
            k = self.due(list(stars), now) if now > 1.7e9 and now >= self.wait else None    # the clock is set
        if not k:
            return None
        try:
            t = self.find(k, stars[k])
        except (OSError, ValueError, KeyError, TypeError, RuntimeError) as e:
            log.warning("settlers for %s: %s", stars[k], e)
            self.wait = now + 1800
            return None
        with self.lock:
            if not t:
                self.d["none"].append(k)
            else:
                i = "n-" + t["k"]
                self.d["towns"][i] = {**t, "from": k, "why": stars[k], "at": int(now)}
                self.pick.settle(i, self.d["towns"][i])
                log.info("settled: %s in %s, for %s", t["a"], t["g"], stars[k])
            self.save()
        return t

    def find(self, k, name):
        """Somebody new, near the artist k."""
        towns = [t for t in self.pick.towns.values() if t["k"] == k]
        mbid = next((t["mb"] for t in towns if t.get("mb")), None) or self.web.who(name)
        if not mbid:
            return None
        home = self.home() | {k}
        l = [(n, i, a, songs.key(a)) for n, (i, a) in enumerate(self.web.kin(mbid))]
        l = [x for x in l if x[3] not in home and "various artists" != x[2].lower()]
        if not l:
            return None
        users = self.web.users([x[1] for x in l])
        own = next((t["g"] for t in towns if t.get("g") in self.countries), None)
        tags = self.web.tags([x[1] for x in l])
        genre = {x[1]: self.taste.genre(tags.get(x[1]) or {}, self.countries) for x in l}
        best = sorted(l, key=lambda x: -self.taste.score(x[3], users.get(x[1])) * (1 - x[0] / 130) ** 1.5 * self.taste.fits(genre[x[1]], own))[:12]
        while best:         # one of the first four, the better the likelier
            x = best.pop(min(int(self.rng.expovariate(.9)), 3, len(best) - 1))
            g = genre[x[1]] or own
            t = {"k": x[3], "a": x[2], "g": g, "mb": x[1], "t": "", "uri": "", "img": "", "liked": []}
            if not g:
                continue
            got = self.pick.c.songs_of(t)
            if len(got) >= 3:       # Spotify's first is the best known: the introduction
                self.pick.found(x[3], got)
                return {**t, "t": got[0]["t"], "uri": got[0]["uri"], "img": got[0].get("img", "")}
        return None

    # -- leaving --

    def heard(self, i, seconds, length):
        """How long a town's song was listened to before the next one came."""
        with self.lock:
            t = self.d["towns"].get(i)
            if not t or t.get("gone"):
                return
            n = self.d["skips"].get(i, 0)
            if seconds >= 60 or length and seconds > length * .6:
                n = 0
            elif seconds < 30:
                n += 1
            if n == self.d["skips"].get(i, 0):
                return
            self.d["skips"][i] = n
            if n >= SKIPS and t["k"] not in self.pick.stars:
                t["gone"] = True
                self.pick.settle(i, t)
                log.info("left: %s", t["a"])
            self.save()

    def run(self, box):
        while True:
            time.sleep(60)
            stars = {}
            for s in list(box.items):
                a = (s.get("artist") or "").split(",")[0].strip()
                if a and songs.key(a) in self.pick.stars:
                    stars.setdefault(songs.key(a), a)
            try:
                self.tick(stars, time.time())
            except Exception:
                log.exception("settlers")
                self.wait = time.time() + 3600
