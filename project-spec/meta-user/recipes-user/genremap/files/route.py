#!/usr/bin/env python3
"""Serves the genre map and plays its route on the box.

    route.py FOLDER [PORT]      FOLDER: index.html, towns.json, covers/

It keeps the staging area, where the route is made and can still be changed.
A commit adds it to the tail of Spotify's queue, on whichever device plays:
Spotify's client can add there but not take away. It uses the installed
audiolib's code to search Spotify and to follow its client."""
import difflib, functools, importlib.machinery, importlib.util, json, logging, logging.handlers, os, re, signal, subprocess, sys, threading, time, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import living, nightly, shelf, songs, voyage

CTL = "/usr/bin/soloist-ctl"
MEMORY = os.path.expanduser("~/genre-map/memory.json")    # what was heard; stays over reboots
EXPEDITIONS = os.path.expanduser("~/genre-map/expeditions.json")
ROUTE = os.path.expanduser("~/genre-map/route.json")
COMING = os.path.expanduser("~/genre-map/festivals.json")
SETLISTFM = os.path.expanduser("~/genre-map/setlistfm.key")
SETTLERS = os.path.expanduser("~/genre-map/settlers.json")
FINDS = os.path.expanduser("~/genre-map/finds.db")
VOYAGES = os.path.expanduser("~/genre-map/voyages.json")
log = logging.getLogger("route")
MUTE = "Spotify didn't start that song: here is another"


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


@functools.lru_cache(5000)
def plain(s):
    return re.sub(r"[\W_]+", "", (s or "").lower())


class Seen(list):
    """What Spotify's client shows of its queue. For two seconds after each
    song change it shows ten songs, and never more than 80. Only when the songs
    of the playlist follow is it the whole queue."""
    whole = True


ENOUGH = 6      # songs of an artist, to begin with


class Busy(RuntimeError):
    """Spotify allows no more searches for now."""


