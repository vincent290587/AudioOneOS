"""python3 -m unittest test_route (on the PC: a pretend Spotify client)"""
import json, threading, unittest, urllib.error, urllib.request
import route
U = "spotify:track:%022d"


class Fake:
    def __init__(self):
        self.q, self.said, self.lost, self.bad = [], [], set(), set()
        self.st = {"active": True, "status": "playing", "uri": "x", "title": "Radio song", "artist": "R", "position": 0, "duration": 200}
        self.names = {}

    def now(self): return dict(self.st)
    def queued(self): return ["%s - %s" % self.names[u] for u in self.q]

    def find(self, s):
        if s["t"] in self.lost: return None
        u = U % int(s["id"][1:]); self.names[u] = (s["t"], s["a"]); return u

    def start(self, u):
        t, a = self.names.get(u, ("Radio song", "R")); self.st.update(uri=u, title=t, artist=a, position=0, status="playing", active=True)

    def ctl(self, *a):
        self.said.append(a)
        if a[0] == "add-to-queue" and a[1] not in self.bad: self.q.append(a[1])
        if a[0] == "next": self.start(self.q.pop(0) if self.q else "x")
        if a == ("play",): self.st["status"] = "playing"
        elif a[0] == "play": self.start(a[1])
        return ""


def songs(*n): return [{"id": "s%d" % i, "t": "Title%d" % i, "a": "Artist%d" % i} for i in n]


class RouteTest(unittest.TestCase):
    def setUp(self):
        route.time = type("T", (), {"sleep": staticmethod(lambda s: None), "monotonic": staticmethod(lambda: 0)})
        self.f = Fake(); self.r = route.Route(self.f)

    def go(self, *n):
        self.r.replace(songs(*n))
        while self.r.look(): pass
        self.r.step()

    def ids(self): return [(s["id"], s["state"]) for s in self.r.state()["route"]]
    def end(self): self.f.st["position"] = 190; self.r.step()       # near the end
    def turn(self): self.f.start(self.f.q.pop(0) if self.f.q else "x"); self.r.step()

    def test_plays_in_order_to_the_end(self):
        self.go(1, 2, 3); heard = []
        self.assertEqual(self.f.q, [])              # nothing handed over early
        for _ in range(3): self.end(); self.assertEqual(len(self.f.q), 1); self.turn(); heard.append(self.r.state()["playing"]["id"])
        self.assertEqual(heard, ["s1", "s2", "s3"]); self.assertEqual(self.ids(), []); self.end(); self.assertEqual(self.f.q, [])

    def test_missing_song_is_skipped(self):
        self.f.lost.add("Title1"); self.go(1, 2); self.assertEqual(self.ids(), [("s1", "missing"), ("s2", "found")])
        self.end(); self.turn(); self.assertEqual(self.r.state()["playing"]["id"], "s2"); self.assertEqual(self.ids(), [])

    def test_waits_for_the_search(self):
        self.r.replace(songs(1)); self.end(); self.assertEqual(self.f.q, []); self.assertFalse(self.r.next())

    def test_a_change_before_the_end_counts(self):
        self.go(1, 2); self.go(5, 1, 2); self.end(); self.turn(); self.assertEqual(self.r.state()["playing"]["id"], "s5")

    def test_handed_song_stays_first(self):
        self.go(1, 2); self.end(); self.go(9, 2, 1); self.assertEqual([i for i, _ in self.ids()], ["s1", "s9", "s2"])

    def test_handed_song_removed_is_skipped_when_it_comes(self):
        self.go(1, 2); self.end(); self.go(2); self.turn(); self.r.step(); self.assertEqual(self.r.state()["playing"]["id"], "s2"); self.assertEqual(self.f.said.count(("next",)), 1)

    def test_removed_song_is_skipped_though_it_starts_slowly(self):
        self.go(1, 2); self.end(); self.go(2); self.f.start(self.f.q.pop(0)); self.f.st["status"] = "buffering"; self.r.step(); self.f.st["status"] = "playing"
        self.r.step(); self.r.step(); self.assertEqual(self.r.state()["playing"]["id"], "s2")

    def test_cleared_after_several_were_handed(self):
        for n in (1, 2, 3): self.go(n); self.end()
        self.r.replace([]); self.assertEqual(len(self.f.q), 3); self.turn()
        for _ in range(4): self.r.step()
        self.assertEqual((self.f.st["uri"], self.f.q, self.r.dropped), ("x", [], []))

    def test_clearing_as_the_song_begins_lets_it_play(self):
        self.go(1, 2); self.end(); self.f.start(self.f.q.pop(0)); self.r.replace([]); self.r.step(); self.r.step(); self.assertNotIn(("next",), self.f.said); self.assertEqual(self.r.state()["playing"]["id"], "s1")

    def test_next_hands_over_and_skips(self):
        self.go(1, 2); self.r.next(); self.r.step(); self.assertEqual(self.r.state()["playing"]["id"], "s1"); self.assertEqual(self.ids(), [("s2", "found")])

    def test_next_when_nothing_plays_starts_the_route(self):
        self.f.st.update(active=False, status="paused"); self.go(1, 2); self.r.next(); self.r.step(); self.assertEqual(self.r.state()["playing"]["id"], "s1"); self.assertEqual(self.ids(), [("s2", "found")])

    def test_song_spotify_doesnt_take(self):
        self.f.bad.add(U % 1); self.go(1, 2); self.end(); self.assertEqual(self.ids()[0], ("s1", "missing")); self.end(); self.turn(); self.assertEqual(self.r.state()["playing"]["id"], "s2")

    def test_paused_hands_nothing_over(self):
        self.go(1); self.f.st.update(status="paused"); self.end(); self.assertEqual(self.f.q, [])

    def test_another_edition(self):
        self.go(1); self.end(); self.f.q.clear(); self.f.st.update(uri="other", title="Title1 - Remastered", artist="Artist1", position=0); self.r.step(); self.assertEqual(self.r.state()["playing"]["id"], "s1")

    def test_restart_goes_on_with_the_route(self):
        import os, tempfile
        with tempfile.TemporaryDirectory() as d:
            self.r.file = d + "/route.json"; self.go(1, 2, 3); self.end(); self.r.save(); route.time.time = lambda: 5000
            self.r = route.Route(self.f, d + "/route.json"); self.assertEqual(self.ids(), [("s1", "handed"), ("s2", "found"), ("s3", "found")])
            self.turn(); self.assertEqual(self.r.state()["playing"]["id"], "s1"); self.end(); self.assertEqual(self.f.q, [U % 2])

    def test_web(self):
        s = route.ThreadingHTTPServer(("127.0.0.1", 0), route.Handler); s.route, s.folder = self.r, "/nowhere"; threading.Thread(target=s.serve_forever, daemon=True).start(); b = "http://127.0.0.1:%d" % s.server_port
        def ask(p, d=None, **h):
            try:
                with urllib.request.urlopen(urllib.request.Request(b + p, data=d, headers=h)) as r: return r.status
            except urllib.error.HTTPError as e: return e.code
        J = {"Content-Type": "application/json"}
        self.assertEqual(ask("/api/state"), 200); self.assertEqual(ask("/api/route", json.dumps({"songs": songs(1)}).encode(), **J), 200); self.assertEqual(len(self.r.songs), 1)
        self.assertEqual(ask("/api/next", b"{}"), 403); self.assertEqual(ask("/api/state", Host="evil.example.com"), 403); self.assertEqual(ask("/covers/../route.py"), 404); self.assertEqual(ask("/api/route", b"[1]", **J), 400); s.shutdown()


if __name__ == "__main__": unittest.main()
