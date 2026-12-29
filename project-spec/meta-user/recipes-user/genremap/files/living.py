"""What grows on the map by itself. Settlers: artists who come to live near
the ones you starred.

A star brings up to three of them, one a day or so, seven a week at most.
They are chosen among those whom the star's listeners also love: the nearer to
your other artists the better, the more famous the worse. Who is skipped three
times in a row leaves for good.

Training: a festival to come. Its island fills as the line-up is announced;
training chooses artists of a line-up you haven't heard, nearest your taste
first, with the songs they play live these days."""
import json, logging, os, random, re, threading, time, urllib.error, urllib.parse, urllib.request
from collections import Counter
import lineups, songs

WEEK, PER_STAR, SKIPS = 7, 3, 3
DAY = 20 * 3600             # a "day" between two arrivals
log = logging.getLogger("route")
KIN = "https://labs.api.listenbrainz.org/similar-artists/json?"
HOW = "session_based_days_7500_session_300_contribution_5_threshold_10_limit_100_filter_True_skip_30"
CONTACT = " ( https://github.com/vincent290587/AudioOneOS )"      # they want to know whom to write to
LB, MB = "https://api.listenbrainz.org/1", "https://musicbrainz.org/ws/2/artist?"


class Web:
    """ListenBrainz and MusicBrainz: artists' names go out, nothing about you.
    Never more than one call a second, as they ask. When they are busy, even
    after a moment, they are left alone for half an hour, then longer."""
    pace, last = threading.Lock(), 0.0
    REST = 1800, 3600, 7200, 14400

    def __init__(self):
        self.rest, self.busy = 0.0, 0       # not before; how often in a row

    def ask(self, url, body=None):
        ours = "brainz.org/" in url
        if ours and time.monotonic() < self.rest:
            raise OSError("ListenBrainz is busy: not before %d min" % ((self.rest - time.monotonic()) // 60 + 1))
        r = urllib.request.Request(url, None if body is None else json.dumps(body).encode(),
                                   {"User-Agent": "genre-map/0.4" + (CONTACT if ours else ""), "Content-Type": "application/json", "Accept": "application/json"})
        for n in (2, 5, None):
            with Web.pace:
                time.sleep(max(0, Web.last + 1.1 - time.monotonic()))
                Web.last = time.monotonic()
            try:
                with urllib.request.urlopen(r, timeout=40) as f:
                    d = json.loads(f.read() or b"null")     # or a page for browsers: ValueError
                    self.busy = 0 if ours else self.busy
                    return d
            except urllib.error.HTTPError as e:
                if e.code < 500 and e.code != 429:
                    raise
                if not n or e.code not in (429, 503):
                    self.leave(ours)
                    raise
            except (OSError, ValueError):
                self.leave(ours)
                raise
            time.sleep(n)

    def leave(self, ours):
        if ours:
            self.rest = time.monotonic() + self.REST[min(self.busy, len(self.REST) - 1)]
            self.busy += 1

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

    def text(self, url):
        r = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; genre-map-experiment/0.3)", "Accept-Language": "nl,en"})
        with urllib.request.urlopen(r, timeout=30) as f:
            return f.read(3000000).decode("utf-8", "replace")

    def page(self, lang, title):
        """A Wikipedia page's text, or None if there is none."""
        r = self.ask("https://%s.wikipedia.org/w/api.php?action=query&prop=revisions&rvprop=content&rvslots=main&redirects=1&format=json&formatversion=2&titles=%s" % (lang, urllib.parse.quote(title)))
        p = r["query"]["pages"][0]
        return p["revisions"][0]["slots"]["main"]["content"] if p.get("revisions") else None

    def concerts(self, mbid, key):
        """The titles of each of the artist's last concerts, from setlist.fm."""
        r = urllib.request.Request("https://api.setlist.fm/rest/1.0/search/setlists?" + urllib.parse.urlencode({"artistMbid": mbid, "p": 1}),
                                   headers={"x-api-key": key, "Accept": "application/json", "User-Agent": "genre-map-experiment/0.3"})
        with urllib.request.urlopen(r, timeout=20) as f:
            l = json.loads(f.read()).get("setlist") or []
        return [[x["name"].split(" / ")[0].strip() for p in (c.get("sets") or {}).get("set", []) for x in p.get("song", []) if x.get("name") and not x.get("tape")] for c in l]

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
        self.d, self.wait = {"towns": {}, "none": [], "skips": {}, "poor": []}, 0.0     # poor: with hardly a song on Spotify
        try:
            if file:
                with open(file) as f:
                    d = json.load(f)
                self.d = {"towns": dict(d["towns"]), "none": list(d["none"]), "skips": dict(d["skips"]), "poor": list(d.get("poor") or [])}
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
        if not k or getattr(self.pick.c, "spare", lambda: 9)() < 3:      # not enough searches left for one: ask nobody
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
        l = [x for x in l if x[3] not in home and x[3] not in self.d["poor"] and "various artists" != x[2].lower()]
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
            with self.lock:         # when the searches run out here, it goes on after this one
                self.d["poor"] = self.d["poor"][-999:] + [x[3]]
                self.save()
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


class Training:
    """The festivals to come (coming.json, from the PC) and the training for
    any of the islands."""
    HOURS, MANY = 12, 8

    def __init__(self, pick, plan=None, file=None, key=None, web=None, rng=None):
        self.pick, self.file, self.key, self.web, self.rng = pick, file, key, web or Web(), rng or random.Random()
        self.lock, self.asking, self.taste, self.plan, self.d = threading.RLock(), threading.Lock(), Taste(), [], {}
        try:
            if plan:
                with open(plan) as f:
                    self.plan = [(str(x["festival"]), str(x["year"])) for x in json.load(f) if x["festival"] in lineups.PAGES]
        except (OSError, ValueError, KeyError, TypeError) as e:
            log.warning("%s: %s", plan, e)
        try:
            if file:
                with open(file) as f:
                    self.d = {i: dict(t) for i, t in json.load(f).items()}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, AttributeError, TypeError) as e:
            log.warning("%s can't be read: %s", file, e)
            self.d = {}
        isles = {self.isle(*p) for p in self.plan}
        for i, t in self.d.items():         # an island the new map has itself isn't ours any more
            if t.get("isle") in isles and i not in pick.towns:
                pick.settle(i, t)

    @staticmethod
    def isle(festival, year):
        return "f:" + festival + year       # as in page.html

    def save(self):
        if self.file:
            songs.write(self.file, json.dumps(self.d, ensure_ascii=False))

    # -- line-ups --

    def look(self, festival, year):
        """Read the line-up again. Returns (come, gone)."""
        own, pages, sure = [], {}, True
        try:
            if festival in lineups.SITES:
                own = lineups.site(festival, year, self.web.text(lineups.SITES[festival][0]))
        except (OSError, ValueError) as e:
            log.warning("the site of %s: %s", festival, e)
            sure = False
        for lang, t in lineups.titles(festival, year):
            try:
                w = self.web.page(lang, t)
                if w:
                    pages[t] = w
            except (OSError, ValueError, KeyError) as e:
                log.warning("Wikipedia, %s: %s", t, e)
                sure = False
        return self.update(festival, year, lineups.lineup(festival, year, pages, own), sure)

    def update(self, festival, year, names, sure=True):
        """names: {key: name}, all of the line-up as it is now. sure: every
        source answered, so who is missing may be cancelled."""
        isle, pre = self.isle(festival, year), "f-" + songs.key(festival) + year + "-"
        come, gone = [], []
        with self.lock:
            ours = {t["k"]: (i, t) for i, t in self.d.items() if t["isle"] == isle}
            here = [k for k, (i, t) in ours.items() if not t.get("gone")]
            # a page that lost most of its names is being edited, or read badly
            whole = sure and len(names) >= len(here) * .7
            for k, a in names.items():
                if k in ours:
                    i, t = ours[k]
                    t["missed"] = 0
                    if t.pop("gone", None):
                        come.append(a)
                    continue
                known = next((t for t in self.pick.towns.values() if t["k"] == k and t.get("liked")), None) or next((t for t in self.pick.towns.values() if t["k"] == k), {})
                i = pre + k
                self.d[i] = {"k": k, "own": True, "a": known.get("a", a), "isle": isle, "t": known.get("t", ""), "uri": known.get("uri", ""), "img": known.get("img", ""),
                             "mb": known.get("mb"), "liked": known.get("liked") or [], "at": int(time.time()), "missed": 0}
                come.append(a)
            for k in here if whole else []:
                i, t = ours[k]
                if k not in names:
                    t["missed"] = t.get("missed", 0) + 1
                    if t["missed"] >= 2:        # not there twice: cancelled
                        t["gone"] = True
                        gone.append(t["a"])
            for i, t in self.d.items():
                if t["isle"] == isle:
                    self.pick.settle(i, t)
            self.save()
        if come or gone:
            log.info("%s %s: %d new, %d gone", festival, year, len(come), len(gone))
        return come, gone

    def run(self):
        time.sleep(90)
        while True:
            for p in self.plan:
                try:
                    self.look(*p)
                except Exception as e:      # tomorrow is another day
                    log.warning("line-up of %s %s: %r", p[0], p[1], e)
                time.sleep(5)
            time.sleep(self.HOURS * 3600)

    # -- training --

    def choose(self, ids, on=()):
        """Some of the island's artists nobody has heard here yet: two of your
        own at most, the others by taste, with a little chance."""
        with self.pick.lock:
            l = [(i, self.pick.towns[i]) for i in dict.fromkeys(ids) if i in self.pick.towns and i not in on]
            heard = {k for k, m in self.pick.mem.items() if m["at"]}
            l = [(i, t) for i, t in l if not t.get("gone") and t["k"] not in heard]
            yours = [i for i, t in l if self.pick.liked(t)]
        near = lambda t: (self.taste.near.get(t["k"], (0, 0))[0] / self.taste.most) ** .5
        mine = set(self.rng.sample(yours, min(2, len(yours))))
        rest = sorted(((i, near(t) + self.rng.random() * .25) for i, t in l if i not in yours), key=lambda x: -x[1])[:self.MANY - len(mine)]
        got = [i for i, _ in rest] + sorted(mine)
        for i in yours:                     # the island has nobody else left
            if len(got) < self.MANY and i not in got:
                got.append(i)
        self.rng.shuffle(got)
        return got

    def live(self, i):
        """What an artist of a festival to come plays in concert these days.
        One question at a time: the sites ask for that."""
        with self.asking:
            if self.due(i):
                self.ask_live(self.d[i])

    def due(self, i):
        t = self.d.get(i)
        return bool(t and time.time() - t.get("asked", 0) >= 20 * 86400 and self.key and os.path.exists(self.key))

    def ask_live(self, t):
        try:
            with open(self.key) as f:
                key = f.read().strip()
            t["mb"] = t.get("mb") or self.web.who(t["a"])
            n, names = Counter(), {}
            for c in self.web.concerts(t["mb"], key) if t["mb"] else []:
                for x in {songs.title(s): s for s in c}.items():
                    n[x[0]] += 1
                    names.setdefault(*x)
            if n:
                t["live"] = [names[x] for x, _ in n.most_common(8)]
        except (OSError, ValueError, KeyError, TypeError) as e:
            log.warning("concerts of %s: %s", t["a"], e)
            t["asked"] = time.time() - 19 * 86400      # again tomorrow
            return
        t["asked"] = time.time()
        with self.lock:
            self.save()