class Client:
    """Spotify's client on the box. shelf: the songs known already."""

    def __init__(self, lib, known=None):
        self.shelf = known or shelf.Shelf()
        self.spotify, self.link = lib.Spotify(), lib.SpotifyLink(type("Stars", (), {"items": []})())
        self.spotify.start()
        # audiolib counts the searches, waits when Spotify says so, and keeps
        # some from the settlers: see its Searches
        self.link.who = lambda: "settlers" if threading.current_thread().name == "settlers" else "map"
        self._api, self.link.api = self.link.api, self.api
        self.renew = threading.Lock()       # of the login: by one at a time

    @property
    def quiet(self):
        """No searches before this time."""
        return self.link.searches.until()

    def spare(self):
        """How many searches the settlers may still do today."""
        return self.link.searches.spare("settlers")

    def api(self, method, path, *a, **k):
        if path == "/search" and self.quiet:
            raise Busy("no searches until %s" % time.strftime("%H:%M UTC", time.gmtime(self.quiet)))
        try:
            with self.renew:
                self.link.token()
            return self._api(method, path, *a, **k)
        except Exception as e:
            if type(e).__name__ == "LinkBusy":
                raise Busy(str(e))
            raise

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
        out = self.ctl("queue", "250")
        if out is None:
            return None
        l = re.findall(r"^\s*\d+\.\s*(\[queue\])?\s*(.+?)\s*$", out, re.M)
        q = Seen(t for mark, t in l if mark)
        q.whole = len(q) < len(l)
        return q

    def find(self, song, artist):
        """A song's address, or None if Spotify hasn't got it."""
        k = songs.key(artist)
        uri = self.shelf.uri(k, song["t"])
        if uri is None:
            uri = self.link.match({"title": song["t"], "artist": artist})[0] or ""
            self.shelf.put(k, [{"t": song["t"], "uri": uri}])
        return uri or None

    def songs_of(self, town):
        """More songs of the town's artist, from the shelf if it has some."""
        k = songs.key(town["a"])
        l = self.shelf.songs(k)
        if len(l) < shelf.LEAST and not self.shelf.looked(k):
            got = self.search(town)
            self.shelf.put(k, got, True)
            l = max(self.shelf.songs(k), [s for s in got if not self.shelf.bad(s["uri"])], key=len)      # the shelf's, unless it can't be written
        return l[:songs.KEEP]

    def search(self, town):
        """Spotify's songs of an artist. Known by a track of theirs, since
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
            who = who or next((a["id"] for x in got if x for a in x["artists"][:1] if plain(a["name"]) == plain(town["a"])), None)
            if not r or who and len(songs.sift(got, who)) >= ENOUGH:     # the second page is another search
                break
        return (songs.sift(got, who) if who else []) or self.by_albums(town["a"])

    def by_albums(self, name):
        """The search for songs gave nothing: a short name drowns in others
        (Arca in Arcane), or Spotify writes it a little differently. Then by
        the artist, and a song in turn from each of a few albums."""
        api = self.link.api
        l = [x for x in (api("GET", "/search", query={"q": name, "type": "artist", "limit": 5}).get("artists") or {}).get("items") or [] if x]
        a = plain(name)
        same = [x for x in l if plain(x["name"]) == a]
        like = [x for x in l if x not in same and len(a) >= 8 and difflib.SequenceMatcher(None, a, plain(x["name"])).ratio() >= .9]
        for x in (same + like)[:3]:
            rows = []
            for al in (api("GET", "/artists/%s/albums" % x["id"], query={"include_groups": "album,single", "limit": 5}).get("items") or [])[:4]:
                rows.append([{**t, "album": al} for t in api("GET", "/albums/%s/tracks" % al["id"], query={"limit": 10}).get("items") or [] if t])
            got = songs.sift([r[n] for n in range(10) for r in rows if n < len(r)], x["id"])
            if got:
                return got
        return []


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

    def sounds(self):
        """Does anything play, whatever the source? Yes, if it can't be told."""
        try:
            d = self.ask("/api/status")
            return d.get("state") in ("PLAYING", "TRANSITIONING") or bool(d["output"]["source"] or d["output"]["bypass"])
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return True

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
    """The songs to come. `songs` is the staging area, each with a state: new,
    found or missing, and "go" while it is being committed. `queue` holds those in
    Spotify's own queue, no longer ours to change, in the order they play."""

    def __init__(self, client, pick, file=None):
        self.c, self.pick, self.lock, self.file, self.saved = client, pick, threading.RLock(), file, 0
        self.songs, self.queue, self.rev, self.note = [], [], 0, ""
        self.playing, self.told, self.done = None, None, (None, None)
        self.counted, self.waits, self.cut = None, (None, 0), None
        self.busy, self.begun, self.fails, self.seen, self.look_at = False, [], 0, None, 0.0
        self.spawn = lambda f, *a: threading.Thread(target=f, args=a, daemon=True).start()
        self.born = time.monotonic()
        self.unsure = set()     # songs of a commit that a power cut or a crash ended
        self.taken_on = set()   # songs a finder is busy with
        self.stuck = set()      # songs that wait until Spotify allows a search again
        self.training = self.voyages = None
        self.settlers, self.last = None, None   # last: the town that plays, how far, how long
        self.air, self.air_at = None, 0.0       # the station that plays, when to look again
        self.trail, self.box, self.trips = [], None, Expeditions()     # trail: the towns of this route already behind us
        self.wake = threading.Event()
        if file and os.path.exists(file):
            try:
                with open(file) as f:
                    d = json.load(f)
                waiting = d["queue"] if "queue" in d else []
                l = [{**{k: s[k] for k in ("id", "a", "t", "uri", "img", "state")}, "night": s.get("night") or False} for s in waiting + d["songs"] if s["id"] in pick.towns]
                self.queue = [s for s in l if s["state"] in ("queued", "handed")]       # handed: written before there was a staging area
                self.songs = [s for s in l if s["state"] not in ("queued", "handed")]
                self.unsure = {s["id"] for s in d["songs"] if s.get("go")}
                self.done = tuple(d["done"])
                self.counted = self.done[0]
                self.trail = [i for i in d.get("trail", []) if i in pick.towns]
            except (OSError, ValueError, KeyError, TypeError) as e:
                log.warning("%s can't be read (%s): an empty route", file, e)
            self.rev = int(time.time())     # so that open pages look again

    def save(self):
        """A restart of the service goes on with the route."""
        with self.lock:
            if not self.file or self.saved == self.rev:
                return
            d = {"songs": self.songs, "queue": self.queue, "done": self.done, "trail": self.trail}
            songs.write(self.file, json.dumps(d))
            self.saved = self.rev

    def note_down(self):
        """Save, but a full disk doesn't stop a commit."""
        try:
            self.save()
        except OSError as e:
            say("save: %r", e)

    # -- what the page asks --

    def replace(self, wish, rev=None):
        """The staging area as the page wants it. rev: what the page had
        seen; a song committed or begun since isn't wanted again."""
        with self.lock:
            going = [s for s in self.songs if s.get("go")]
            new, no = list(going), {i for i, r in self.begun if rev is not None and r > rev} | {s["id"] for s in self.queue + going}
            for s in wish[:200]:
                i = str(s.get("id"))
                if i in no or self.voyages and i.startswith("v-") and not self.voyages.land(i, s) or i not in self.pick.towns:
                    continue
                no.add(i)
                new.append(next((x for x in self.songs if x["id"] == i), None) or
                           {"id": i, "a": self.pick.towns[i]["a"], "t": "", "uri": "", "img": "", "state": "new", "night": False})
                if new[-1]["state"] == "new" and i not in self.taken_on and not (self.training and self.training.due(i)):
                    p = self.pick.draw(i, False)        # known already: no waiting
                    if p and p.get("uri"):
                        self.found(new[-1], p)
            if new and not self.songs and not self.queue:       # a new route, not more of the last
                self.trail = []
            self.songs, self.note = new, ""
            self.rev += 1
        self.wake.set()

    @staticmethod
    def plays(st):
        """Is Spotify playing, on whatever device?"""
        return st.get("status") in ("playing", "buffering")

    def commit(self, ids=None):
        """The staging area goes to the tail of Spotify's queue; while Spotify
        doesn't play, the box starts. ids: what the page showed. Songs still
        looked for go as soon as they are found; missing ones stay."""
        with self.lock:
            if self.busy:
                return False
            go = [s for s in self.songs if s["state"] != "missing" and (ids is None or s["id"] in ids)]
            if not go and (not self.queue or self.plays(self.c.now())):
                return False
            for s in go:
                s["go"], s["late"] = True, s["state"] == "new"
            self.busy, self.note = True, ""
            self.rev += 1
        self.note_down()                # so that a restart knows of it
        self.spawn(self.deliver, go)
        return True

    def until(self, f, seconds):
        """Ask f until it says yes."""
        for _ in range(int(seconds / .5)):
            if f():
                return True
            time.sleep(.5)
        return bool(f())

    def moved(self, s, over):
        """A song is in Spotify's queue now."""
        with self.lock:
            if not any(x is s for x in self.songs):
                return              # somebody was quicker
            s.pop("go", None), s.pop("late", None)
            s.update(state="queued", over=over)
            self.songs = [x for x in self.songs if x is not s]
            self.queue.append(s)
            self.rev += 1
            self.begun = self.begun[-200:] + [(s["id"], self.rev)]

    def sought(self, s, seconds):
        """Wait for the finders. Is it found?"""
        self.until(lambda: s["state"] != "new" or s["id"] in self.stuck, seconds)
        return s["state"] == "found"

    def clear_up(self):
        """After a restart: which songs of the broken commit had arrived?
        They may show in the queue some seconds late. True: settled."""
        if not self.unsure:
            return True
        q = self.c.queued()
        if q is None:
            return False
        st = self.c.now()
        for s in [s for s in self.songs if s["id"] in self.unsure and s["state"] == "found"]:
            if self.among(s, q) or self.same(st, s):
                self.moved(s, None)
                self.unsure.discard(s["id"])
        if time.monotonic() - self.born > 9:
            self.unsure = set()
        return not self.unsure

    def deliver(self, go):
        """One at a time, so that a failure leaves the rest in staging."""
        sent, ok, mute = [], False, []      # mute: at which Spotify fell silent
        try:
            st, before, patience = self.c.now(), self.c.queued(), 25
            if before is None or not self.until(self.clear_up, 12):
                return
            go = [s for s in go if s["state"] != "queued"]
            start, over = not self.plays(st), st.get("uri")
            if start:
                if not st.get("active"):    # it would start on another device
                    if self.c.ctl("activate") is None:
                        return
                    self.until(lambda: self.c.now().get("active"), 4)
                self.air, self.air_at = None, time.monotonic() + 8      # Spotify takes over from a station
            fresh = start and bool(go) and not any(self.among(s, before) for s in self.queue)
            for s in go:
                if not self.sought(s, patience):
                    patience = 0 if s["state"] == "new" and s["id"] not in self.stuck else patience     # waited enough: only what is there
                    continue
                if s.pop("late", None):
                    self.note_down()        # which song it is wasn't known yet
                if fresh:                   # the first one starts the music
                    if self.c.ctl("play", s["uri"]) is None and not self.until(lambda: self.c.now().get("uri") == s["uri"], 3):
                        return
                    self.moved(s, None)
                    if not self.until(lambda: self.same(self.c.now(), s), 8) and self.silent(self.c.now()):
                        self.back(s, len(mute))     # a dead address: the next one, then
                        mute.append(s)
                        if len(mute) == 3:          # it's not the songs
                            return
                        continue
                    for x in mute:
                        self.another(x, True)
                    mute = []
                    fresh, start, over = False, False, self.c.now().get("uri")
                    continue
                if self.c.ctl("add-to-queue", s["uri"]) is None and (self.among(s, before) or not self.until(lambda: self.among(s, self.c.queued() or []) or self.same(self.c.now(), s), 8)):
                    return              # no answer, and it isn't there
                self.moved(s, over if sent or not start else self.c.now().get("uri"))
                sent.append(s)
            for x in mute:                          # nothing played: the song, or Spotify?
                self.another(x, False)
            ok = not mute and (not start or fresh or self.c.ctl("play") is not None)
        finally:
            try:
                self.taken(sent)
            except Exception as e:      # whatever happens, the next commit can go
                log.warning("commit: %r", e)
            with self.lock:
                left = [s for s in self.songs if s.pop("go", None)]
                for s in left:
                    s.pop("late", None)
                if not ok:
                    self.note = "Spotify didn't answer" + (": %d song%s still here" % (len(left), " is" if len(left) == 1 else "s are") if left else "") if left or not mute else MUTE
                self.busy, self.look_at = False, time.monotonic() + 10
                self.rev += 1
            self.wake.set()
            if go:
                log.info("committed: %d of %d", len(go) - len(left), len(go))

    @staticmethod
    def silent(st):
        """Told to play something that isn't there, Spotify stops altogether
        (seen on 29 December 2026)."""
        return bool(st.get("active") and st.get("connected", True) and not st.get("uri"))

    def back(self, s, at=0):
        """Not in Spotify's queue after all."""
        with self.lock:
            if any(x is s for x in self.queue):
                self.queue = [x for x in self.queue if x is not s]
                self.begun = [b for b in self.begun if b[0] != s["id"]]
                s.update(state="found", go=True)
                self.songs.insert(at, s)
                self.rev += 1

    def another(self, s, sure):
        """A song in staging whose address doesn't play: another by the artist."""
        with self.lock:
            log.warning("doesn't play: %s - %s", s["a"], s["t"])
            self.pick.dead(s["id"], s, sure)
            s.pop("go", None)
            s.update(state="new", t="", uri="", img="")
            self.rev += 1

    def taken(self, sent):
        """Spotify answers "ok" to anything: did the songs arrive? One that
        didn't gives way to another by the same artist, in staging."""
        def lost(sure=True):
            """sure: only those that certainly didn't arrive."""
            q = self.c.queued()
            if q is None:
                return []
            now, l = self.c.now(), [s for s in sent if s in self.queue]
            l = self.absent(l, q) if sure or len(q) >= 60 else [s for s in l if not self.among(s, q)]
            return [s for s in l if not self.same(now, s)]
        if not sent or self.until(lambda: not lost(False), 9):
            return
        with self.lock:
            l = lost()
            for s in reversed(l):
                log.warning("not taken: %s - %s", s["a"], s["t"])
                self.pick.dead(s["id"], s, len(l) < len(sent))      # others arrived: it's the address
                self.queue.remove(s)
                self.begun = [b for b in self.begun if b[0] != s["id"]]
                s.update(state="new", t="", uri="", img="")
                self.songs.insert(0, s)

    # -- the work --

    @staticmethod
    def among(s, queue):
        """Is the song in Spotify's queue? It may be written a little
        differently there: the artist and how the title begins will do, or
        the whole title."""
        t, a = plain(s["t"]), plain(s["a"])[:12]
        return not t and not a or any(a and a in x and t[:5] in x or len(t) > 3 and t in x for x in map(plain, queue))

    def absent(self, l, q):
        """Those of l that aren't in Spotify's queue q. If that isn't the whole
        queue, nothing is said about what comes after the last one seen.
        Seen means in its order, for a song out of sight can look like one in
        sight."""
        there = self.seen_of(l, q)
        return [s for n, s in enumerate(l) if n not in there and not self.among(s, q) and (there and n < there[-1] or getattr(q, "whole", True))]

    def seen_of(self, l, q):
        """Which of the songs l are in q, in the same order: their places."""
        there, at = [], 0
        for n, s in enumerate(l):
            p = next((p for p in range(at, len(q)) if self.among(s, q[p:p + 1])), None)
            if p is not None:
                there.append(n)
                at = p + 1
        return there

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
            s = next((x for x in self.songs if x["state"] == "new" and x["id"] not in self.taken_on), None)
            i = s["id"] if s else None
            if not i:
                return False
            self.taken_on.add(i)
        try:
            return self.seek(s, i)
        finally:
            self.taken_on.discard(i)

    def found(self, s, p):
        with self.lock:
            s.update({k: (p or {}).get(k, "") for k in ("t", "uri", "img")}, state="found" if p and p.get("uri") else "missing", night=(p or {}).get("night") or False)
            self.rev += 1

    def seek(self, s, i):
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
        self.found(s, p)
        self.note = self.note if self.note == MUTE else ""
        return True

    def look_known(self):
        """While Spotify allows no searches: songs whose address is known.
        The others wait, and those behind them go first."""
        with self.lock:
            for s in self.songs:
                if s["state"] == "new" and s["id"] not in self.stuck | self.taken_on:
                    p = self.pick.known(s["id"])
                    if not p:
                        self.stuck.add(s["id"])
                        self.rev += 1
                        continue
                    self.found(s, p)
                    self.note = self.note if self.note == MUTE else ""
                    self.rev += 1
                    return True
        return False

    def peek(self, i):
        """What a town would play, for the page's hint. Without a search:
        there are only so many a day."""
        if i not in self.pick.towns:
            return {}
        with self.lock:
            p = next((s for s in self.queue + self.songs if s["id"] == i and s["t"]), None) or self.pick.draw(i, False)
            if not p:
                return {"id": i}
        return {"id": i, "t": p["t"], "img": p.get("img", ""), "night": p.get("night") or False, "liked": any(songs.title(x["t"]) == songs.title(p["t"]) for x in self.pick.towns[i].get("liked") or [])}

    def step(self):
        """Once a second: follow what plays, here or on another device."""
        st = self.c.now()
        with self.lock:
            uri = st.get("uri")
            self.playing = st
            if uri and uri != self.told and st.get("status") == "playing" and st.get("title"):
                self.told = uri
                self.pick.heard(who(st.get("artist")), st["title"])
                self.rev += 1
            if uri != self.counted:
                self.counted = None
            i = next((i for i, s in enumerate(self.queue) if s.get("over") != uri and self.same(st, s)), None) if uri and not self.counted else None
            if i is not None and self.ahead(i, uri):
                i = None
            if i is not None:
                self.counted = uri      # once: the same song may be in the queue again
            if i is not None:           # ours has begun: it and those before it are behind us
                s = self.queue[i]
                if self.pick.shelf:
                    self.pick.shelf.fine(s["uri"])
                    if 0 < i < 3 and self.last and self.last[3] and self.last[2] >= self.last[3] - 5:
                        for x in self.queue[:i]:        # the last one played to its end, so nobody skipped these
                            log.warning("passed over: %s - %s", x["a"], x["t"])
                            self.pick.dead(x["id"], x, False)
                self.done = (uri, s["id"], s["night"])
                self.pick.heard(self.pick.towns[s["id"]]["k"], s["t"])
                self.rev += 1
                self.begun = self.begun[-200:] + [(s["id"], self.rev)]
                self.trail = (self.trail + [s["id"]])[-200:]
                self.queue = self.queue[i + 1:]
            if uri and self.done[0] == uri:
                self.playing = {**st, "id": self.done[1], "night": len(self.done) > 2 and self.done[2]}
            now = self.playing.get("id")
            if self.last and uri and uri != self.last[1]:
                if self.settlers and self.last[0]:
                    self.settlers.heard(self.last[0], self.last[2], self.last[3])
                if self.voyages and self.last[0]:
                    self.voyages.listened(self.last[0], self.last[2], self.last[3])
                self.last = None
            if now and st.get("position") is not None:
                self.last = (now, uri, st["position"], st.get("duration") or 0)
        self.compare(uri)

    def ahead(self, i, uri):
        """The song that plays is in our queue, but Spotify still has
        those before it to come: it was started by hand, and they aren't
        behind us."""
        q, l = self.c.queued(), self.queue
        if q is None:
            return self.waits[0] == uri     # no answer: as it was
        if len(self.seen_of(l, q)) <= len(self.seen_of(l[i + 1:], q)):
            return False
        self.waits = (uri, self.waits[1] + 1 if self.waits[0] == uri else 1)
        if self.waits[1] >= 5:          # not just a moment behind
            self.counted = uri
        return True

    def compare(self, uri):
        """Songs may leave Spotify's queue without us: cleared in its app, or
        played under another name. Gone twice in a row counts."""
        if not self.queue or self.busy or uri == self.seen and time.monotonic() < self.look_at:
            return
        self.seen, self.look_at = uri, time.monotonic() + 30
        q = self.c.queued()
        if q is None:
            return
        with self.lock:
            gone = self.absent(self.queue, list(q))
            if getattr(q, "whole", True) or not gone or len(q) >= 60:
                self.cut = None
            elif self.cut is None:
                self.cut = time.monotonic()
            if self.cut is None or time.monotonic() - self.cut < 40:    # longer than that: this is all
                gone = self.absent(self.queue, q)
            for s in self.queue:
                s["away"] = s.get("away", 0) + 1 if any(s is x for x in gone) else 0
            if any(s["away"] for s in self.queue):
                self.look_at = time.monotonic() + 4
            elif self.cut is not None:
                self.look_at = time.monotonic() + 10
            l = [s for s in self.queue if s["away"] < 2]
            if len(l) < len(self.queue):
                self.queue = l
                self.rev += 1

    def tidy(self):
        """Artists of a voyage that are no longer on the route."""
        if self.voyages:
            with self.lock:
                self.voyages.tidy({s["id"] for s in self.queue + self.songs} | {(self.playing or {}).get("id"), (self.last or (None,))[0]})

    def trip(self):
        """The whole route: what is behind us and what is to come."""
        with self.lock:
            return list(dict.fromkeys(self.trail + [s["id"] for s in self.queue + self.songs]))[:200]

    def tune(self, station):
        """Listen to a station. The route waits where it is."""
        if not self.box or not isinstance(station, str) or not re.fullmatch(r"\w{1,40}", station):
            return False
        self.box.tune(station)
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
                    "route": [{**{k: s[k] for k in ("id", "state", "t", "img", "night")}, "waits": s["state"] == "new" and s["id"] in self.stuck} for s in self.songs],
                    "queue": [{k: s[k] for k in ("id", "t", "img", "night")} for s in self.queue],
                    "busy": self.busy, "going": self.plays(self.playing or {}),
                    "playing": {k: p.get(k) for k in ("id", "title", "artist", "art", "uri", "status", "position", "duration", "active", "night", "radio", "station")}}

    def run(self):
        for _ in range(3):              # songs are looked for three at a time
            threading.Thread(target=self.finder, daemon=True).start()
        while True:
            self.once()
            time.sleep(1)

    def once(self):
        """A failure of one doesn't keep the others from running."""
        for f in (self.clear_up, self.step, self.tidy, self.save, self.pick.save, self.listen, self.stars):
            try:
                f()
            except Exception as e:
                say(f.__name__ + ": %r", e)

    def finder(self):
        while True:
            if not self.look():
                self.wake.wait(2)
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
            elif self.path == "/api/commit":
                ids = body.get("ids")
                r.commit([str(i) for i in ids[:200]] if isinstance(ids, list) else None)
            elif self.path == "/api/train" and r.training and isinstance(body.get("ids"), list):
                with r.lock:
                    on = {s["id"] for s in r.queue + r.songs}
                return self.answer(200, {"ids": r.training.choose([str(i) for i in body["ids"][:600]], on)})
            elif self.path == "/api/voyage" and r.voyages:
                if isinstance(body.get("slots"), list):     # others for some places of a course
                    got = r.voyages.others([(str(s.get("g")), str(s.get("to") or "")) for s in body["slots"][:60]], body.get("band"), body.get("without") or [])
                    got = got if got is None else {"stops": got}
                else:
                    got = r.voyages.chart(body.get("from"), body.get("to"), body.get("minutes"), body.get("band"))
                return self.answer(200 if got else 400, got or {"error": "no such voyage"})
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
        except (ValueError, AttributeError, TypeError):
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
    logging.getLogger("searches").addHandler(h)     # audiolib's count of them
    log.setLevel(logging.INFO)
    os.environ.setdefault("TZ", nightly.ZONE)
    time.tzset()
    folder, port = os.path.abspath(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 8099
    srv = ThreadingHTTPServer(("", port), Handler)
    srv.daemon_threads = True
    client = Client(load_audiolib(), shelf.Shelf(os.path.join(folder, "songs.db"), FINDS))
    towns = os.path.join(folder, "towns.json")
    was = os.stat(towns).st_mtime_ns
    with open(towns) as f:
        pick = songs.Songs(client, json.load(f), MEMORY, shelf=client.shelf)
    # before the route: it may lead to a settler, or a festival to come
    training = living.Training(pick, os.path.join(folder, "coming.json"), COMING, SETLISTFM)
    training.taste = taste = living.Taste(os.path.join(folder, "taste.json"))
    settlers = living.Settlers(pick, taste, {t["g"] for t in pick.towns.values() if t.get("g")}, SETTLERS)
    voyages = voyage.Voyages(pick, os.path.join(folder, "crew.json"), VOYAGES, taste)
    srv.folder, srv.route = folder, Route(client, pick, ROUTE)
    srv.route.box, srv.route.trips = Box(), Expeditions(EXPEDITIONS)
    srv.route.settlers, srv.route.training, srv.route.voyages = settlers, training, voyages
    threading.Thread(target=training.run, daemon=True).start()
    threading.Thread(target=settlers.run, name="settlers", args=(srv.route.box,), daemon=True).start()
    threading.Thread(target=nightly.Nightly(pick, srv.route.box.sounds, file=nightly.TRACE).run, name="nightly", daemon=True).start()
    threading.Thread(target=srv.route.run, daemon=True).start()
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    log.info("the map is on port %d", port)
    while not renewed(towns, was):
        time.sleep(5)
    while srv.route.busy:           # nothing is half committed
        time.sleep(1)
    log.info("a new map: starting again")
    with srv.route.lock:            # or half written
        srv.route.save()
        pick.save()
        leave()
        os.execv(sys.executable, [sys.executable, *sys.argv])   # the same process, for its pid file


if __name__ == "__main__":
    main()
