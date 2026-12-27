#!/usr/bin/env python3
"""Serves the genre map and plays its route on the box.

    route.py FOLDER [PORT]      FOLDER: index.html, towns.json, covers/

It keeps the route and hands Spotify one song at a time, shortly before the
current one ends: Spotify's client can add to its queue but not take away,
so everything not handed over yet can still be changed. It uses the
installed audiolib's code to search Spotify and to follow its client."""
import importlib.machinery, importlib.util, json, logging, logging.handlers, os, re, signal, subprocess, sys, threading, time, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import living, songs

AHEAD = 30          # hand the next song over this long before the end (s)
CTL = "/usr/bin/soloist-ctl"
MEMORY = os.path.expanduser("~/genre-map/memory.json")    # what was heard; stays over reboots
EXPEDITIONS = os.path.expanduser("~/genre-map/expeditions.json")
ROUTE = os.path.expanduser("~/genre-map/route.json")
COMING = os.path.expanduser("~/genre-map/festivals.json")
SETLISTFM = os.path.expanduser("~/genre-map/setlistfm.key")
SETTLERS = os.path.expanduser("~/genre-map/settlers.json")
log = logging.getLogger("route")


_said = {}


def say(text, *a):
    """A warning, the same one once a minute at most: the log is in memory."""
    now = time.monotonic()
    if now - _said.get(text, -99) > 60:
        _said[text] = now
        log.warning(text, *a)


def load_audiolib(path="/usr/bin/audiolib"):
    sys.dont_write_bytecode = True
    loader = importlib.machinery.SourceFileLoader("audiolib_installed", path)
    m = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(m)
    return m


def who(artists):
    """The first artist's key, as build.py writes it for the towns."""
    return songs.key((artists or "").split(",")[0])


def plain(s):
    return re.sub(r"[\W_]+", "", (s or "").lower())


class Busy(RuntimeError):
    """Spotify allows no more searches for now."""


class Client:
    """Spotify's client on the box."""

    def __init__(self, lib):
        self.spotify, self.link = lib.Spotify(), lib.SpotifyLink(type("Stars", (), {"items": []})())
        self.spotify.start()
        # Spotify allows an account a number of searches a day and then says
        # when to come back, hours later: until then don't ask
        self.quiet, self._api, self.link.api = 0.0, self.link.api, self.api

    def api(self, method, path, *a, **k):
        if path == "/search" and time.time() < self.quiet:
            raise Busy("no searches until %s" % time.strftime("%H:%M UTC", time.gmtime(self.quiet)))
        try:
            return self._api(method, path, *a, **k)
        except Exception as e:
            if path != "/search" or "HTTP 429" not in str(e):
                raise
            self.quiet = time.time() + (self.wait() if "QUOTA" in str(e) else 60)
            log.warning("Spotify: %s; no searches until %s", str(e)[:90], time.strftime("%H:%M UTC", time.gmtime(self.quiet)))
            raise Busy(str(e))

    def wait(self):
        """How long, in seconds: it's in the answer's header, which
        audiolib's code doesn't pass on."""
        try:
            urllib.request.urlopen(urllib.request.Request("https://api.spotify.com/v1/search?q=a&type=track&limit=1", headers={"Authorization": "Bearer " + self.link.token()}), timeout=15).close()
            return 60
        except urllib.error.HTTPError as e:
            t = e.headers.get("Retry-After") or ""
            return min(int(t), 86400) + 30 if t.isdigit() else 3600
        except Exception:
            return 3600

    def now(self):
        return self.spotify.status()

    def ctl(self, *a):
        try:
            r = subprocess.run([CTL, *a], capture_output=True, text=True, timeout=10)
        except (OSError, subprocess.TimeoutExpired) as e:
            say("%s: %s", a[0], e)
            return None
        if r.returncode:
            say("%s: %s", a[0], r.stderr.strip())
        return r.stdout if r.returncode == 0 else None

    def queued(self):
        """The titles waiting in Spotify's queue, as "Title - Artist"; None
        if its client doesn't answer."""
        out = self.ctl("queue", "20")
        return None if out is None else re.findall(r"^\s*\d+\.\s*\[queue\]\s*(.+?)\s*$", out, re.M)

    def find(self, song, artist):
        return self.link.match({"title": song["t"], "artist": artist})[0]

    def songs_of(self, town):
        """More songs of the town's artist. Known by a track of theirs, since
        artists share names."""
        uri = next((x["uri"] for x in (town.get("liked") or []) + [town] if x.get("uri")), None) or (self.find(town, town["a"]) if town["t"] else None)
        api, who = self.link.api, None
        if uri:
            l = api("GET", "/tracks/" + uri.rsplit(":", 1)[-1]).get("artists") or []
            who = next((a["id"] for a in l if plain(a["name"]) == plain(town["a"])), l[0]["id"] if l else None)
        got = []
        for off in (0, 10):
            r = (api("GET", "/search", query={"q": 'artist:"%s"' % town["a"].replace('"', ""), "type": "track", "limit": 10, "offset": off}).get("tracks") or {}).get("items") or []
            got += r
            if not r:
                break
        if not who:
            who = next((a["id"] for x in got if x for a in x["artists"][:1] if plain(a["name"]) == plain(town["a"])), None)
        return songs.sift(got, who) if who else []


