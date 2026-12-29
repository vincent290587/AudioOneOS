import json, random, tempfile, unittest, zlib
import route, songs, voyage
from test_route import Fake

LINE = ["dub", "trip hop", "downtempo", "ambient", "post-rock", "shoegaze"]


def crew(each=9, bridges=3):
    """Countries in a row, and "folk" beside the middle ones; each with artists
    of its own and some that belong to the next one too."""
    ways = {g: {} for g in LINE + ["folk"]}
    for a, b in [*zip(LINE, LINE[1:]), ("downtempo", "folk"), ("ambient", "folk")]: ways[a][b] = ways[b][a] = .2
    d = {}
    def one(name, g, band): d[songs.key(name)] = {"a": name, "mb": "id-" + name, "b": band, "g": g, "s": [["%s song %d" % (name, n), "%022d" % (zlib.crc32(name.encode()) * 10 + n), "r/1" if n else "", next(iter(g))] for n in range(3)]}
    for g in ways:
        for n in range(each * 3): one("%s %d" % (g, n), {g: 1}, voyage.BANDS[n % 3])
        for h in ways[g]:
            for n in range(bridges): one("%s to %s %d" % (g, h, n), {g: 1, h: .8}, "between")
    return {"ways": ways, "crew": d}


class Voyages(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(); self.addCleanup(self.dir.cleanup); self.f = Fake(); self.pick = songs.Songs(self.f, {"s0": {"k": "dub0", "a": "Dub 0", "g": "dub", "t": "x", "uri": "", "img": "", "liked": []}}, None, random.Random(1))

    def make(self, seed=1, file=None, **k):
        c = crew(**k); self.f.names.update({"spotify:track:" + u: (t, a["a"]) for a in c["crew"].values() for t, u, _, _ in a["s"]})
        with open(self.dir.name + "/crew.json", "w") as f: json.dump(c, f)
        return voyage.Voyages(self.pick, self.dir.name + "/crew.json", file, None, random.Random(seed))

    def r(self, v):
        r = route.Route(self.f, self.pick); r.voyages = v; return r

    def wish(self, stops): return [{"id": s["id"], "g": s["g"], "x": 100.5, "y": 200} for s in stops]

    def test_a_course_goes_through_countries_that_touch(self):
        v = self.make()
        for seed in range(60):
            v.rng.seed(seed); c = v.chart("dub", "post-rock", 90, "between"); p = c["path"]
            self.assertEqual((p[0], p[-1]), ("dub", "post-rock")); self.assertTrue(all(b in v.ways[a] for a, b in zip(p, p[1:])), p); self.assertEqual(len(set(p)), len(p))
            self.assertEqual(len(c["stops"]), 20); self.assertEqual(len({s["id"] for s in c["stops"]}), 20)
            order = [s["g"] for s in c["stops"]]; self.assertEqual(list(dict.fromkeys(order)), p); self.assertEqual(order, sorted(order, key=p.index))

    def test_it_winds_when_it_can(self):
        v = self.make(); l = [v.chart("dub", "post-rock", 90, "between")["path"] for _ in range(30)]
        self.assertTrue(any("folk" in p for p in l))

    def test_length(self):
        v = self.make()
        for m, n in voyage.STOPS.items(): self.assertEqual(len(v.chart("dub", "ambient", m, "between")["stops"]), n)
        self.assertEqual({s["g"] for s in v.chart("dub", "shoegaze", 45, "deep")["stops"]}, set(LINE), "a long way with few songs: every country has one")

    def test_the_crossing_belongs_to_both(self):
        v = self.make(); c = v.chart("dub", "post-rock", 90, "between"); b = [s for s in c["stops"] if s["to"]]
        self.assertEqual(len(b), len(c["path"]) - 1)
        for s in b: self.assertTrue({s["g"], s["to"]} <= set(v.crew[s["id"][2:]]["g"])); self.assertEqual(c["path"].index(s["to"]), c["path"].index(s["g"]) + 1)

    def test_nobody_known_comes_along(self):
        v = self.make(each=2, bridges=0); self.pick.heard("dub1", "x"); self.pick.by["dub1"] = ["f-x"]; self.pick.of("dub2")["at"] = 5; self.pick.stars["dub3"] = []
        for _ in range(40): self.assertFalse({s["id"] for s in v.chart("dub", "trip hop", 90, "known")["stops"]} & {"v-dub0", "v-dub1", "v-dub2", "v-dub3"})

    def test_how_well_known(self):
        v = self.make()
        for b in voyage.BANDS: self.assertEqual({v.crew[s["id"][2:]]["b"] for s in v.chart("dub", "trip hop", 45, b)["stops"] if not s["to"]}, {b})

    def test_too_few_people_gives_a_shorter_voyage(self):
        c = self.make(each=1, bridges=0).chart("dub", "trip hop", 180, "between"); self.assertLess(len(c["stops"]), 40); self.assertGreater(len(c["stops"]), 3)

    def test_a_country_that_ran_out_is_made_up_for(self):
        v = self.make(); v.at["trip hop"] = [k for k in v.at["trip hop"] if len(v.crew[k]["g"]) > 1][:2]; c = v.chart("dub", "trip hop", 45, "between"); self.assertEqual(len(c["stops"]), 10); self.assertLessEqual(sum(s["g"] == "trip hop" for s in c["stops"]), 2)

    def test_nobody_new_left_then_from_the_map(self):
        v = self.make(); v.at["dub"] = []; c = v.chart("dub", "trip hop", 45, "between"); self.assertEqual(c["stops"][0]["id"], "s0"); self.assertEqual(len(c["stops"]), 10)
        self.pick.heard("dub0", "x"); self.assertNotIn("s0", [s["id"] for s in v.chart("dub", "trip hop", 45, "between")["stops"]])

    def test_unknown_destination_and_a_round_trip(self):
        v = self.make()
        for _ in range(30): self.assertNotIn(v.chart("dub", None, 90, "between")["path"][-1], ("dub", "trip hop"))
        p = v.chart("downtempo", "downtempo", 90, "between")["path"]; self.assertEqual((p[0], p[-1]), ("downtempo", "downtempo"))

    def test_others(self):
        v = self.make(); c = v.chart("dub", "ambient", 45, "between")["stops"]; b = next(s for s in c if s["to"]); ids = [s["id"] for s in c]
        n = v.others([(b["g"], b["to"]), (c[0]["g"], "")], "between", ids); self.assertFalse({s["id"] for s in n} & set(ids)); self.assertEqual((n[0]["g"], n[0]["to"]), (b["g"], b["to"])); self.assertIsNone(n[1]["to"])
        self.assertEqual(v.others([("dub", "")], "between", ["v-" + k for k in v.crew]), [None])

    def test_odd_questions(self):
        v = self.make()
        for q in (("x", "dub", 90, "between"), ("dub", "x", 90, "between"), ("dub", "ambient", 91, "between"), ("dub", "ambient", 90, "x")): self.assertIsNone(v.chart(*q))
        self.assertIsNone(voyage.Voyages(self.pick).chart("dub", "ambient", 90, "between"), "no crew.json")
        self.assertFalse(v.land("v-nobody", {"g": "dub", "x": 1, "y": 1})); self.assertFalse(v.land("v-dub5", {"g": "dub", "x": float("nan"), "y": 1})); self.assertFalse(v.land("v-dub5", {"g": "folk", "x": 1, "y": 1})); self.assertFalse(v.land("v-dub5", {"g": "dub"}))

    def test_on_the_route_they_have_a_town_and_need_no_search(self):
        v = self.make(); r = self.r(v); c = v.chart("dub", "ambient", 45, "between")["stops"]; self.assertEqual(r.pick.world()["new"], []); r.replace(self.wish(c))
        self.assertEqual([(s["id"], s["state"], s["t"]) for s in r.state()["route"]], [(s["id"], "found", s["t"]) for s in c]); n = r.pick.world()["new"]; self.assertEqual(len(n), 10); self.assertEqual((n[0]["x"], n[0]["voyage"]), (100.5, True))

    def test_taken_off_they_go_and_undo_brings_them_back(self):
        v = self.make(); r = self.r(v); w = self.wish(v.chart("dub", "ambient", 45, "between")["stops"]); r.replace(w); a = r.pick.age(); r.replace(w[1:]); r.tidy()
        self.assertTrue(v.towns[w[0]["id"]]["gone"]); self.assertNotEqual(a, r.pick.age()); self.assertTrue(v.free(w[0]["id"][2:])); r.replace(w); r.tidy(); self.assertNotIn("gone", v.towns[w[0]["id"]]); self.assertEqual(len(r.state()["route"]), 10); self.assertEqual(a, r.pick.age())

    def test_listened_they_stay_skipped_they_go(self):
        v = self.make(); r = self.r(v); r.box = None; w = self.wish(v.chart("dub", "ambient", 45, "between")["stops"])[:3]; r.replace(w); r.commit(); ids = [s["id"] for s in w]
        for sec in (100, 5, 90):
            self.f.start(self.f.q.pop(0)); self.f.st["position"] = sec; self.f.st["duration"] = 200; r.step(); r.tidy()
        self.f.start("x"); r.step(); r.tidy(); self.assertEqual([bool(v.towns[i].get("gone")) for i in ids], [False, True, False]); self.assertFalse(v.free(ids[1][2:]), "skipped: never asked along again")

    def test_a_starred_one_stays(self):
        v = self.make(); r = self.r(v); w = self.wish(v.chart("dub", "ambient", 45, "between")["stops"])[:1]; r.replace(w); self.pick.stars[w[0]["id"][2:]] = []; r.replace([]); r.tidy(); self.assertNotIn("gone", v.towns[w[0]["id"]])

    def test_kept_over_a_restart_and_given_up_to_a_new_map(self):
        f = self.dir.name + "/v.json"; v = self.make(file=f); w = self.wish(v.chart("dub", "ambient", 45, "between")["stops"]); self.r(v).replace(w)
        self.pick = songs.Songs(self.f, {}, None); v = self.make(file=f); self.assertEqual(len(v.towns), 10); self.assertIn(w[0]["id"], self.pick.towns)
        k = w[0]["id"][2:]; self.pick = songs.Songs(self.f, {"s1": {"k": k, "a": "x", "g": "dub", "t": "", "uri": "", "img": "", "liked": []}}, None); v = self.make(file=f); self.assertEqual(len(v.towns), 9); self.assertNotIn("v-" + k, self.pick.towns)
        with open(f, "w") as h: h.write('{"v-x": 3}')
        self.assertEqual(self.make(file=f).towns, {})


if __name__ == "__main__": unittest.main()
