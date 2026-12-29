"""Settlers: who comes, when, where, and who leaves."""
import json, os, random, tempfile, unittest
import lineups, living, route, songs as packs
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

    def test_no_searches_left_nobody_is_asked(self):
        s = self.make(); self.c.spare = lambda: 2; self.assertIsNone(s.tick({"star": "Star"}, 2e9)); self.assertEqual(self.web.asked, []); self.assertEqual(s.wait, 0.0)
        self.c.spare = lambda: 3; self.assertTrue(s.tick({"star": "Star"}, 2e9))

    def test_a_search_that_broke_off_goes_on_where_it_was(self):
        with tempfile.TemporaryDirectory() as d:
            s = self.make(file=d + "/s"); n = []
            def songs_of(t):
                n.append(t["a"])
                if len(n) == 5: raise RuntimeError("no more searches")
                return []
            self.c.songs_of = songs_of; self.assertIsNone(s.tick({"star": "Star"}, 2e9)); self.assertEqual(len(n), 5); self.assertEqual(s.d["none"], [])
            s = self.make(file=d + "/s", seed=2); self.c.songs_of = songs_of; s.tick({"star": "Star"}, 2e9 + 2000); self.assertGreater(len(n), 5); self.assertFalse(set(n[:4]) & set(n[5:]))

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
        s = self.make({"star": ["A"]}); s.tick({"star": "Star"}, T0); r = route.Route(self.c, self.p); r.spawn = lambda f, *a: f(*a); r.settlers = s; f = self.c; f.names["x"] = ("Radio song", "R")
        for _ in range(3): r.replace([{"id": "n-a"}]); r.look(); r.commit(); f.start(f.q.pop(0)); r.step(); f.st["position"] = 6; r.step(); f.start("x"); r.step()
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



