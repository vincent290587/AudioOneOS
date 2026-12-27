"""The real service (box/route.py) with a pretend Spotify, for test_page.mjs.

    python3 pretend_box.py PORT FOLDER

POST /test/... drives it: end (the song ends), down, up, touch (a new page)."""
import json, logging, os, random, sys, threading, zlib
HERE = os.path.dirname(os.path.abspath(__file__)); TOP = os.path.dirname(HERE)
sys.path.insert(0, TOP + "/box"); sys.dont_write_bytecode = True
import route, songs, test_route
logging.disable(logging.ERROR)
f = test_route.Fake(); f.names["x"] = ("Radio song", "R"); T = json.load(open(sys.argv[2] + "/towns.json"))
for t in T.values():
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


class Handler(route.Handler):
    down, page = False, 0

    def do_GET(self):
        if Handler.down: self.connection.close(); return
        if self.path == "/api/state": return self.answer(200, {**self.server.route.state(), "page": 1 + Handler.page})
        super().do_GET()

    def do_POST(self):
        if self.path == "/test/end": f.st["position"] = 199; self.server.route.step(); f.start(f.q.pop(0) if f.q else "x"); self.server.route.step(); return self.answer(200, {})
        if self.path in ("/test/down", "/test/up"): Handler.down = self.path == "/test/down"; return self.answer(200, {})
        if self.path == "/test/touch": Handler.page += 1; return self.answer(200, {})
        if Handler.down: self.connection.close(); return
        super().do_POST()


if __name__ == "__main__":
    s = route.ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), Handler); s.daemon_threads = True; s.folder = sys.argv[2]
    s.route = route.Route(f, songs.Songs(f, T, None, random.Random(3)))
    s.route.box = Stars()
    threading.Thread(target=s.route.run, daemon=True).start(); s.serve_forever()
