"""The real service (box/route.py) with a pretend Spotify, for test_page.mjs.

    python3 pretend_box.py PORT FOLDER

POST /test/... drives it: end (the song ends), stop (Spotify plays nowhere),
fresh (nothing in its queue), down, up, touch (a new page)."""
import json, logging, os, random, sys, threading, zlib
HERE = os.path.dirname(os.path.abspath(__file__)); TOP = os.path.dirname(HERE)
sys.path.insert(0, TOP + "/box"); sys.dont_write_bytecode = True
import living, route, songs, test_route, voyage
logging.disable(logging.ERROR)
f = test_route.Fake(); f.names["x"] = ("Radio song", "R"); T = json.load(open(sys.argv[2] + "/towns.json"))
for t in T.values():
    if t["a"] == "Magic Wands": t["uri"] = ""     # the one Spotify lacks
    t.pop("more", None); t.pop("uris", None)     # this Spotify is searched
    if t["uri"]: f.names[t["uri"]] = (t["t"], t["a"])
    for x in t["liked"]: f.names[x["uri"]] = (x["t"], t["a"])


def uri(x): return "spotify:track:%022d" % (zlib.crc32(x.encode()) + 10 ** 12)


def find(s, a):
    if a == "Magic Wands": return None
    u = uri(a + s["t"]); f.names[u] = (s["t"], a); return u


def more(t):
    if t["a"] == "Magic Wands": return []
    l = [{"t": '%s <img src=x onerror="document.title=\'broken\'"> %d' % (t["a"], n), "uri": uri(t["a"] + str(n)), "img": t["img"]} for n in range(4)]
    for x in l: f.names[x["uri"]] = (x["t"], t["a"])
    return l


f.find, f.songs_of = find, more


class Stars(route.Box):
    l, on = [], None

    def ask(self, path, body=None):
        if path == "/api/play":
            if body["radio"] == "fipmetal": raise OSError("no such station")
            Stars.on = body["radio"]; f.st["status"] = "paused"; return {"ok": True}
        if path == "/api/status":
            if f.st["status"] == "playing": Stars.on = None     # Spotify took over
            return {"state": "PLAYING", "radio": {"id": Stars.on, "name": "The " + Stars.on, "now": {"title": "On <i>air", "artist": "Somebody", "art": ""}}} if Stars.on else {"state": "STOPPED"}
        if path == "/api/star": Stars.l = [{"id": "1", "title": f.st["title"], "artist": f.st["artist"]}] + Stars.l
        if path == "/api/unstar": Stars.l = [i for i in Stars.l if i["id"] != body["id"]]
        return list(Stars.l)


def crew(file):
    """Made-up artists for the voyages: nine for each country, three for each border."""
    L = json.load(open(TOP + "/layout.json"))["g"]; near = lambda a, z: ((a[0] - z[0]) ** 2 + (a[1] - z[1]) ** 2) ** .5 < 1.02
    ways = {a: {b: .2 for b in L if a != b and near(L[a], L[b])} for a in L}; d = {}
    def one(name, g, band):
        l = [["%s song %d" % (name, n), uri(name + str(n))[14:], "", next(iter(g))] for n in range(3)]
        for t, u, _, _ in l: f.names["spotify:track:" + u] = (t, name)
        d[songs.key(name)] = {"a": name, "mb": name, "b": band, "g": g, "s": l}
    for a in ways:
        for n in range(27): one("Crew <i>%s %d" % (a, n), {a: 1}, voyage.BANDS[n % 3])
        for b in ways[a]:
            for n in range(3): one("Crew %s to %s %d" % (a, b, n), {a: 1, b: .9}, voyage.BANDS[n])
    json.dump({"ways": ways, "crew": d}, open(file, "w"))


S = [0]


def settle(who):
    """Somebody settles in dub, for the first artist there."""
    S[0] += 1; i = "n-new%d" % S[0]; songs_of_new = [{"t": "%s song %d" % (who, n), "uri": uri(who + str(n)), "img": ""} for n in range(4)]
    for x in songs_of_new: f.names[x["uri"]] = (x["t"], who)
    P[0].found("new%d" % S[0], songs_of_new); P[0].settle(i, {"k": "new%d" % S[0], "a": who, "g": "dub", "t": songs_of_new[0]["t"], "uri": songs_of_new[0]["uri"], "img": "", "liked": [], "why": "King <b>Tubby", "from": "x", "at": 1.8e9 + S[0]})


P, TR = [None], [None]


class Handler(route.Handler):
    down, page = False, 0

    def do_GET(self):
        if Handler.down: self.connection.close(); return
        if self.path == "/api/state": return self.answer(200, {**self.server.route.state(), "page": 1 + Handler.page})
        super().do_GET()

    def do_POST(self):
        if self.path == "/test/end": f.start(f.q.pop(0) if f.q else "x"); self.server.route.step(); return self.answer(200, {})
        if self.path == "/test/stop": f.st["status"] = "paused"; self.server.route.step(); return self.answer(200, {})
        if self.path == "/test/fresh":
            r = self.server.route; f.q.clear(); f.said.clear(); Stars.on = None; r.queue, r.air = [], None; f.start("x"); r.step(); r.rev += 1; return self.answer(200, {})
        if self.path == "/test/said": return self.answer(200, f.said)
        if self.path in ("/test/down", "/test/up"): Handler.down = self.path == "/test/down"; return self.answer(200, {})
        if self.path == "/test/settle": settle("Newcomer %d" % (S[0] + 1)); return self.answer(200, {})
        if self.path == "/test/leave": t = P[0].new["n-new%d" % S[0]]; t["gone"] = True; return self.answer(200, {})
        if self.path == "/test/lineup":
            n = int(self.headers.get("Content-Length") or 0); names = json.loads(self.rfile.read(n))["names"]; TR[0].update("Lowlands", "2027", {songs.key(a): a for a in names}); return self.answer(200, {})
        if self.path == "/test/touch": Handler.page += 1; return self.answer(200, {})
        if Handler.down: self.connection.close(); return
        super().do_POST()


if __name__ == "__main__":
    s = route.ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), Handler); s.daemon_threads = True; s.folder = sys.argv[2]
    P[0] = songs.Songs(f, T, None, random.Random(3)); s.route = route.Route(f, P[0]); TR[0] = s.route.training = living.Training(P[0], sys.argv[2] + "/coming.json", rng=random.Random(2))
    crew(sys.argv[2] + "/crew.json"); s.route.voyages = voyage.Voyages(P[0], sys.argv[2] + "/crew.json", rng=random.Random(4)); s.route.box = Stars()
    threading.Thread(target=s.route.run, daemon=True).start(); s.serve_forever()