class Training(unittest.TestCase):
    N = {packs.key(a): a for a in ("Foals", "Wet Leg", "CMAT", "The Cure", "Blur", "Air")}

    def make(self, file=None, plan=True, key=None):
        self.dir = tempfile.TemporaryDirectory(); self.addCleanup(self.dir.cleanup); f = self.dir.name + "/coming.json"
        with open(f, "w") as x: json.dump([{"festival": "Lowlands", "year": "2027"}] if plan else [], x)
        T = {"m-foals": {"k": "foals", "a": "Foals", "own": True, "g": "indie rock", "t": "My Number", "uri": U % 1, "img": "i", "mb": "id-foals", "liked": [{"t": "My Number", "uri": U % 1, "img": "i"}]}, "s1": {"k": "cure", "a": "The Cure", "g": "new wave", "t": "Lullaby", "uri": "", "img": "", "liked": []}}
        self.c = Client(); self.p = packs.Songs(self.c, T, rng=random.Random(1)); self.web = Web({}); self.t = living.Training(self.p, f, file, key, self.web, random.Random(1)); return self.t

    def test_a_line_up_grows_and_shrinks(self):
        t = self.make(); n = dict(list(self.N.items())[:3]); self.assertEqual(sorted(t.update("Lowlands", "2027", n)[0]), ["CMAT", "Foals", "Wet Leg"]); self.assertEqual(t.update("Lowlands", "2027", self.N)[0], ["The Cure", "Blur", "Air"]); self.assertEqual(t.update("Lowlands", "2027", self.N), ([], []))
        less = {k: a for k, a in self.N.items() if a != "Blur"}; self.assertEqual(t.update("Lowlands", "2027", less), ([], [])); self.assertEqual(t.update("Lowlands", "2027", less), ([], ["Blur"])); self.assertEqual(t.update("Lowlands", "2027", self.N), (["Blur"], []))

    def test_a_page_being_edited_clears_nothing(self):
        t = self.make(); t.update("Lowlands", "2027", self.N)
        for _ in range(5): self.assertEqual(t.update("Lowlands", "2027", {}), ([], [])); t.update("Lowlands", "2027", dict(list(self.N.items())[:2]))
        self.assertEqual(sum(bool(x.get("gone")) for x in t.d.values()), 0)

    def test_your_artists_come_with_what_is_known_of_them(self):
        t = self.make(); t.update("Lowlands", "2027", self.N); x = self.p.towns["f-lowlands2027-foals"]; self.assertEqual((x["liked"][0]["t"], x["mb"], x["isle"]), ("My Number", "id-foals", "f:Lowlands2027")); self.assertTrue(self.p.draw("f-lowlands2027-wetleg", True))

    def test_artists_you_like_are_gold_there(self):
        t = self.make(); t.update("Lowlands", "2027", self.N); self.assertEqual([x["a"] for x in self.p.world()["new"] if x["mine"]], ["Foals"])

    def test_kept_and_given_up_to_a_new_map(self):
        with tempfile.TemporaryDirectory() as d:
            f = d + "/f.json"; self.make(f).update("Lowlands", "2027", self.N); self.make(f); self.assertEqual(len(self.p.world()["new"]), 6); self.make(f, plan=False); self.assertEqual(self.p.world()["new"], [])

    DTRH = '<title>x</title><link href="/favicon_2027/a.png"><a href="https://downtherabbithole.nl/programma/foals" title="Foals" class="g">x</a><a href="https://downtherabbithole.nl/programma/x" title="Barry Can&#039;t Swim" class="g"><h2>x</h2></a><a href="https://downtherabbithole.nl/programma" title="Programma">p</a>'
    LOW = '<title>Lowlands 2027</title><a href="/acts/bicep/" class="c"><h2 class="h"><span class="visually-hidden" data-v-1>BICEP</span><span class="layer">BICEP</span></h2></a><li><a href="/acts/chase-ll27/" class="c"><img alt=""><h2><span class="visually-hidden">Chase &amp; Status</span></h2></a><a href="/acts/">all</a>'

    def test_the_festivals_own_pages(self):
        s = lineups.site; self.assertEqual(s("Down The Rabbit Hole", "2027", self.DTRH), ["Foals", "Barry Can't Swim"]); self.assertEqual(s("Lowlands", "2027", self.LOW), ["BICEP", "Chase & Status"]); self.assertEqual(s("Lowlands", "2027", self.LOW.replace("BICEP<", "FJAAK HYBRID LIVE<")), ["FJAAK", "Chase & Status"])
        for f, p in (("Down The Rabbit Hole", self.DTRH), ("Lowlands", self.LOW)): self.assertEqual(s(f, "2028", p), []); self.assertEqual(s(f, "2026", p), []); self.assertEqual(s(f, "2027", p.replace("2027", "2028")), []); self.assertEqual(s(f, "2027", None), [])

    def test_the_site_first_then_wikipedia(self):
        t = self.make(); self.web.text = lambda u: self.LOW; self.web.page = lambda lang, title: "== Artiesten ==\n* [[Bicep]]\n* [[Wet Leg]]" if title == "Lowlands 2027" else None; self.assertEqual(sorted(t.look("Lowlands", "2027")[0]), ["BICEP", "Chase & Status", "Wet Leg"])

    def test_a_source_that_doesnt_answer_cancels_nobody(self):
        t = self.make(); self.web.text = lambda u: self.LOW; self.web.page = lambda *a: "== Artiesten ==\n* [[Wet Leg]]"; t.look("Lowlands", "2027"); away = lambda *a: (_ for _ in ()).throw(OSError("away"))
        self.web.page = away; [self.assertEqual(t.look("Lowlands", "2027"), ([], [])) for _ in range(4)]; self.web.text = away; [self.assertEqual(t.look("Lowlands", "2027"), ([], [])) for _ in range(4)]
        self.web.page = lambda *a: "== Artiesten ==\n* [[Wet Leg]]"; self.web.text = lambda u: self.LOW.replace("BICEP</span><span", "Robyn</span><span"); self.assertEqual(t.look("Lowlands", "2027"), (["Robyn"], [])); self.assertEqual(t.look("Lowlands", "2027"), ([], ["BICEP"]))

    def test_the_pages_are_read(self):
        t = self.make(); self.web.text = lambda u: ""; self.web.page = lambda lang, title: {"Lowlands 2027": "== Artiesten ==\n=== Muziek ===\n{{Kolommen lijst| breedte=8| aantal=3|style=min-width:12em;| inhoud=\n* [[Foals]]\n* [[Chalk (band)|Chalk]]\n* <s>[[Blur]]</s>\n* [[Wet Leg]] (geannuleerd)\n}}\n== Externe link =="}.get(title); self.assertEqual(sorted(t.look("Lowlands", "2027")[0]), ["Chalk", "Foals"]); self.web.page = lambda *a: None; self.assertEqual(t.look("Lowlands", "2027"), ([], []))

    def test_training_takes_the_unheard_nearest_first(self):
        t = self.make(); names = {"a%d" % n: "A%d" % n for n in range(30)}; t.update("Lowlands", "2027", {**names, "foals": "Foals"}); t.taste.near = {"a%d" % n: [n + 1, 0] for n in range(30)}; t.taste.most = 30; ids = list(t.d); self.p.heard("a29", "x"); seen = []
        for _ in range(40): got = t.choose(ids, {"f-lowlands2027-a28"}); seen += got; self.assertEqual(len(got), 8); self.assertEqual(len(set(got)), 8); self.assertNotIn("f-lowlands2027-a29", got); self.assertNotIn("f-lowlands2027-a28", got); self.assertIn("f-lowlands2027-foals", got)
        self.assertGreater(seen.count("f-lowlands2027-a27"), 30); self.assertLess(seen.count("f-lowlands2027-a2"), 5); [self.p.heard(k, "x") for k in [*names, "foals"]]; self.assertEqual(t.choose(ids), []); self.assertEqual(t.choose(["nonsense"]), [])

    def test_songs_they_play_live(self):
        with tempfile.TemporaryDirectory() as d:
            k = d + "/key"; t = self.make(key=k); t.update("Lowlands", "2027", self.N); i = "f-lowlands2027-wetleg"; asked = []; self.web.concerts = lambda mb, key: asked.append((mb, key)) or [["Wet Dream", "Chaise Longue"], ["Chaise Longue"], []]; t.live(i); self.assertEqual(asked, [])      # no key
            with open(k, "w") as f: f.write("secret\n")
            t.live(i); t.live(i); self.assertEqual(asked, [("id-wetleg", "secret")]); s = self.p.draw(i, True); self.assertEqual((s["night"], s["t"] in ("Wet Dream", "Chaise Longue")), ("live", True)); t.live("m-foals"); self.assertEqual(len(asked), 1)
            self.web.concerts = lambda *a: (_ for _ in ()).throw(OSError("away")); t.live("f-lowlands2027-blur"); self.assertTrue(self.p.draw("f-lowlands2027-blur", True))


if __name__ == "__main__": unittest.main()
