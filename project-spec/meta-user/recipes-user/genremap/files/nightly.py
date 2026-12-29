"""The box fills its own song list at night: the most played songs of artists it
knows few of, then what is oldest again. It asks ListenBrainz, never Spotify.

Only from 3 to 5, when nothing plays; the PC's collectors keep out of those hours
(collect_lib.py), for the two count as one for ListenBrainz. What it learns goes into finds.db."""
import http.client, json, logging, os, random, time, traceback, urllib.error, urllib.parse, urllib.request
import shelf, songs
from living import CONTACT, LB, MB, Web

FROM, TO = 3, 5             # o'clock, local time
MOST = 500                  # artists a night
OLD = 90 * 86400            # ask again after this long (s)
SONGS, PLAIN = 15, 6        # an artist's songs to ask for; so many plain editions will do
PAUSES = 5, 10, 30, 60, 120, 240, 480, 960, 1800        # s, when they are busy (user)
TOKEN = os.path.expanduser("~/genre-map/listenbrainz.token")
OFF = os.path.expanduser("~/genre-map/nightly.off")     # there: no such nights
TRACE, FULL = os.path.expanduser("~/genre-map/nightly.log"), 500000      # each night in full; stays over reboots
ZONE = "CET-1CEST,M3.5.0,M10.5.0/3"     # the image has no zoneinfo; as in tvscreen.conf
LABS = "https://labs.api.listenbrainz.org/"
log = logging.getLogger("route")


class Stop(Exception):
    """Music plays, it is five o'clock, or they stayed busy."""


def top(rows, mbid):
    """[title, album, recording, "release/cover"], the most played first, plain
    editions only if there are enough. rows: ListenBrainz' top recordings"""
    out = {}
    for x in rows or []:
        if not x.get("recording_name") or (x.get("artist_mbids") or [mbid])[0] != mbid:
            continue            # as a guest
        out.setdefault(songs.title(x["recording_name"]), [x["recording_name"], x.get("release_name") or "", x["recording_mbid"],
                       "%s/%s" % (x["caa_release_mbid"], x["caa_id"]) if x.get("caa_id") and x.get("caa_release_mbid") else ""])
        if len(out) >= 3 * SONGS:
            break
    l = list(out.values())
    plain = [s for s in l if not songs.ODD.search(s[0])]
    return (plain if len(plain) >= PLAIN else l)[:SONGS]


class Later(Exception):
    """MusicBrainz rests. ListenBrainz can go on meanwhile."""


class Site:
    def __init__(self):
        self.step, self.fine, self.shed, self.busy, self.until = 0, 0, 0, 0, -1e9     # busy: how often; until: it rests


class Calm(Web):
    """As Web, but it has the time: when they are busy it rests, longer each
    time, and asks the same again. go: raises Stop when the night is over."""

    def __init__(self, go, token="", trace=lambda *a: None):
        super().__init__()
        self.go, self.token, self.trace = go, token, trace
        self.anew()

    def anew(self):
        self.lb, self.mb = Site(), Site()

    def rest_for(self, s):
        end = time.monotonic() + s
        while time.monotonic() < end:
            self.go()
            time.sleep(max(.1, min(5, end - time.monotonic())))

    def ask(self, url, body=None):
        """What it says; None: nothing there (404)"""
        r = urllib.request.Request(url, None if body is None else json.dumps(body).encode(),
                                   {"User-Agent": "genre-map/0.4" + CONTACT, "Content-Type": "application/json", "Accept": "application/json"})
        if self.token and url.startswith(LB + "/"):
            r.add_unredirected_header("Authorization", "Token " + self.token)
        site = self.mb if url.startswith(MB) else self.lb
        while True:
            self.go()
            if time.monotonic() < site.until:
                raise Later
            with Web.pace:
                time.sleep(max(0, Web.last + 1.1 - time.monotonic()))
                Web.last = time.monotonic()
            wait = 0
            try:
                with urllib.request.urlopen(r, timeout=40) as f:
                    d = json.loads(f.read() or b"null")         # or a page for browsers: ValueError
                    left, again = f.headers.get("X-RateLimit-Remaining"), f.headers.get("X-RateLimit-Reset-In")
                site.fine, site.shed = site.fine + 1, 0
                if site.fine >= 30:         # really over, not just one that slipped through
                    site.step = 0
                if (left or "").isdigit() and int(left) < 3:    # before they have to say no
                    self.rest_for(min(60, seconds(again) or 2))
                return d
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    return None
                if e.code != 429 and e.code < 500:
                    raise
                if e.headers.get("X-RateLimit-Who") in ("global", "search-shed") and site.shed < 5:
                    site.shed += 1          # MusicBrainz is full and lets some in by chance
                    self.trace("%s turned us away by chance, %d in a row", r.host, site.shed)
                    self.leave_be(site, 5 * 2 ** site.shed)
                    continue
                wait, why = seconds(e.headers.get("Retry-After") or e.headers.get("X-RateLimit-Reset-In")), "HTTP %d" % e.code
            except (OSError, http.client.HTTPException) as e:
                why = repr(e)[:100]
            except ValueError:
                why = "a page for browsers"
            site.busy += 1
            if site.step >= len(PAUSES):
                if site is self.lb:
                    raise Stop("ListenBrainz stayed busy")
                self.leave_be(site, 86400)
            site.fine, s = 0, max(PAUSES[site.step], min(wait, 7200))
            site.step += 1
            self.trace("%s is busy (%s): resting %d s", r.host, why, s)
            self.leave_be(site, s)

    def leave_be(self, site, s):
        if site is self.mb:
            site.until = time.monotonic() + s
            raise Later
        self.rest_for(s)


