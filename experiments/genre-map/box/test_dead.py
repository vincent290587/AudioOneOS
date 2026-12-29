"""Addresses that don't play. Spotify's client as on 29 December 2026: it says "ok" to a
dead one, in the queue it never appears, and played at once everything falls silent."""
import os, random, sqlite3, sys, tempfile, unittest, unittest.mock
sys.path.insert(1, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import nightly, route, shelf, songs, songsdb, test_route, test_nightly
from test_route import songs as ids
A = lambda n, c: "spotify:track:%d%s" % (n, c)


class Client(test_route.Fake):
    dead, off, searched, hits = (), False, 0, {}
    def ctl(self, *a):
        if a[0] == "add-to-queue" and (self.off or a[1] in self.dead): self.said.append(a); return ""
        if a[0] == "play" and a[1:] and (self.off or a[1] in self.dead): self.said.append(a); self.q.clear(); self.st = {"active": True, "connected": True}; return ""
        return super().ctl(*a)
    def find(self, s, artist): self.searched += 1; return self.hits.get(s["t"])
    def songs_of(self, t): return self.shelf.songs(t["k"])


class Dead(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(); self.addCleanup(d.cleanup); self.d = d.name; self.t = 1.8e9
        for m, n, f in ((shelf.time, "time", lambda: self.t), (shelf.time, "monotonic", lambda: self.t), (shelf.time, "sleep", self.sleep)):
            p = unittest.mock.patch.object(m, n, f); p.start(); self.addCleanup(p.stop)
        shelf.log.disabled = True; self.addCleanup(setattr, shelf.log, "disabled", False); self.was = route.time; route.time = shelf.time; self.addCleanup(setattr, route, "time", self.was)
        songsdb.write(self.d + "/songs.db", {(n, c): ("artist%d" % n, "a%d%s" % (n, c), "A%d%s" % (n, c), "%d%s" % (n, c), "", r, int(self.t) - 9, "listenbrainz", 1) for n in range(1, 6) for r, c in enumerate("xyz")}, {})
        self.f = Client(); self.f.names = {A(n, c): ("A%d%s" % (n, c), "Artist%d" % n) for n in range(1, 6) for c in "xyzw"}; self.start()

    def sleep(self, s): self.t += s
    def start(self):
        self.f.shelf = self.s = shelf.Shelf(self.d + "/songs.db", self.d + "/finds.db"); self.addCleanup(lambda s=self.s: [c.close() for c in s.files])
        towns = {"s%d" % n: {"k": "artist%d" % n, "a": "Artist%d" % n, "t": "A%dx" % n, "uri": A(n, "x"), "img": "", "liked": []} for n in range(1, 6)}
        self.p = songs.Songs(self.f, towns, self.d + "/memory.json", rng=random.Random(1), shelf=self.s); self.r = test_route.here(route.Route(self.f, self.p))

    def find(self):
        while self.r.look(): pass
    def go(self, *n): self.r.replace(ids(*n)); self.find(); self.r.step(); self.r.commit(); self.find()
    def staged(self): return [(s["id"], s["state"], s["t"][-1:]) for s in self.r.state()["route"]]
    def lined(self): return [s["id"] for s in self.r.state()["queue"]]
    def stop(self): self.f.st["status"] = "paused"
    def n(self): return {i: x[1] for i, x in self.s.dead.items()}

    def test_the_first_one_is_dead_the_next_starts(self):
        self.stop(); self.f.dead = {A(1, "x")}; self.go(1, 2, 3); self.r.step()
        self.assertEqual((self.f.st["uri"], self.f.st["status"], self.f.q), (A(2, "x"), "playing", [A(3, "x")])); self.assertEqual(self.n(), {"1x": 2}); i, state, t = self.staged()[0]; self.assertEqual((i, state, t in "yz", len(self.staged())), ("s1", "found", True, 1)); self.assertEqual(self.f.searched, 0); self.assertEqual(self.r.state()["note"], "")

    def test_two_dead_ones_first(self):
        self.stop(); self.f.dead = {A(1, "x"), A(2, "x")}; self.go(1, 2, 3); self.assertEqual(self.f.st["uri"], A(3, "x")); self.assertEqual([x[0] for x in self.staged()], ["s1", "s2"]); self.assertEqual(self.n(), {"1x": 2, "2x": 2})

    def test_the_network_is_gone_no_song_is_blamed(self):
        self.stop(); self.f.off = True; self.go(1, 2, 3, 4, 5); self.assertEqual(self.staged(), [("s%d" % n, "found", "x") for n in range(1, 6)]); self.assertEqual((self.n(), self.lined(), self.r.busy), ({}, [], False)); self.assertIn("5 songs are still here", self.r.state()["note"])
        self.f.off = False; self.r.commit(); self.assertEqual((self.f.st["uri"], len(self.f.q)), (A(1, "x"), 4))

    def test_alone_it_is_a_suspicion_and_rests_for_a_day(self):
        self.stop(); self.f.dead = {A(1, "x")}; self.go(1); self.assertEqual(self.n(), {"1x": 1}); self.assertIn(self.staged()[0][2], "yz"); self.assertEqual(self.r.state()["note"], route.MUTE); self.r.commit(); self.assertEqual(self.r.state()["note"], ""); self.assertEqual(self.f.st["status"], "playing")
        self.assertNotIn("A1x", [s["t"] for s in self.s.songs("artist1")]); self.t += 90000; self.assertIn("A1x", [s["t"] for s in self.s.songs("artist1")]); self.s.fail("artist1", A(1, "x")); self.t += 90000; self.assertNotIn("A1x", [s["t"] for s in self.s.songs("artist1")])

    def test_it_plays_after_all(self):
        self.s.fail("artist1", A(1, "x")); self.t += 90000; self.go(1); self.f.start(self.f.q.pop(0)); self.r.step(); self.assertEqual(self.n(), {}); self.start(); self.assertEqual(self.n(), {})

    def test_dead_in_the_queue(self):
        self.f.dead = {A(2, "x")}; self.go(1, 2, 3); self.assertEqual((self.lined(), self.n()), (["s1", "s3"], {"2x": 2})); self.assertEqual((self.staged()[0][0], self.staged()[0][2] in "yz"), ("s2", True)); self.p.save(); self.start(); self.assertEqual(self.n(), {"2x": 2})      # also after a restart
        self.assertNotIn("A2x", [self.p.draw("s2", False)["t"] for _ in range(9)])

    def test_passed_over_by_spotify_or_by_you(self):
        for far, n in ((198, {"2x": 1}), (60, {})):
            self.f.st = {"active": True, "status": "playing", "uri": "x", "title": "Radio song", "artist": "R", "position": 0, "duration": 200}; self.start(); self.s.fine(A(2, "x")); self.p.mem.clear(); self.f.q.clear(); self.go(1, 2, 3); self.f.start(self.f.q.pop(0)); self.r.step(); self.f.st["position"] = far; self.r.step()
            self.f.q.pop(0); self.f.start(self.f.q.pop(0)); self.r.step(); self.assertEqual((self.n(), self.lined(), self.r.state()["playing"]["id"]), (n, [], "s3"), far)

    def test_another_address_brings_the_song_back(self):
        self.f.dead = {A(1, "x")}; self.go(1, 2); pack = lambda: {(s["t"], s["uri"][14:]) for l in self.p.pack("s1", self.p.of("artist1")) for s in l}; self.p.of("artist1")["next"].clear(); self.assertEqual(pack(), {("A1y", "1y"), ("A1z", "1z")})
        self.s.learn("artist1", [("a1x", "A1x", "1w", "", 0)], "mb"); self.assertEqual(pack(), {("A1x", "1w"), ("A1y", "1y"), ("A1z", "1z")}); self.assertEqual(self.s.uri("artist1", "A1x"), A(1, "w"))

    def test_a_search_that_gives_the_dead_one_again(self):
        self.s.fail("artist1", A(1, "x"), True); self.assertIsNone(self.s.uri("artist1", "A1x")); self.s.put("artist1", [{"t": "A1x", "uri": A(1, "x")}]); self.assertEqual(self.s.uri("artist1", "A1x"), ""); self.s.put("artist1", [{"t": "A1x", "uri": A(1, "w")}]); self.assertEqual(self.s.uri("artist1", "A1x"), A(1, "w"))

    def test_a_new_map_doesnt_bring_it_back(self):
        self.s.fail("artist1", A(1, "x"), True); self.start(); self.assertEqual({s["t"] for s in self.s.songs("artist1")}, {"A1y", "A1z"})

    def test_a_song_you_like(self):
        self.p.towns["s1"]["liked"] = [{"t": "A1x", "uri": A(1, "x"), "img": ""}]; self.s.fail("artist1", A(1, "x"), True); self.assertEqual(self.p.pack("s1", self.p.of("artist1"))[0], [{"t": "A1x", "uri": "", "img": ""}]); self.s.learn("artist1", [("a1x", "A1x", "1w", "", 0)], "mb"); self.assertEqual(self.p.pack("s1", self.p.of("artist1"))[0][0]["uri"], A(1, "w"))

    def test_no_place_to_write(self):
        self.s.finds.close(); self.f.dead = {A(2, "x")}; self.go(1, 2, 3); self.assertEqual(self.lined(), ["s1", "s3"]); self.assertNotEqual(self.staged()[0][2], "x")


class AtNight(test_nightly.Night):
    """The dead ones first; if ListenBrainz knows only that one, not again the next night."""
    def test_dead_ones_first(self):
        k = lambda a, d=5: [(a, "s%d" % i, a + str(i), "listenbrainz", d) for i in range(4)]
        self.top = {"mB": ["s0"], "mC": []}; self.ids = {"s0": ["b0", "new"], "name:s1": ["c1"]}; j = self.job("ABCD", k("a") + k("b") + k("c")); self.s.fail("b", "spotify:track:b0", True); self.s.fail("c", "spotify:track:c1", True); j.once()
        self.assertEqual((sorted(self.names()[:2]), self.names()[2:]), (["B", "C"], ["D"])); self.assertEqual(self.s.uri("b", "s0"), "spotify:track:new"); self.assertIsNone(self.s.uri("c", "s1")); self.asked.clear(); self.t += DAY; j.once(); self.assertEqual(self.names(), [])


DAY = 86400
for n in [n for n in dir(AtNight) if n.startswith("test_") and n != "test_dead_ones_first"]: setattr(AtNight, n, None)      # those of test_nightly run there
if __name__ == "__main__": unittest.main()
