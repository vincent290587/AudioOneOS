#!/usr/bin/env python3
"""Plays the genre map's route on the box: a trial service, run from /tmp.

    python3 route.py FOLDER [PORT]      serves FOLDER (index.html, covers/)

It keeps the route and hands Spotify one song at a time, shortly before the
current one ends: Spotify's client can add to its queue but not take away,
so everything not handed over yet can still be changed. It uses the
installed audiolib's code to search Spotify and to follow its client."""
import importlib.machinery, importlib.util, json, logging, os, re, subprocess, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import songs

AHEAD = 30          # hand the next song over this long before the end (s)
CTL = "/usr/bin/soloist-ctl"
MEMORY = os.path.expanduser("~/genre-map/memory.json")    # what was heard; stays over reboots
log = logging.getLogger("route")


def load_audiolib(path="/usr/bin/audiolib"):
    sys.dont_write_bytecode = True
    loader = importlib.machinery.SourceFileLoader("audiolib_installed", path)
    m = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(m)
    return m


def who(artists):
    """The first artist, as build.py writes a town's key."""
    return re.sub(r"[\W_]+", "", (artists or "").split(",")[0].lower())


def plain(s):
    return re.sub(r"[\W_]+", "", (s or "").lower())


class Client:
    """Spotify's client on the box."""

    def __init__(self, lib):
        self.spotify, self.link = lib.Spotify(), lib.SpotifyLink(type("Stars", (), {"items": []})())
        self.spotify.start()

    def now(self):
        return self.spotify.status()

    def ctl(self, *a):
        r = subprocess.run([CTL, *a], capture_output=True, text=True, timeout=10)
        if r.returncode:
            log.warning("%s: %s", " ".join(a), r.stderr.strip())
        return r.stdout if r.returncode == 0 else None

    def queued(self):
        """The titles waiting in Spotify's queue, as "Title - Artist"."""
        return re.findall(r"^\s*\d+\.\s*\[queue\]\s*(.+?)\s*$", self.ctl("queue", "20") or "", re.M)

    def find(self, song, artist):
        return self.link.match({"title": song["t"], "artist": artist})[0]

    def songs_of(self, town):
        """More songs of the town's artist. Known by a track of theirs, since
        artists share names."""
        uri = next((x["uri"] for x in (town.get("liked") or []) + [town] if x.get("uri")), None) or self.find(town, town["a"])
        api, who = self.link.api, None
        if uri:
            l = api("GET", "/tracks/" + uri.rsplit(":", 1)[-1]).get("artists") or []
            who = next((a["id"] for a in l if plain(a["name"]) == plain(town["a"])), l[0]["id"] if l else None)
        got = []
        for off in (0, 10, 20):
            r = (api("GET", "/search", query={"q": 'artist:"%s"' % town["a"].replace('"', ""), "type": "track", "limit": 10, "offset": off}).get("tracks") or {}).get("items") or []
            got += r
            if not r:
                break
        if not who:
            who = next((a["id"] for x in got if x for a in x["artists"][:1] if plain(a["name"]) == plain(town["a"])), None)
        return songs.sift(got, who) if who else []