class Box:
    """The box's own starred songs and radios, through its own page's API."""

    def __init__(self, url="http://127.0.0.1"):
        self.url, self.items, self.told = url, [], 0.0

    def ask(self, path, body=None):
        r = urllib.request.Request(self.url + path, None if body is None else json.dumps(body).encode(), {"Content-Type": "application/json"})
        with urllib.request.urlopen(r, timeout=6) as f:
            return json.loads(f.read() or b"null")

    def look(self):
        self.items = [i for i in self.ask("/api/starred") if isinstance(i, dict)]
        return self.items

    def tune(self, station):
        """Start a station. The box pauses Spotify for it, and stops it when
        Spotify plays again."""
        self.ask("/api/play", {"radio": station})

    def air(self):
        """The station that plays and its song, or None."""
        d = self.ask("/api/status")
        r = d.get("radio")
        if not r or d.get("state") not in ("PLAYING", "TRANSITIONING"):
            return None
        n = r.get("now") or {}
        return {"radio": r["id"], "station": r["name"], "title": n.get("title") or r["name"], "artist": n.get("artist") or "", "art": n.get("art") or "",
                "uri": "radio:%s:%s" % (r["id"], n.get("title") or ""), "status": "playing", "active": True}

    def entry(self, title, artist):
        """The star of a song, if it has one."""
        t, k = songs.title(title), who(artist)
        return next((i for i in self.items if songs.title(i.get("title")) == t and who(i.get("artist")) == k), None) if t else None


class Expeditions:
    """Routes kept by name: the towns, not the songs, so that travelling one
    again brings other songs."""

    def __init__(self, file=None):
        self.file, self.l, self.lock = file, [], threading.Lock()
        try:
            if file:
                with open(file) as f:
                    self.l = [{"name": str(e["name"]), "ids": [str(i) for i in e["ids"]], "at": int(e["at"])} for e in json.load(f)]
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError) as e:
            log.warning("%s can't be read: %s", file, e)
            try:
                os.replace(file, file + ".broken")      # saving mustn't write over it
            except OSError:
                pass

    def change(self, name, ids=None):
        """Keep the towns under a name, or without towns drop the name."""
        name = " ".join(str(name).split())[:60]
        if not name:
            return False
        with self.lock:
            l = [e for e in self.l if e["name"].lower() != name.lower()]
            if ids:
                l = ([{"name": name, "ids": ids, "at": int(time.time())}] + l)[:100]
            if self.file:
                songs.write(self.file, json.dumps(l, ensure_ascii=False))
            self.l = l
        return True


