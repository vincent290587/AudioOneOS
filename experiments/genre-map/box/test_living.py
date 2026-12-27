"""Settlers: who comes, when, where, and who leaves."""
import json, os, random, tempfile, unittest
import living, route, songs as packs
from test_route import Fake, U

DAY, T0 = 86400, 1.8e9


class Web:
    """Artist ids are "id-" + key. Kin: whatever the test says."""
    def __init__(self, kin): self.k, self.asked, self.fame, self.t = kin, [], {}, {}
    def who(self, name): self.asked.append(name); return "id-" + packs.key(name) if name != "Nobody" else None
    def kin(self, mbid): return [("id-" + packs.key(a), a) for a in self.k.get(mbid[3:], [])]
    def tags(self, ids): return {i: self.t.get(i[3:], {"soul": 3}) for i in ids}
    def users(self, ids): return {i: self.fame.get(i[3:], 5000) for i in ids}


class Client(Fake):
    none = ()
    def songs_of(self, t):
        l = [] if t["a"] in self.none else [{"t": "%s %d" % (t["a"], n), "uri": U % (9000 + n), "img": ""} for n in range(4)]
        for x in l: self.names[x["uri"]] = (x["t"], t["a"])
        return l


class Settling(unittest.TestCase):
    def make(self, kin=None, towns=(), file=None, seed=1):
        T = {"s%d" % n: {"k": packs.key(a), "a": a, "g": g, "t": "x", "uri": "", "img": "", "liked": [], "mb": "id-" + packs.key(a)} for n, (a, g) in enumerate([("Star", "soul"), ("Other", "jazz"), ("Third", "soul"), *towns])}
        self.c = Client(); self.p = packs.Songs(self.c, T, rng=random.Random(seed)); self.web = Web(kin if kin is not None else {k: ["%s kin %d" % (k, n) for n in range(30)] for k in ("star", "other", "third")})
        taste = living.Taste(); taste.tags = {"soul": {"soul": 2}, "jazz": {"jazz": 2}, "bebop": {"jazz": 1}}; self.s = living.Settlers(self.p, taste, {"soul", "jazz"}, file, self.web, random.Random(seed)); return self.s

    def test_seven_a_week_three_a_star(self):
        s = self.make(towns=[("Star%d" % n, "soul") for n in range(8)]); self.web.k.update({"star%d" % n: ["s%d kin %d" % (n, m) for m in range(9)] for n in range(8)}); stars = {"star": "Star", **{"star%d" % n: "Star%d" % n for n in range(8)}}; came = []
        for m in range(30 * 24): 
            if s.tick(stars, T0 + m * 3600): came.append(m * 3600)
        for t in came: self.assertLessEqual(sum(t <= x < t + 7 * DAY for x in came), 7)
        self.assertGreaterEqual(len(came), 24); f = [t["from"] for t in s.d["towns"].values()]; self.assertLessEqual(max(map(f.count, f)), 3)
        self.assertEqual(len({t["k"] for t in s.d["towns"].values()}), len(came))

    def test_a_new_star_brings_somebody_at_once(self):
        s = self.make(); self.assertTrue(s.tick({"star": "Star"}, T0)); self.assertIsNone(s.tick({"star": "Star"}, T0 + 60)); t = s.tick({"other": "Other", "star": "Star"}, T0 + 120); self.assertTrue(t["a"].startswith("other kin")); self.assertIsNone(s.tick({"third": "Third", "other": "Other"}, T0 + 180))

    def test_nobody_without_stars_or_before_the_clock_is_set(self):
        s = self.make(); self.assertIsNone(s.tick({}, T0)); self.assertIsNone(s.tick({"star": "Star"}, 1000))

    def test_never_somebody_who_lives_here(self):
        s = self.make({"star": ["Other", "Star", "Third", "Various Artists"]}); self.assertIsNone(s.tick({"star": "Star"}, T0)); self.assertEqual(s.d["none"], ["star"])

    def test_near_your_artists_and_not_just_famous(self):
        n = 0
        for seed in range(40):
            s = self.make({"star": ["Famous", "Quiet", "Far", *("Filler %d" % n for n in range(8))]}, seed=seed); self.web.fame = {"famous": 900000, "quiet": 6000}; s.taste.near = {"famous": [30, 900000], "quiet": [25, 6000], "far": [1, 5000]}; s.taste.most = 30; n += s.tick({"star": "Star"}, T0)["a"] == "Quiet"
        self.assertGreater(n, 18)

    def test_the_country_comes_from_the_tags_else_from_the_star(self):
        s = self.make({"star": ["A"], "other": ["B"]}); self.web.t = {"a": {"bebop": 5, "rock": 9}, "b": {}}; self.assertEqual(s.tick({"star": "Star"}, T0)["g"], "jazz"); self.assertEqual(s.tick({"other": "Other"}, T0 + DAY)["g"], "jazz")

    def test_somebody_spotify_lacks_isnt_taken(self):
        s = self.make({"star": ["A", "B"]}); self.c.none = ("A",); self.assertEqual(s.tick({"star": "Star"}, T0)["a"], "B")

    def test_opens_with_the_best_known_song_and_plays(self):
        s = self.make({"star": ["A"]}); s.tick({"star": "Star"}, T0); self.assertEqual(self.p.draw("n-a", False)["t"], "A 0"); r = route.Route(self.c, self.p); r.replace([{"id": "n-a"}]); r.look(); self.assertEqual(r.state()["route"][0]["state"], "found")

    def test_leaves_after_three_skips_in_a_row_and_never_comes_back(self):
        s = self.make({"star": ["A"]}); s.tick({"star": "Star"}, T0)
        for x in (5, 9, 200, 5, 5): s.heard("n-a", x, 240)
        self.assertFalse(s.d["towns"]["n-a"].get("gone")); age = self.p.age(); s.heard("n-a", 3, 240); self.assertTrue(self.p.world()["new"][0]["gone"]); self.assertNotEqual(age, self.p.age()); self.assertIsNone(s.tick({"star": "Star"}, T0 + 9 * DAY))

    def test_a_starred_settler_stays(self):
        s = self.make({"star": ["A"]}); s.tick({"star": "Star"}, T0); self.p.star([{"title": "A 1", "artist": "A"}]); [s.heard("n-a", 2, 240) for _ in range(5)]; self.assertFalse(s.d["towns"]["n-a"].get("gone")); self.assertIn("n-a", self.p.world()["starred"])

    def test_skips_are_seen_while_playing(self):
        s = self.make({"star": ["A"]}); s.tick({"star": "Star"}, T0); r = route.Route(self.c, self.p); r.settlers = s; f = self.c; f.names["x"] = ("Radio song", "R")
        for _ in range(3): r.replace([{"id": "n-a"}]); r.look(); r.next(); r.step(); f.st["position"] = 6; r.step(); f.start("x"); r.step()
        self.assertTrue(s.d["towns"]["n-a"].get("gone"))

    def test_kept_over_a_restart_and_a_new_map(self):
        with tempfile.TemporaryDirectory() as d:
            f = d + "/s.json"; s = self.make({"star": ["A", "B"]}, file=f); a = s.tick({"star": "Star"}, T0); b = s.tick({"star": "Star"}, T0 + DAY); t = self.make({"star": ["A", "B"]}, file=f); self.assertEqual({x["id"] for x in self.p.world()["new"]}, {"n-a", "n-b"})
            self.make({}, towns=[("A", "jazz")], file=f); self.assertEqual({x["id"] for x in self.p.world()["new"]}, {"n-b"})       # the new map has A itself
            for bad in ("", "[]", '{"towns": 3}'): 
                with open(f, "w") as x: x.write(bad)
                self.assertEqual(self.make(file=f).d["towns"], {})

    def test_no_network_is_tried_again_later(self):
        s = self.make(); self.web.kin = lambda m: (_ for _ in ()).throw(OSError("away")); self.assertIsNone(s.tick({"star": "Star"}, T0)); del self.web.kin; self.assertIsNone(s.tick({"star": "Star"}, T0 + 60)); self.assertTrue(s.tick({"star": "Star"}, T0 + 1900))


if __name__ == "__main__": unittest.main()
