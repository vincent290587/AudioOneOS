"""python3 -m unittest test_route (on the PC: a pretend Spotify client)"""
import json, threading, unittest, urllib.error, urllib.request
import route, songs as packs
import random
U = "spotify:track:%022d"


class Fake:
    def __init__(self):
        self.q, self.said, self.lost, self.bad = [], [], set(), set()
        self.st = {"active": True, "status": "playing", "uri": "x", "title": "Radio song", "artist": "R", "position": 0, "duration": 200}
        self.names = {}

    def now(self): return dict(self.st)
    def queued(self): return ["%s - %s" % self.names[u] for u in self.q]

    def find(self, s, artist):
        if s["t"] in self.lost: return None
        u = U % int(s["t"][5:]); self.names[u] = (s["t"], artist); return u

    def songs_of(self, town):
        self.asked = getattr(self, "asked", 0) + 1
        l = [] if town["a"] == "Artist9" else [{"t": "%s other %s" % (town["a"], c), "uri": U % (1000 * int(town["a"][-1]) + n), "img": ""} for n, c in enumerate("abc")]
        for x in l: self.names[x["uri"]] = (x["t"], town["a"])
        return l

    def start(self, u):
        t, a = self.names.get(u, ("Radio song", "R")); self.st.update(uri=u, title=t, artist=a, position=0, status="playing", active=True)

    def ctl(self, *a):
        self.said.append(a)
        if a[0] == "add-to-queue" and a[1] not in self.bad: self.q.append(a[1])
        if a[0] == "next": self.start(self.q.pop(0) if self.q else "x")
        if a == ("play",): self.st["status"] = "playing"
        elif a[0] == "play": self.start(a[1])
        return ""


def songs(*n): return [{"id": "s%d" % i} for i in n]
def liked(*t): return [{"t": x, "uri": U % (500 + i), "img": ""} for i, x in enumerate(t)]
TOWNS = {"s%d" % i: {"k": "artist%d" % i, "a": "Artist%d" % i, "t": "Title%d" % i, "uri": "", "img": "", "liked": []} for i in range(1, 10)}
TOWNS["m1"] = {"k": "gold", "own": True, "a": "Gold1", "t": "L1", "uri": "", "img": "", "liked": liked("L1", "L2", "L2 - Live", "L3", "L4")}


class RouteTest(unittest.TestCase):
    def setUp(self):
        route.time = type("T", (), {"time": staticmethod(lambda: 5000), "strftime": staticmethod(lambda *a: ""), "gmtime": staticmethod(lambda *a: 0), "sleep": staticmethod(lambda s: None), "monotonic": staticmethod(lambda: 0)})
        self.f = Fake(); self.p = packs.Songs(self.f, TOWNS, rng=random.Random(1)); self.r = route.Route(self.f, self.p)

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

    def test_missing_song_gives_way_to_another_by_the_artist(self):
        self.f.lost.add("Title1"); self.go(1); s = self.r.state()["route"][0]; self.assertEqual(s["state"], "found"); self.assertIn("Artist1 other", s["t"])

    def test_artist_not_on_spotify_is_skipped(self):
        self.f.lost.add("Title9"); self.go(9, 2); self.assertEqual(self.ids(), [("s9", "missing"), ("s2", "found")])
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
        self.f.bad.add(U % 1); self.go(1, 2); self.end(); self.r.look(); self.assertEqual(self.ids()[0], ("s1", "found")); self.end(); self.turn(); self.assertEqual((self.r.state()["playing"]["id"], "other" in self.f.st["title"]), ("s1", True))

    def test_paused_hands_nothing_over(self):
        self.go(1); self.f.st.update(status="paused"); self.end(); self.assertEqual(self.f.q, [])

    def test_another_edition(self):
        self.go(1); self.end(); self.f.q.clear(); self.f.st.update(uri="other", title="Title1 - Remastered", artist="Artist1", position=0); self.r.step(); self.assertEqual(self.r.state()["playing"]["id"], "s1")

    def test_restart_goes_on_with_the_route(self):
        import os, tempfile
        with tempfile.TemporaryDirectory() as d:
            self.r.file = d + "/route.json"; self.go(1, 2, 3); self.end(); self.r.save(); route.time.time = lambda: 5000
            self.r = route.Route(self.f, self.p, d + "/route.json"); self.assertEqual(self.ids(), [("s1", "handed"), ("s2", "found"), ("s3", "found")])
            self.turn(); self.assertEqual(self.r.state()["playing"]["id"], "s1"); self.end(); self.assertEqual(self.f.q, [U % 2])

    def test_the_hint_is_what_plays(self):
        for i in ("s1", "m1"): h = self.r.peek(i); self.r.replace([{"id": i}]); self.r.look(); self.assertEqual(self.r.state()["route"][0]["t"], h["t"])

    def test_a_hint_never_searches(self):
        self.p.heard("artist1", "Title1"); self.assertEqual(self.r.peek("s1"), {"id": "s1"}); self.r.look(); self.assertEqual(self.r.peek("s1"), {"id": "s1"}); self.r.replace([{"id": "s1"}]); self.r.look(); self.assertIn("other", self.r.peek("s1")["t"])

    def test_unknown_town(self):
        self.assertEqual(self.r.peek("zz"), {}); self.r.replace([{"id": "zz"}, {"id": ["x"]}, {}]); self.assertEqual(self.ids(), [])

    def test_web(self):
        s = route.ThreadingHTTPServer(("127.0.0.1", 0), route.Handler); s.route, s.folder = self.r, "/nowhere"; threading.Thread(target=s.serve_forever, daemon=True).start(); b = "http://127.0.0.1:%d" % s.server_port
        def ask(p, d=None, **h):
            try:
                with urllib.request.urlopen(urllib.request.Request(b + p, data=d, headers=h)) as r: return r.status
            except urllib.error.HTTPError as e: return e.code
        J = {"Content-Type": "application/json"}
        self.assertEqual(ask("/api/state"), 200); self.assertEqual(ask("/api/route", json.dumps({"songs": songs(1)}).encode(), **J), 200); self.assertEqual(len(self.r.songs), 1)
        self.assertEqual(ask("/api/next", b"{}"), 403); self.assertEqual(ask("/api/state", Host="evil.example.com"), 403); self.assertEqual(ask("/covers/../route.py"), 404); self.assertEqual(ask("/api/route", b"[1]", **J), 400); s.shutdown()


