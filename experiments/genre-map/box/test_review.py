"""Faults looked for in the review of 27 December 2026, one test each."""
import json, os, random, tempfile, threading, unittest
import route, songs as packs
from test_route import Fake, TOWNS, U, liked, songs


class Review(unittest.TestCase):
    def setUp(self):
        self.t = [0.0]
        route.time = type("T", (), {"sleep": staticmethod(lambda s: None), "monotonic": lambda *_: self.t[0], "time": staticmethod(lambda: 5000)})
        self.f = Fake(); self.p = packs.Songs(self.f, TOWNS, rng=random.Random(1)); self.r = route.Route(self.f, self.p)

    def go(self, *n):
        self.r.replace(songs(*n))
        while self.r.look(): pass
        self.r.step()

    def end(self): self.f.st["position"] = 190; self.r.step()
    def turn(self): self.f.start(self.f.q.pop(0) if self.f.q else "x"); self.r.step()
    def ids(self): return [(s["id"], s["state"]) for s in self.r.state()["route"]]

    def test_spotify_down_doesnt_spoil_the_route(self):
        self.go(1, 2, 3); real = self.f.ctl; self.f.ctl = lambda *a: None; self.f.st["position"] = 199
        for _ in range(20): self.r.step()
        self.assertEqual([s for _, s in self.ids()], ["found"] * 3); self.f.ctl = real; self.t[0] += 60; self.r.step(); self.assertEqual(self.f.q, [U % 1])

    def test_a_search_spotify_refuses_doesnt_block_the_others(self):
        find = self.f.find
        def bad(s, a):
            if a == "Artist1": raise RuntimeError("GET /search: HTTP 400 bad query")
            return find(s, a)
        self.f.find = bad; self.r.replace(songs(1, 2))
        for _ in range(12): self.r.look()
        self.assertEqual(dict(self.ids())["s2"], "found")

    def test_network_away_then_back(self):
        find = self.f.find; self.f.find = lambda s, a: (_ for _ in ()).throw(OSError("no network")); self.r.replace(songs(1))
        for _ in range(5): self.r.look()
        self.assertEqual(self.ids(), [("s1", "new")]); self.f.find = find; self.r.look(); self.assertEqual(self.ids(), [("s1", "found")])

    def test_page_a_moment_behind_doesnt_play_a_song_again(self):
        self.go(1, 2, 3); rev = self.r.state()["rev"]; self.end(); self.turn()
        self.r.replace(songs(1, 2, 3, 4), rev)      # the page hadn't seen yet that 1 began
        self.assertEqual([i for i, _ in self.ids()], ["s2", "s3", "s4"])

    def test_the_playing_artist_can_be_asked_for_again(self):
        self.go(1, 2); self.end(); self.turn(); self.r.replace(songs(1, 2), self.r.state()["rev"]); self.assertEqual([i for i, _ in self.ids()], ["s1", "s2"])

    def test_song_played_under_quite_another_name_doesnt_stall(self):
        self.go(1, 2); self.end(); self.f.q.clear(); self.f.st.update(uri="y", title="Completely different", artist="Somebody", position=0)
        for _ in range(3): self.r.step()
        self.assertEqual(self.ids(), [("s2", "found")]); self.end(); self.assertEqual(self.f.q, [U % 2])

    def test_two_towns_of_an_artist_dont_draw_the_same_song(self):
        T = {k: dict(TOWNS["s1"], t=t) for k, t in (("s1", "Title1"), ("s2", "Title2"))}
        for seed in range(40):
            p = packs.Songs(Fake(), T, rng=random.Random(seed))
            for n in range(4):
                a, b = p.draw("s1", True), p.draw("s2", True); self.assertNotEqual(a["t"], b["t"]); p.heard("artist1", a["t"]); p.heard("artist1", b["t"])

    def test_taken_off_and_wanted_again_plays_once(self):
        self.go(1, 2); self.end(); self.r.replace([]); self.go(3, 1); self.assertEqual(self.ids(), [("s1", "handed"), ("s3", "found")]); self.end(); self.assertEqual(self.f.q, [U % 1]); self.turn(); self.assertEqual(self.r.state()["playing"]["id"], "s1"); self.assertNotIn(("next",), self.f.said)

    def test_song_not_taken_isnt_drawn_again(self):
        self.f.bad.add(U % 1); self.go(1); self.end(); self.assertNotEqual(self.p.draw("s1", True)["t"], "Title1")

    def test_after_the_last_card(self):
        """The pack is shuffled: what was just heard rests, liked songs lead."""
        first = 0
        for seed in range(200):
            p = packs.Songs(Fake(), TOWNS, rng=random.Random(seed)); l = []
            for _ in range(10): s = p.draw("m1", True); l.append(packs.title(s["t"])); p.heard("gold", s["t"])
            self.assertEqual(len(set(l[:7])), 7); first += l[7].startswith("l")
            for n in (7, 8, 9): self.assertNotIn(l[n], l[n - 2:n], l)
        self.assertGreater(first, 120)

    def test_next_before_the_song_is_found(self):
        self.r.replace(songs(1, 2)); self.r.next(); self.r.once(); self.assertNotIn(("next",), self.f.said); self.r.look(); self.r.once(); self.r.once(); self.assertEqual(self.r.state()["playing"]["id"], "s1"); self.assertEqual(self.f.said.count(("next",)), 1)
        self.r.replace(songs(3)); self.r.next(); self.r.replace([]); self.r.once(); self.assertEqual(self.f.said.count(("next",)), 1)       # changed their mind

    def test_route_drawn_while_paused_at_the_very_end(self):
        self.f.st.update(status="paused", position=199.5); self.go(1, 2); self.assertEqual(self.f.q, []); self.r.resume(); self.assertEqual(self.f.q, [U % 1]); self.assertEqual(self.f.said[-1], ("play",))

    def test_parts_are_different_songs(self):
        t = packs.title
        self.assertNotEqual(t("The Power To Believe (Pt. II)"), t("The Power To Believe (Pt. III)")); self.assertNotEqual(t("Shine On - Part One"), t("Shine On - Part Two"))
        for a in ("Out - 2026 Remaster", "Out (Live at Wembley)", "Out (feat. Somebody)", "Out - Single Version", "Out [Remastered]", "Out - Remastered 2009"): self.assertEqual(t(a), t("Out"), a)

    def test_artist_written_in_signs(self):
        self.p.towns["s8"]["a"] = "!!!"
        try: self.f.bad.add(U % 8); self.f.q.append("z"); self.f.names["z"] = ("Someone's", "else"); self.go(8); self.end(); self.assertNotIn(("s8", "handed"), self.ids())
        finally: self.p.towns["s8"]["a"] = "Artist8"

    def test_broken_files_dont_stop_the_service(self):
        with tempfile.TemporaryDirectory() as d:
            for bad in ("", "[]", '{"songs": 3}', "null"):
                for n in ("a", "b"): open(d + "/" + n, "w").write(bad)
                p = packs.Songs(self.f, TOWNS, d + "/a", random.Random(1)); self.assertTrue(p.draw("s1", True)); r = route.Route(self.f, p, d + "/b"); r.step(); self.assertEqual(r.state()["route"], [])

    def test_a_full_disk_doesnt_stop_the_music(self):
        self.go(1, 2); self.p.file = "/proc/nowhere/memory.json"; self.r.file = "/proc/nowhere/route.json"; self.r.once(); self.end(); self.r.once(); self.assertEqual(self.f.q, [U % 1])

    def test_spellings_of_an_artist(self):
        k = packs.key
        self.assertEqual(k("Nick Cave & The Bad Seeds"), k("Nick Cave and the Bad Seeds")); self.assertEqual(k("The Steve Miller Band"), k("Steve Miller Band")); self.assertEqual(k("Björk"), k("Bjork")); self.assertNotEqual(k("The The"), ""); self.assertNotEqual(k("!!!"), ""); self.assertNotEqual(k("トクマルシューゴ"), "")

    def test_several_hands_at_once(self):
        """Many pages, the finder and the step together: nothing breaks."""
        errors = []
        def many(f):
            def run():
                try:
                    for _ in range(150): f()
                except Exception as e: errors.append(repr(e))
            return threading.Thread(target=run)
        g = random.Random(2); l = [many(lambda: self.r.replace(songs(*g.sample(range(1, 9), 4)))), many(self.r.look), many(self.r.step), many(self.r.state), many(lambda: self.r.peek("m1")), many(lambda: json.dumps(self.p.mem)), many(self.end)]
        [t.start() for t in l]; [t.join(20) for t in l]; self.assertEqual(errors, []); self.assertFalse(any(t.is_alive() for t in l))


if __name__ == "__main__": unittest.main()