class Route:
    """The songs to come. Each has a state: new, found, missing, or handed
    (in Spotify's own queue, no longer ours to change)."""

    def __init__(self, client, pick, file=None):
        self.c, self.pick, self.lock, self.file, self.saved = client, pick, threading.RLock(), file, 0
        self.songs, self.dropped, self.rev, self.note = [], [], 0, ""
        self.playing, self.told, self.done = None, None, (None, None)
        self.eager, self.begun, self.later, self.fails, self.seen = False, [], 0.0, 0, None
        self.stuck = set()      # songs that wait until Spotify allows a search again
        self.training = None
        self.settlers, self.last = None, None   # last: the town that plays, how far, how long
        self.air, self.air_at = None, 0.0       # the station that plays, when to look again
        self.trail, self.box, self.trips = [], None, Expeditions()     # trail: the towns of this route already behind us
        self.wake = threading.Event()
        if file and os.path.exists(file):
            try:
                with open(file) as f:
                    d = json.load(f)
                self.songs = [{**{k: s[k] for k in ("id", "a", "t", "uri", "img", "state")}, "night": s.get("night") or False} for s in d["songs"] if s["id"] in pick.towns]
                self.dropped, self.done = list(d["dropped"]), tuple(d["done"])
                self.trail = [i for i in d.get("trail", []) if i in pick.towns]
            except (OSError, ValueError, KeyError, TypeError) as e:
                log.warning("%s can't be read (%s): an empty route", file, e)
            self.rev = int(time.time())     # so that open pages look again

    def save(self):
        """A restart of the service goes on with the route."""
        with self.lock:
            if not self.file or self.saved == self.rev:
                return
            d = {"songs": self.songs, "dropped": self.dropped, "done": self.done, "trail": self.trail}
            songs.write(self.file, json.dumps(d))
            self.saved = self.rev

    # -- what the page asks --

    def replace(self, wish, rev=None):
        """The route as the page wants it. rev: what the page had seen; a
        song that began since isn't wanted again."""
        now = self.c.now()
        with self.lock:
            handed = next((s for s in self.songs if s["state"] == "handed"), None)
            new, begun = [], {i for i, r in self.begun if rev is not None and r > rev}
            for s in wish[:200]:
                i = str(s.get("id"))
                if i in begun or i not in self.pick.towns or any(x["id"] == i for x in new) or handed and handed["id"] == i:
                    continue
                new.append(next((x for x in self.songs if x["id"] == i), None) or
                           {"id": i, "a": self.pick.towns[i]["a"], "t": "", "uri": "", "img": "", "state": "new", "night": False})
            if handed and now.get("uri") and self.same(now, handed):
                self.done = (now["uri"], handed["id"], handed["night"])     # it has just begun: let it play
            elif handed and any(x.get("id") == handed["id"] for x in wish):
                new.insert(0, handed)
            elif handed:                # too late to take it back: skip it when it comes
                self.dropped.append(handed)
            back = next((d for d in self.dropped if any(x["id"] == d["id"] for x in new)), None)
            if back and not any(x["state"] == "handed" for x in new):
                # wanted again while still in Spotify's queue: not a second time
                self.dropped.remove(back)
                new = [back] + [x for x in new if x["id"] != back["id"]]
            if new and not self.songs:          # a new route, not more of the last
                self.trail = []
            self.songs, self.note = new, ""
            self.eager = self.eager and bool(new)
            self.rev += 1
        self.wake.set()

    def next(self):
        """Go on to the route's next song now, also from a station."""
        self.air, self.air_at = None, time.monotonic() + 8     # Spotify takes over
        st = self.c.now()
        going = st.get("active") and st.get("status") == "playing"
        with self.lock:
            s = self.ready()
            if not s and any(x["state"] == "new" and x["id"] not in self.stuck for x in self.songs):
                self.eager = True       # go on as soon as it is found
                return False
            self.eager = False
            if not st.get("active") and (s or st.get("status") == "playing"):
                # another device has Spotify: without this the song would play there
                self.c.ctl("activate")
            if not going:
                if not s:
                    return self.c.ctl("play") is not None
                if s["state"] == "handed":
                    return self.c.ctl("play") is not None and self.c.ctl("next") is not None
                if self.c.ctl("play", s["uri"]) is None:
                    return False
                s["state"], s["over"] = "handed", st.get("uri")
                self.rev += 1
                return True
            if s and s["state"] != "handed" and not self.hand(s):
                return False
        return self.c.ctl("next") is not None

    # -- the work --

    def ready(self):
        """The next song that can play, or None while it's being looked for."""
        for s in self.songs:
            if s["state"] in ("handed", "found"):
                return s
            if s["state"] == "new" and s["id"] not in self.stuck:
                return None
        return None

    @staticmethod
    def among(s, queue):
        """Is the song in Spotify's queue?"""
        t, a = plain(s["t"])[:12], plain(s["a"])[:12]
        return any(t and t in plain(x) or a and a in plain(x) for x in queue)

    def hand(self, s):
        """Give Spotify a song and see that it took it: it answers "ok" to
        anything. If its client doesn't answer, try again later."""
        if time.monotonic() < self.later:
            return False
        before = self.c.queued()
        if before is None or self.c.ctl("add-to-queue", s["uri"]) is None:
            self.later = time.monotonic() + 5
            return False
        q = before
        for _ in range(10):
            q = self.c.queued() or []
            if len(q) > len(before) or self.among(s, q) and not self.among(s, before):
                s["state"], s["over"] = "handed", (self.playing or {}).get("uri")
                self.rev += 1
                log.info("handed over: %s - %s", s["a"], s["t"])
                return True
            time.sleep(.3)
        log.warning("not taken: %s - %s (queue: %s)", s["a"], s["t"], q)
        self.pick.lost(s["id"], s)
        s.update(state="new", t="", uri="", img="")     # another by the same artist
        self.rev += 1
        self.wake.set()
        return False

    def same(self, st, s):
        """Spotify may play another edition of a track, with its own uri."""
        if st.get("uri") == s["uri"]:
            return True
        a, b = plain(st.get("title")), plain(s["t"])
        return bool(a and b) and (a.startswith(b) or b.startswith(a)) and plain(s["a"])[:8] in plain(st.get("artist"))

    def look(self):
        """Choose one song and find it on Spotify; False if there was
        nothing to do."""
        if time.time() < getattr(self.c, "quiet", 0):
            return self.look_known()
        with self.lock:
            self.stuck = set()
            s = next((x for x in self.songs if x["state"] == "new"), None)
            i = s["id"] if s else None
        if not i:
            return False
        p, town = None, self.pick.towns[i]
        try:
            if self.training:
                self.training.live(i)
            for n in range(6):          # the first may not be there: another
                p = self.pick.draw(i, True, concert=n < 3)      # a concert Spotify lacks: any song
                if not p or p.get("uri") or not s:
                    break
                p["uri"] = self.c.find(p, town["a"]) or ""
                if p["uri"]:
                    break
                self.pick.lost(i, p)
                p = None
            self.fails = 0
        except Busy:
            return True             # with what is known, next time round
        except Exception as e:
            if re.search(r"HTTP 40[04]\b", str(e)):     # it's this question it doesn't like
                say("search for %s: %s", town["a"], e)
                if p:
                    self.pick.lost(i, p)
                else:                                   # no list of the artist's songs
                    self.pick.of(town["k"])["more"] = []
                return True
            # the network, or Spotify: again later, less and less often
            say("search: %s (%s)", e, town["a"])
            self.fails = min(self.fails + 1, 5)
            ended = re.search(r"not linked|expired or revoked", str(e))
            if s:
                self.note = "The box's link to Spotify has ended: renew it on the status page" if ended else "Spotify's search doesn't answer"
            time.sleep(2.5 * 2 ** self.fails)
            return True
        if s:
            with self.lock:
                s.update({k: (p or {}).get(k, "") for k in ("t", "uri", "img")}, state="found" if p and p.get("uri") else "missing", night=(p or {}).get("night") or False)
                self.note = ""
                self.rev += 1
        return True

    def look_known(self):
        """While Spotify allows no searches: songs whose address is known.
        The others wait, and those behind them go first."""
        with self.lock:
            for s in self.songs:
                if s["state"] == "new" and s["id"] not in self.stuck:
                    p = self.pick.known(s["id"])
                    if not p:
                        self.stuck.add(s["id"])
                        self.rev += 1
                        continue
                    s.update({k: p.get(k, "") for k in ("t", "uri", "img")}, state="found", night=p.get("night") or False)
                    self.note = ""
                    self.rev += 1
                    return True
        return False

    def peek(self, i):
        """What a town would play, for the page's hint. Without a search:
        there are only so many a day."""
        if i not in self.pick.towns:
            return {}
        with self.lock:
            p = next((s for s in self.songs if s["id"] == i and s["t"]), None) or self.pick.draw(i, False)
            if not p:
                return {"id": i}
        return {"id": i, "t": p["t"], "img": p.get("img", ""), "night": p.get("night") or False, "liked": any(songs.title(x["t"]) == songs.title(p["t"]) for x in self.pick.towns[i].get("liked") or [])}

    def step(self):
        """Once a second: follow what plays, hand over in time."""
        st = self.c.now()
        with self.lock:
            uri = st.get("uri")
            self.playing = st
            if uri and uri != self.told and st.get("status") == "playing" and st.get("title"):
                self.told = uri
                self.pick.heard(who(st.get("artist")), st["title"])
                self.rev += 1
            gone = next((d for d in self.dropped if self.same(st, d)), None) if uri else None
            i = next((i for i, s in enumerate(self.songs) if s["state"] == "handed" and self.same(st, s)), None) if uri else None
            waiting = next((n for n, s in enumerate(self.songs) if s["state"] == "handed"), None)
            if uri and i is None and (waiting is not None and self.songs[waiting].get("over") != uri or self.dropped and self.seen != uri):
                # another song: is what we gave still to come? Spotify may play
                # it under another name, or its queue was emptied
                q = self.c.queued()
                if q is not None:
                    self.dropped = [d for d in self.dropped if d is gone or self.among(d, q)]
                    if waiting is not None:
                        if self.among(self.songs[waiting], q):
                            self.songs[waiting]["over"] = uri
                        else:
                            i = waiting
                    self.seen = uri
            if i is not None:           # ours has begun: it and those before it are behind us
                self.playing = {**st, "id": self.songs[i]["id"], "night": self.songs[i]["night"]}
                self.done = (uri, self.songs[i]["id"], self.songs[i]["night"])
                self.pick.heard(self.pick.towns[self.songs[i]["id"]]["k"], self.songs[i]["t"])
                self.rev += 1
                self.begun = self.begun[-20:] + [(self.songs[i]["id"], self.rev)]
                self.trail = (self.trail + [self.songs[i]["id"]])[-200:]
                # those that wait for a search stay
                self.songs = [s for s in self.songs[:i] if s["state"] == "new" and s["id"] in self.stuck] + self.songs[i + 1:]
            elif uri and self.done[0] == uri:
                self.playing = {**st, "id": self.done[1], "night": len(self.done) > 2 and self.done[2]}
            now = self.playing.get("id") if st.get("active") else None
            if self.last and uri and uri != self.last[1]:
                if self.settlers and self.last[0]:
                    self.settlers.heard(self.last[0], self.last[2], self.last[3])
                self.last = None
            if now and st.get("position") is not None:
                self.last = (now, uri, st["position"], st.get("duration") or 0)
            if st.get("status") != "playing" or not st.get("active"):
                return
            s = self.ready()
            if gone:            # taken off the route after Spotify had it
                log.info("skipped: %s - %s", gone["a"], gone["t"])
                self.dropped.remove(gone)
                if s and s["state"] == "found":
                    self.hand(s)
                self.c.ctl("next")
                return
            left = (st.get("duration") or 0) - (st.get("position") or 0)
            if s and s["state"] == "found" and st.get("duration") and left < AHEAD:
                self.hand(s)

    def trip(self):
        """The whole route: what is behind us and what is to come."""
        with self.lock:
            return list(dict.fromkeys(self.trail + [s["id"] for s in self.songs]))[:200]

    def tune(self, station):
        """Listen to a station. The route waits where it is."""
        if not self.box or not isinstance(station, str) or not re.fullmatch(r"\w{1,40}", station):
            return False
        self.box.tune(station)
        self.eager = False
        self.air = {"radio": station, "station": "", "title": "", "artist": "", "art": "", "uri": "radio:" + station, "status": "playing", "active": True}
        self.air_at = time.monotonic() + 2
        self.rev += 1
        return True

    def listen(self):
        """Is a station on? Not asked while Spotify plays here."""
        p = self.playing or {}
        if p.get("active") and p.get("status") == "playing" and not self.air:
            return
        if self.box and time.monotonic() >= self.air_at:
            self.air_at = time.monotonic() + 4
            self.air = self.box.air()

    def star(self, title):
        """Star what plays, or take its star away. title: what the page
        showed, in case another song has begun."""
        p = self.air or self.playing or {}
        if not self.box or not p.get("title") or p["title"] != title:
            return False
        e = self.box.entry(p["title"], p.get("artist"))
        self.box.ask("/api/unstar" if e else "/api/star", {"id": e["id"]} if e else {})
        self.pick.star(self.box.look())
        return True

    def stars(self):
        """Now and then: songs are also starred on the box's own page."""
        if self.box and time.monotonic() - self.box.told > 20:
            self.box.told = time.monotonic()
            self.pick.star(self.box.look())

    def state(self):
        with self.lock:
            p = self.air or self.playing or {}
            n = sum(s["state"] == "new" and s["id"] in self.stuck for s in self.songs)
            return {"wait": {"until": int(self.c.quiet), "songs": n} if n else None, "world": self.pick.age(), "trips": [e["at"] for e in self.trips.l], "starred": bool(self.box and p.get("title") and self.box.entry(p["title"], p.get("artist"))),
                    "rev": self.rev, "note": self.note,
                    "lately": self.pick.lately(),
                    "route": [{k: s[k] for k in ("id", "state", "t", "img", "night")} for s in self.songs],
                    "playing": {k: p.get(k) for k in ("id", "title", "artist", "art", "uri", "status", "position", "duration", "active", "night", "radio", "station")}}

    def run(self):
        threading.Thread(target=self.finder, daemon=True).start()
        while True:
            self.once()
            time.sleep(1)

    def once(self):
        """A failure of one doesn't keep the others from running."""
        for f in (self.step, self.jump, self.save, self.pick.save, self.listen, self.stars):
            try:
                f()
            except Exception as e:
                say(f.__name__ + ": %r", e)

    def jump(self):
        """Next was asked for before the song was found."""
        if self.eager and (self.ready() or not self.songs):
            self.next()

    def finder(self):
        while True:
            if not self.look():
                self.wake.wait(5)
                self.wake.clear()