def seconds(s):
    try:
        return max(0.0, float(s or 0))
    except ValueError:
        return 0.0


class Nightly:
    def __init__(self, pick, playing, web=None, token=TOKEN, off=OFF, file=None):
        """playing: does anything sound on the box?"""
        self.pick, self.shelf, self.playing, self.token, self.off = pick, pick.shelf, playing, token, off
        self.web, self.told, self.over, self.heard, self.seen = web, None, None, -1e9, -1e9     # told, over: the night of
        self.file, self.noise = file, None

    def trace(self, text, *a):
        """A line in the night's own log."""
        if not self.file:
            return
        try:
            if os.path.exists(self.file) and os.path.getsize(self.file) > FULL:
                os.replace(self.file, self.file + ".1")
            with open(self.file, "a") as f:
                f.write(time.strftime("%Y-%m-%d %H:%M:%S ", time.localtime(time.time())) + text % a + "\n")
        except OSError as e:
            log.warning("%s: %s", self.file, e)

    # -- when --

    def night(self):
        """When this night began (s), or None: it is day."""
        now = int(time.time())
        t = time.localtime(now)
        return now - (t.tm_hour - FROM) * 3600 - t.tm_min * 60 - t.tm_sec if now > 1.7e9 and FROM <= t.tm_hour < TO else None

    def sounds(self):
        """Music now, or in the last ten minutes? Looked at every five seconds at most."""
        now = time.monotonic()
        if now - self.seen >= 5:
            self.seen = now
            if self.playing():
                self.heard = now
        return now - self.heard < 600

    def go(self):
        if self.night() is None:
            raise Stop("it is %d o'clock" % TO)
        if self.sounds():
            raise Stop("music")
        if os.path.exists(self.off):
            raise Stop("switched off")

    # -- what --

    def artists(self, now):
        """[(key, name, id or None)] to ask about: those with a dead address first,
        then those with few songs, then the longest ago; equals by chance, so that nobody stands in the way every night."""
        with self.pick.lock:
            who = {}
            for t in self.pick.towns.values():
                if not t.get("gone"):
                    a = who.setdefault(t["k"], [t["a"], None])
                    a[1] = a[1] or t.get("mb")
        asked, have = self.shelf.asked(), self.shelf.count()
        broken, new, few, old = self.shelf.broken(), [], [], []
        for k, (a, mb) in who.items():
            at, was = asked.get(k, (0, None))
            n, first = have.get(k, (0, 0))
            if broken.get(k, 0) > at:       # an address was given up: is there another?
                new.append((0, n, random.random(), k, a, mb or was))
            elif n < shelf.LEAST:
                if now - at >= shelf.AGAIN:
                    few.append((at, n, random.random(), k, a, mb or was))
            elif now - (at or first) >= OLD:
                old.append((at or first, n, random.random(), k, a, mb or was))
        return [x[3:] for x in new + sorted(few, key=lambda x: x[:3]) + sorted(old, key=lambda x: x[:3])]

    def addresses(self, l, by):
        """l: [title, album, recording, ...] -> {title: [Spotify's ids]}, for those that have one"""
        out = {}
        if by == "recording":
            names = {s[2]: songs.title(s[0]) for s in l}
            for x in (self.web.ask(LABS + "spotify-id-from-mbid/json", [{"recording_mbid": i} for i in names]) if l else None) or []:
                if x.get("spotify_track_ids") and x.get("recording_mbid") in names:
                    out[names[x["recording_mbid"]]] = x["spotify_track_ids"]
        else:
            names = {songs.title(s[0]) for s in l}
            for x in (self.web.ask(LABS + "spotify-id-from-metadata/json", [{"artist_name": by, "release_name": s[1], "track_name": s[0]} for s in l]) if l else None) or []:
                n = songs.title(x.get("track_name"))
                if x.get("spotify_track_ids") and n in names and songs.key(x.get("artist_name")) == songs.key(by):
                    out[n] = x["spotify_track_ids"]
        return out

    def one(self, k, a, mb, now):
        """Ask about an artist. Returns (new songs, changed addresses)"""
        mb = mb or self.web.who(a)
        l = top(self.web.ask(LB + "/popularity/top-recordings-for-artist/" + urllib.parse.quote(mb)), mb) if mb else []
        have = self.shelf.rows(k, True)
        ids = self.addresses(l, "recording")
        # and by name: what has no address by its recording, and old ones that aren't among the most played
        known = {songs.title(s[0]) for s in l}
        rest = [s for s in l if songs.title(s[0]) not in ids]
        rest += [[x[0], "", None, x[2]] for n, x in have.items() if n not in known and not x[1] and not x[4]]        # it didn't play
        rest += [[x[0], "", None, x[2]] for n, x in have.items() if n not in known and x[1] and x[5] != "box" and now - x[4] >= OLD][:50]
        ids.update(self.addresses(rest, a))
        ids = {n: [i for i in l if not self.shelf.bad(i)] for n, l in ids.items()}
        self.told_of = "%s, %d titles, %d of %d with an address" % ("id " + mb[:8] if mb else "nobody knows who", len(l), sum(bool(ids.get(songs.title(s[0]))) for s in l), len(l))
        rank = {songs.title(s[0]): r for r, s in enumerate(l)}
        got = []
        for s in l + [s for s in rest if s[2] is None]:
            n = songs.title(s[0])
            was = have.get(n)
            if ids.get(n) and not (was and was[1] and (was[5] == "box" or was[1] in ids[n])):     # the box asked Spotify itself; or it is still right
                got.append((n, s[0], ids[n][0], s[3], rank[n] if n in rank else was[3]))
        self.shelf.learn(k, got, mb)
        new = sum(not (have.get(g[0]) or (0, 0))[1] for g in got)
        return new, len(got) - new

    def once(self):
        """The night's work, or what is left of it."""
        start = self.night()
        if start is None or os.path.exists(self.off):
            return
        try:
            with open(self.token) as f:
                token = f.read().strip()
        except OSError:
            token = ""
        if not token or not self.shelf.finds:
            if self.told != start:
                self.told = start
                log.info("nightly: %s", "no place for songs" if token else "no ListenBrainz token")
            return
        if self.sounds():
            if self.noise != start:
                self.noise = start
                self.trace("music plays, or did in the last ten minutes: waiting")
            return
        self.web = self.web or Calm(self.go, trace=self.trace)
        self.web.token = token
        self.web.anew()
        n = new = changed = 0
        todo = self.artists(time.time())
        left = MOST - self.shelf.asked_since(start)
        why = "nothing left" if len(todo) <= left else "enough for a night"
        self.trace("begins: %d artists due, %d of them first who they are; %d may be asked tonight", len(todo), sum(not x[2] for x in todo), max(0, left))
        try:
            wait = todo[:max(0, left)]
            while wait:
                self.go()
                rests = self.web.mb.until - time.monotonic()
                x = next((x for x in wait if x[2] or rests <= 0), None)     # who it is, is known; or can be asked
                if not x:
                    if rests > 7200:
                        raise Stop("MusicBrainz stayed busy")
                    self.web.rest_for(rests)
                    continue
                k, a, mb = x
                try:
                    x = self.one(k, a, mb, time.time())
                except Later:
                    continue
                except (urllib.error.HTTPError, ValueError, KeyError, TypeError, AttributeError) as e:
                    if getattr(e, "code", 0) in (401, 403):
                        raise                   # the token: it's the same for all
                    log.warning("nightly: %s: %r", a, e)
                    self.trace("%s: an odd answer: %r", a, e)
                    self.shelf.learn(k, [], mb)     # not again tomorrow
                    x = 0, 0
                else:
                    self.trace("%s: %s, %d songs added, %d changed", a, self.told_of, *x)
                wait = [y for y in wait if y[0] != k]
                n, new, changed = n + 1, new + x[0], changed + x[1]
        except Stop as e:
            why = str(e)
        except urllib.error.HTTPError as e:
            why = "ListenBrainz refuses the token (%d)" % e.code
        if n or why not in ("music", "nothing left"):
            end = ("%d artists asked, %d songs added, %d addresses changed; %d to go; busy: ListenBrainz %d, MusicBrainz %d times; %s", n, new, changed, len(todo) - n, self.web.lb.busy, self.web.mb.busy, why)
            log.info("nightly: " + end[0], *end[1:])
            self.trace("ends: " + end[0], *end[1:])
        return why

    def run(self):
        while True:
            time.sleep(60)
            try:
                if self.night() is not None and self.night() != self.over:
                    why = self.once()
                    if why and why not in ("music", "switched off"):
                        self.over = self.night()        # for tonight
            except Exception:
                log.exception("nightly")
                self.trace("broke off: %s", traceback.format_exc())
                self.over = self.night()