class PackTest(unittest.TestCase):
    """The songs a town draws."""
    def pack(self, seed=1, file=None):
        self.f = Fake(); return packs.Songs(self.f, TOWNS, file, random.Random(seed))

    def play(self, p, i, n):
        out = []
        for _ in range(n): s = p.draw(i, True); out.append(s["t"]); p.heard(TOWNS[i]["k"], s["t"])
        return out

    def test_discovery_opens_with_the_maps_song_then_draws(self):
        orders = set()
        for seed in range(20):
            l = self.play(self.pack(seed), "s1", 4); self.assertEqual(l[0], "Title1"); self.assertEqual(len(set(l)), 4); orders.add(tuple(l))
        self.assertGreater(len(orders), 3)

    def test_none_twice_until_all_were_heard_then_again(self):
        TOWNS["m1"]["a"] = "Gold1"
        for seed in range(30):
            l = [packs.title(x) for x in self.play(self.pack(seed), "m1", 21)]
            for k in range(0, 7): self.assertEqual(len(set(l[:7])), 7)       # 4 liked + 3 others
            for a, b in zip(l, l[1:]): self.assertNotEqual(a, b)

    def test_mostly_liked_now_and_then_new(self):
        n = new = 0
        for seed in range(400):
            l = self.play(self.pack(seed), "m1", 3); self.assertTrue(l[0].startswith("L")); n += 2; new += sum("other" in x for x in l[1:])
        self.assertAlmostEqual(new / n, packs.NEW, delta=.05)

    def test_single_song_artist(self):
        self.assertEqual(self.play(self.pack(), "s9", 3), ["Title9"] * 3)

    def test_the_draw_stands_until_heard(self):
        p = self.pack(); a = p.draw("m1", True); self.assertTrue(all(p.draw("m1", True) == a for _ in range(9))); p.heard("gold", "Something else"); self.assertEqual(p.draw("m1", True), a)

    def test_memory_outlives_a_restart(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            f = d + "/x/memory.json"; p = self.pack(file=f); a = self.play(p, "m1", 3); p.save(); q = self.pack(5, f); b = self.play(q, "m1", 4); self.assertEqual(len({packs.title(x) for x in a + b}), 7); self.assertIn("m1", q.lately())
            with open(f, "w") as x: x.write("{broken")
            self.assertTrue(self.pack(file=f).draw("m1", True))

    def test_sift(self):
        x = lambda n, a="A", u="u": {"name": n, "uri": u + n, "artists": [{"id": a}], "album": {"images": []}}
        self.assertEqual([s["t"] for s in packs.sift([x("Out - 2026 Remaster"), x("Out"), x("In - Live"), x("Up"), x("By another", "B"), x("Down"), None], "A")], ["Out", "Up", "Down"])


if __name__ == "__main__": unittest.main()