class Handler(BaseHTTPRequestHandler):
    TYPES = {".html": "text/html; charset=utf-8", ".jpg": "image/jpeg"}

    def log_message(self, *a):
        pass

    def answer(self, code, body, ctype="application/json", cache="no-store"):
        body = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        for k, v in (("Content-Type", ctype), ("Content-Length", str(len(body))), ("Cache-Control", cache)):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def ours(self):
        """Only by the box's address or a local name: a page elsewhere that
        makes its name point here can't use the player."""
        h = (self.headers.get("Host") or "").rsplit(":", 1)[0]
        return bool(re.fullmatch(r"[\d.]+|localhost|[\w-]+(\.local|\.lan|\.home)?", h))

    def do_GET(self):
        p = self.path.split("?")[0]
        if not self.ours():
            return self.answer(403, {"error": "wrong address"})
        if p == "/api/state":
            try:            # a new page makes the open ones reload
                page = int(os.stat(self.server.folder + "/index.html").st_mtime)
            except OSError:
                page = 0
            return self.answer(200, {**self.server.route.state(), "page": page})
        if p == "/api/world":
            return self.answer(200, self.server.route.pick.world())
        if p == "/api/trips":
            return self.answer(200, self.server.route.trips.l)
        if p == "/api/peek":
            return self.answer(200, self.server.route.peek(self.path.partition("?id=")[2]))
        p = "/index.html" if p == "/" else p
        if not re.fullmatch(r"/index\.html|/covers/[\w.-]+\.jpg", p):
            return self.answer(404, {"error": "not here"})
        try:
            with open(self.server.folder + p, "rb") as f:
                body = f.read()
        except OSError:
            return self.answer(404, {"error": "not here"})
        self.answer(200, body, self.TYPES[os.path.splitext(p)[1]], "max-age=86400" if "/covers/" in p else "no-cache")

    def do_POST(self):
        # json only: a form on another site can't send that without asking first
        if not self.ours() or self.headers.get("Content-Type", "").split(";")[0] != "application/json":
            return self.answer(403, {"error": "not from the map"})
        try:
            body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 200000)) or b"{}")
            r = self.server.route
            if self.path == "/api/route" and isinstance(body.get("songs"), list):
                rev = body.get("rev")
                r.replace([s for s in body["songs"] if isinstance(s, dict)], rev if isinstance(rev, int) else None)
            elif self.path == "/api/next":
                r.next()
            elif self.path == "/api/train" and r.training and isinstance(body.get("ids"), list):
                with r.lock:
                    on = {s["id"] for s in r.songs}
                return self.answer(200, {"ids": r.training.choose([str(i) for i in body["ids"][:600]], on)})
            elif self.path == "/api/radio":
                if not r.tune(body.get("id")):
                    return self.answer(400, {"error": "no such station"})
            elif self.path == "/api/star":
                if not r.star(body.get("title")):
                    return self.answer(409, {"error": "another song plays"})
            elif self.path == "/api/trips":
                if not r.trips.change(body.get("name") or "", None if body.get("drop") else r.trip()):
                    return self.answer(400, {"error": "a name, please"})
            else:
                return self.answer(404, {"error": "not here"})
            self.answer(200, r.state())
        except (ValueError, AttributeError):
            self.answer(400, {"error": "bad request"})
        except OSError as e:
            say("%s", e)
            self.answer(502, {"error": "that didn't work"})