class Route:
    """The songs to come. Each has a state: new, found, missing, or handed
    (in Spotify's own queue, no longer ours to change)."""

    def __init__(self, client, pick, file=None):
        self.c, self.pick, self.lock, self.file, self.saved = client, pick, threading.RLock(), file, 0
        self.songs, self.dropped, self.rev, self.note, self.wanted = [], [], 0, "", []
        self.playing, self.held, self.told = None, 0.0, None
        self.wake = threading.Event()
        if file and os.path.exists(file):
            with open(file) as f:
                d = json.load(f)
            self.songs, self.dropped = d["songs"], d["dropped"]
            self.done = tuple(d["done"])
            self.rev = int(time.time())     # so that open pages look again

    def save(self):
        """A restart of the service goes on with the route."""
        with self.lock:
            if not self.file or self.saved == self.rev:
                return
            d = {"songs": self.songs, "dropped": self.dropped, "done": getattr(self, "done", (None, None))}
            self.saved = self.rev
            with open(self.file + ".new", "w") as f:
                json.dump(d, f)
            os.replace(self.file + ".new", self.file)

    # -- what the page asks --

    def replace(self, songs):
        now = self.c.now()
        with self.lock:
            handed = next((s for s in self.songs if s["state"] == "handed"), None)
            new = []
            for s in songs[:200]:
                i = str(s.get("id"))
                if i not in self.pick.towns or any(x["id"] == i for x in new) or handed and handed["id"] == i:
                    continue
                new.append(next((x for x in self.songs if x["id"] == i), None) or
                           {"id": i, "a": self.pick.towns[i]["a"], "t": "", "uri": "", "img": "", "state": "new"})
            if handed and now.get("uri") and self.same(now, handed):
                self.done = (now["uri"], handed["id"])     # it has just begun: let it play
            elif handed and any(x.get("id") == handed["id"] for x in songs):
                new.insert(0, handed)
            elif handed:                # too late to take it back: skip it when it comes
                self.dropped.append(handed)
            self.songs, self.note = new, ""
            self.rev += 1
        self.wake.set()

    def next(self):
        """Go on to the route's next song now."""
        st = self.c.now()
        going = st.get("active") and st.get("status") == "playing"
        with self.lock:
            s = self.ready()
            if not s and any(x["state"] == "new" for x in self.songs):
                self.note = "Still looking for the next song on Spotify"
                return False
            if not going:
                if not s:
                    return self.c.ctl("play") is not None
                if s["state"] == "handed":
                    return self.c.ctl("play") is not None and self.c.ctl("next") is not None
                if self.c.ctl("play", s["uri"]) is None:
                    return False
                s["state"], self.held = "handed", time.monotonic()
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
            if s["state"] == "new":
                return None
        return None

    def hand(self, s):
        """Give Spotify a song and see that it took it: it answers "ok" to
        anything."""
        n = len(self.c.queued())
        self.c.ctl("add-to-queue", s["uri"])
        for _ in range(10):
            q = self.c.queued()
            if len(q) > n or any(plain(s["t"])[:12] in plain(x) or plain(s["a"])[:12] in plain(x) for x in q):
                s["state"], self.held = "handed", time.monotonic()
                self.rev += 1
                log.info("handed over: %s - %s", s["a"], s["t"])
                return True
            time.sleep(.3)
        s["state"] = "missing"
        self.rev += 1
        log.warning("not taken: %s - %s (queue: %s)", s["a"], s["t"], q)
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
        with self.lock:
            s = next((x for x in self.songs if x["state"] == "new"), None)
            i = s["id"] if s else self.wanted.pop() if self.wanted else None
        if not i:
            return False
        try:
            for _ in range(4):          # the first may not be there: another
                p = self.pick.draw(i, True)
                if not p or p.get("uri") or not s:
                    break
                p["uri"] = self.c.find(p, self.pick.towns[i]["a"]) or ""
                if p["uri"]:
                    break
                self.pick.lost(i, p)
                p = None
        except Exception as e:      # the network, or Spotify: try again later
            log.warning("search for %s: %s", self.pick.towns[i]["a"], e)
            self.note = "Spotify's search doesn't answer" if s else ""
            time.sleep(5)
            return True
        if s:
            with self.lock:
                s.update({k: (p or {}).get(k, "") for k in ("t", "uri", "img")}, state="found" if p and p.get("uri") else "missing")
                self.note = ""
                self.rev += 1
        return True

    def peek(self, i):
        """What a town would play, for the page's hint."""
        if i not in self.pick.towns:
            return {}
        with self.lock:
            p = next((s for s in self.songs if s["id"] == i and s["t"]), None) or self.pick.draw(i, False)
            if not p:
                if i not in self.wanted:
                    self.wanted = self.wanted[-5:] + [i]
                self.wake.set()
                return {"id": i, "later": True}
        return {"id": i, "t": p["t"], "img": p.get("img", ""), "liked": any(songs.title(x["t"]) == songs.title(p["t"]) for x in self.pick.towns[i].get("liked") or [])}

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
            if i is not None:           # ours has begun: it and those before it are behind us
                self.playing = {**st, "id": self.songs[i]["id"]}
                self.done = (uri, self.songs[i]["id"])
                self.pick.heard(self.pick.towns[self.songs[i]["id"]]["k"], self.songs[i]["t"])
                self.songs = self.songs[i + 1:]
                self.rev += 1
            elif uri and getattr(self, "done", (None,))[0] == uri:
                self.playing = {**st, "id": self.done[1]}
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

    def state(self):
        with self.lock:
            p = self.playing or {}
            return {"rev": self.rev, "note": self.note,
                    "lately": self.pick.lately(),
                    "route": [{k: s[k] for k in ("id", "state", "t", "img")} for s in self.songs],
                    "playing": {k: p.get(k) for k in ("id", "title", "artist", "art", "uri", "status", "position", "duration", "active")}}

    def run(self):
        threading.Thread(target=self.finder, daemon=True).start()
        while True:
            try:
                self.step()
                self.save()
                self.pick.save()
            except Exception:
                log.exception("step")
            time.sleep(1)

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
                r.replace([s for s in body["songs"] if isinstance(s, dict)])
            elif self.path == "/api/next":
                r.next()
            elif self.path == "/api/pause":
                r.c.ctl("pause")
            elif self.path == "/api/resume":
                r.c.ctl("play")
            else:
                return self.answer(404, {"error": "not here"})
            self.answer(200, r.state())
        except (ValueError, AttributeError):
            self.answer(400, {"error": "bad request"})


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    folder, port = os.path.abspath(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 8099
    srv = ThreadingHTTPServer(("", port), Handler)
    srv.daemon_threads = True
    client = Client(load_audiolib())
    with open(os.path.join(folder, "towns.json")) as f:
        pick = songs.Songs(client, json.load(f), MEMORY)
    srv.folder, srv.route = folder, Route(client, pick, os.path.join(folder, "route.json"))
    threading.Thread(target=srv.route.run, daemon=True).start()
    log.info("the map is on port %d", port)
    srv.serve_forever()


if __name__ == "__main__":
    main()