def renewed(file, was):
    """Is there a new version of the file, written to its end?"""
    try:
        t = os.stat(file).st_mtime_ns
    except OSError:
        return False
    if t == was:
        return False
    try:
        with open(file) as f:
            return bool(json.load(f))
    except (OSError, ValueError):
        return False


def leave():
    """Take our helpers along (audiolib's code listens to Spotify's client
    through one): they would stay behind."""
    me = str(os.getpid())
    for p in filter(str.isdigit, os.listdir("/proc")):
        try:
            with open("/proc/%s/stat" % p) as f:
                if f.read().rsplit(")", 1)[1].split()[1] != me:
                    continue
            os.kill(int(p), signal.SIGTERM)
            os.waitpid(int(p), 0)
        except (OSError, IndexError):
            pass


def main():
    def stop(*_):
        leave()
        os._exit(0)
    signal.signal(signal.SIGTERM, stop)
    if os.path.exists("/dev/log") and not sys.stderr.isatty():
        h = logging.handlers.SysLogHandler("/dev/log")
        h.setFormatter(logging.Formatter("genremap: %(message)s"))
    else:
        h = logging.StreamHandler()
        h.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    log.addHandler(h)
    log.setLevel(logging.INFO)
    folder, port = os.path.abspath(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 8099
    srv = ThreadingHTTPServer(("", port), Handler)
    srv.daemon_threads = True
    client = Client(load_audiolib())
    towns = os.path.join(folder, "towns.json")
    was = os.stat(towns).st_mtime_ns
    with open(towns) as f:
        pick = songs.Songs(client, json.load(f), MEMORY)
    # before the route: it may lead to a settler, or a festival to come
    training = living.Training(pick, os.path.join(folder, "coming.json"), COMING, SETLISTFM)
    training.taste = taste = living.Taste(os.path.join(folder, "taste.json"))
    settlers = living.Settlers(pick, taste, {t["g"] for t in pick.towns.values() if t.get("g")}, SETTLERS)
    srv.folder, srv.route = folder, Route(client, pick, ROUTE)
    srv.route.box, srv.route.trips = Box(), Expeditions(EXPEDITIONS)
    srv.route.settlers, srv.route.training = settlers, training
    threading.Thread(target=training.run, daemon=True).start()
    threading.Thread(target=settlers.run, args=(srv.route.box,), daemon=True).start()
    threading.Thread(target=srv.route.run, daemon=True).start()
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    log.info("the map is on port %d", port)
    while not renewed(towns, was):
        time.sleep(5)
    log.info("a new map: starting again")
    with srv.route.lock:            # nothing is half handed over or half written
        srv.route.save()
        pick.save()
        leave()
        os.execv(sys.executable, [sys.executable, *sys.argv])   # the same process, for its pid file


if __name__ == "__main__":
    main()
