"""Faults looked for in the review of 27 December 2026, one test each."""
import json, os, random, tempfile, threading, unittest
import route, songs as packs
import shelf
from test_route import Fake, TOWNS, U, here, liked, songs


class Review(unittest.TestCase):
    def setUp(self):
        self.t = [0.0]
        route.time = type("T", (), {"strftime": staticmethod(lambda *a: ""), "gmtime": staticmethod(lambda *a: 0), "sleep": staticmethod(lambda s: None), "monotonic": lambda *_: self.t[0], "time": staticmethod(lambda: 5000)})
        self.f = Fake(); self.p = packs.Songs(self.f, TOWNS, rng=random.Random(1)); self.r = here(route.Route(self.f, self.p))

    def go(self, *n):
        self.r.replace(songs(*n))
        while self.r.look(): pass
        self.r.step()

    def end(self): self.r.commit()
    def lined(self): return [s["id"] for s in self.r.state()["queue"]]
    def turn(self): self.f.start(self.f.q.pop(0) if self.f.q else "x"); self.r.step()
    def ids(self): return [(s["id"], s["state"]) for s in self.r.state()["route"]]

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
        self.go(1, 2, 3); rev = self.r.state()["rev"]; self.r.commit(["s1", "s2"]); self.turn()
        self.r.replace(songs(1, 2, 3, 4), rev)      # the page hadn't seen yet that 1 and 2 were committed, and 1 began
        self.assertEqual(([i for i, _ in self.ids()], self.lined()), (["s3", "s4"], ["s2"]))

    def test_the_playing_artist_can_be_asked_for_again(self):
        self.go(1, 2); self.end(); self.turn(); self.r.replace(songs(1, 2), self.r.state()["rev"]); self.assertEqual((([i for i, _ in self.ids()]), self.lined()), (["s1"], ["s2"]))

    def test_two_towns_of_an_artist_dont_draw_the_same_song(self):
        T = {k: dict(TOWNS["s1"], t=t) for k, t in (("s1", "Title1"), ("s2", "Title2"))}
        for seed in range(40):
            p = packs.Songs(Fake(), T, rng=random.Random(seed))
            for n in range(4):
                a, b = p.draw("s1", True), p.draw("s2", True); self.assertNotEqual(a["t"], b["t"]); p.heard("artist1", a["t"]); p.heard("artist1", b["t"])

    def test_after_the_last_card(self):
        """The pack is shuffled: what was just heard rests, liked songs lead."""
        first = 0
        for seed in range(200):
            p = packs.Songs(Fake(), TOWNS, rng=random.Random(seed)); l = []
            for _ in range(10): s = p.draw("m1", True); l.append(packs.title(s["t"])); p.heard("gold", s["t"])
            self.assertEqual(len(set(l[:7])), 7); first += l[7].startswith("l")
            for n in (7, 8, 9): self.assertNotIn(l[n], l[n - 2:n], l)
        self.assertGreater(first, 120)

    # -- stars, unexplored land, expeditions --

    def starry(self):
        class B(route.Box):
            def __init__(s): super().__init__(); s.l, s.calls = [], []
            def ask(s, path, body=None):
                s.calls.append((path, body))
                if path == "/api/star": s.l = [{"id": "1", "title": self.f.st["title"], "artist": self.f.st["artist"], "spotify_uri": self.f.st["uri"]}] + s.l
                if path == "/api/unstar": s.l = [i for i in s.l if i["id"] != body["id"]]
                return list(s.l)
        self.r.box = B(); return self.r.box

    def test_starring_a_discovery_makes_its_town_gold(self):
        b = self.starry(); self.go(3); self.end(); self.turn(); age = self.r.state()["world"]; self.assertEqual(self.p.world()["starred"], []); self.assertFalse(self.r.state()["starred"])
        self.assertTrue(self.r.star(self.f.st["title"])); self.assertEqual(self.p.world()["starred"], ["s3"]); self.assertTrue(self.r.state()["starred"]); self.assertNotEqual(self.r.state()["world"], age)
        self.assertTrue(self.r.star(self.f.st["title"])); self.assertEqual(self.p.world()["starred"], []); self.assertEqual(b.l, [])

    def test_star_only_the_song_the_page_showed(self):
        b = self.starry(); self.r.step(); self.assertFalse(self.r.star("Something else")); self.assertFalse(self.r.star(None)); self.assertEqual(b.calls, [])

    def test_a_starred_song_joins_the_liked_ones(self):
        self.p.star([{"title": "Starred", "artist": "Artist2, Somebody", "spotify_uri": U % 77}, {"title": "x", "artist": "Not On The Map"}, {"title": "Show", "artist": ""}]); seen = set()
        for _ in range(12): s = self.p.draw("s2", True); seen.add(s["t"]); self.p.heard("artist2", s["t"])
        self.assertIn("Starred", seen); self.assertEqual(len(seen), 5)

    def test_star_with_the_box_away(self):
        b = self.starry(); self.r.step(); b.ask = lambda *a: (_ for _ in ()).throw(OSError("away")); self.r.once(); self.assertRaises(OSError, self.r.star, self.f.st["title"]); self.assertEqual(self.r.state()["playing"]["title"], self.f.st["title"])

    def test_land_is_explored_by_hearing(self):
        self.assertEqual(self.p.world()["heard"], []); age = self.p.age(); self.p.draw("s2", True); self.assertEqual(self.p.world()["heard"], []); self.p.heard("artist2", "Title2"); self.assertEqual(self.p.world()["heard"], ["s2"]); self.assertNotEqual(self.p.age(), age)

    def test_an_expedition_is_the_whole_route_and_brings_other_songs(self):
        with tempfile.TemporaryDirectory() as d:
            self.r.trips = route.Expeditions(d + "/e.json"); self.go(1, 2, 3); first = {s["id"]: s["t"] for s in self.r.songs}; self.r.commit(["s1", "s2"]); self.turn()
            self.assertEqual(self.r.trip(), ["s1", "s2", "s3"]); self.assertTrue(self.r.trips.change("  Night   drive ", self.r.trip()))
            self.end(); self.turn(); self.turn()
            e = route.Expeditions(d + "/e.json").l; self.assertEqual([(x["name"], x["ids"]) for x in e], [("Night drive", ["s1", "s2", "s3"])])
            self.r.replace([{"id": i} for i in e[0]["ids"]]); [None for _ in range(5) if self.r.look()]; self.assertTrue(all(s["t"] != first[s["id"]] for s in self.r.songs), self.r.songs); self.assertEqual(self.r.trip(), ["s1", "s2", "s3"])
            self.r.trips.change("night DRIVE", ["s4"]); self.assertEqual(len(self.r.trips.l), 1); self.r.trips.change("Night drive"); self.assertEqual(route.Expeditions(d + "/e.json").l, []); self.assertFalse(self.r.trips.change("  ", ["s1"]))

    def test_broken_expeditions_are_kept_aside(self):
        with tempfile.TemporaryDirectory() as d:
            with open(d + "/e.json", "w") as f: f.write("[{broken")
            e = route.Expeditions(d + "/e.json"); e.change("New", ["s1"]); self.assertEqual(sorted(os.listdir(d)), ["e.json", "e.json.broken"])

    # -- Spotify allows no more searches --

    def quota(self, until=9000):
        def full(*a): self.searches += 1; self.f.quiet = until; raise route.Busy("no")
        self.searches = 0; self.f.find = self.f.songs_of = full

    def towns(self, **k):
        T = {"s%d" % i: {"k": "artist%d" % i, "a": "Artist%d" % i, "t": "Title%d" % i, "uri": U % i if i in k["known"] else "", "img": "", "liked": []} for i in range(1, 6)}
        for i in k.get("more", ()): T["s%d" % i]["more"] = [{"t": "More%d" % i, "uri": U % (70 + i), "img": ""}]
        for i in range(1, 6): self.f.names[U % i] = ("Title%d" % i, "Artist%d" % i); self.f.names[U % (70 + i)] = ("More%d" % i, "Artist%d" % i)
        self.p = packs.Songs(self.f, T, rng=random.Random(4)); self.r = here(route.Route(self.f, self.p))

    def test_songs_with_a_known_address_need_no_search(self):
        self.towns(known=(1, 2, 3)); self.quota(); self.go(1, 2, 3); self.assertEqual([s for _, s in self.ids()], ["found"] * 3); self.assertEqual(self.searches, 0)

    def test_no_more_searches_the_others_go_first_and_the_rest_waits(self):
        self.towns(known=(2, 4), more=(3,)); self.quota(); self.go(1, 2, 3, 4, 5); self.assertEqual(self.ids(), [("s1", "new"), ("s2", "found"), ("s3", "found"), ("s4", "found"), ("s5", "new")]); self.assertEqual(self.searches, 1); self.assertEqual(self.r.state()["wait"], {"until": 9000, "songs": 2})
        self.end(); self.assertEqual(self.f.q, [U % 2, U % 73, U % 4]); self.assertEqual(self.ids(), [("s1", "new"), ("s5", "new")]); [self.r.look() for _ in range(20)]; self.assertEqual(self.searches, 1)
        self.f.quiet = 4000; self.f.find = lambda s, a: U % 1; [self.r.look() for _ in range(4)]; self.assertEqual([s for _, s in self.ids()], ["found"] * 2); self.assertIsNone(self.r.state()["wait"])

    def test_pointing_at_a_town_searches_nothing(self):
        self.towns(known=(1,)); self.quota(); [self.p.heard("artist%d" % i, "Title%d" % i) for i in range(1, 6)]
        for i in range(1, 6): self.assertEqual(self.r.peek("s%d" % i), {"id": "s%d" % i})
        while self.r.look(): pass
        self.assertEqual(self.searches, 0)

    def client(self, api, spare=9):
        """The real Client, without its Spotify."""
        class LinkBusy(Exception): pass
        c = route.Client.__new__(route.Client); q = [0.0]; c.shelf = shelf.Shelf()
        c.link = type("L", (), {"token": staticmethod(lambda: "t"), "api": staticmethod(c.api), "searches": type("S", (), {"until": staticmethod(lambda: q[0]), "spare": staticmethod(lambda w: spare)})})
        c.renew, c._api = threading.Lock(), lambda *a, **k: api(q, LinkBusy, *a, **k); return c

    def test_the_client_heeds_the_waiting_time(self):
        n = []
        def api(q, busy, m, p, **k):
            n.append(p); q[0] = 33000.0
            raise busy("HTTP 429") if p == "/search" else RuntimeError("HTTP 500")
        c = self.client(api)
        for _ in range(5): self.assertRaises(route.Busy, c.api, "GET", "/search")
        self.assertEqual((len(n), c.quiet), (1, 33000)); self.assertRaises(RuntimeError, c.api, "GET", "/tracks/x"); self.assertEqual(len(n), 2)

    def test_a_second_page_only_if_the_first_has_too_few(self):
        for there, asked in ((10, 1), (3, 2)):
            n = []
            def api(q, busy, m, p, query=None, **k):
                n.append(query["offset"]); return {"tracks": {"items": [{"name": "Song%d" % (x + query["offset"]), "uri": "u:%d" % (x + query["offset"]), "artists": [{"id": "1" if x < there else "2", "name": "Artist" if x < there else "Other"}]} for x in range(10)]}}
            c = self.client(api); got = c.songs_of({"a": "Artist", "t": "", "uri": "", "liked": []}); self.assertEqual((len(n), len(got)), (asked, there * asked))

    # -- artists the search for songs doesn't find --

    def by_albums(self, name, artists):
        """artists: (id, name) as Spotify's search gives them; each has two albums."""
        def api(m, p, query=None, **k):
            if p == "/search": return {"artists": {"items": [{"id": i, "name": n} for i, n in artists]}} if query["type"] == "artist" else {"tracks": {"items": []}}
            if p.startswith("/artists/"): i = p.split("/")[2]; return {"items": [{"id": i + "A", "images": []}, {"id": i + "B", "images": []}]}
            a = p.split("/")[2]; return {"items": [{"name": "%s song %d" % (a, n), "uri": "u:%s%d" % (a, n), "artists": [{"id": a[:-1]}]} for n in range(3)]}
        c = route.Client.__new__(route.Client); c.shelf = shelf.Shelf(); c.link = type("L", (), {"api": staticmethod(api)})
        return [x["t"] for x in c.songs_of({"a": name, "t": "", "uri": "", "liked": []})]

    def test_a_short_name_drowned_by_others_is_found_by_its_albums(self):
        self.assertEqual(self.by_albums("Arca", [("1", "Arcade Fire"), ("2", "Arca"), ("3", "Arcane")])[:3], ["2A song 0", "2B song 0", "2A song 1"])

    def test_a_name_written_a_little_differently(self):
        self.assertTrue(self.by_albums("Chris Stussy", [("1", "CHRIS STASSY")])); self.assertEqual(self.by_albums("Chris Stussy", [("1", "DJ Stussy"), ("2", "Toman")]), []); self.assertEqual(self.by_albums("Arca", [("1", "Arcane")]), [])

    def test_a_new_map_brings_more_songs_of_an_artist(self):
        with tempfile.TemporaryDirectory() as d:
            with open(d + "/m", "w") as f: json.dump({"artist1": {"heard": ["x"], "more": [{"t": "A", "uri": "u:a", "img": ""}]}, "artist2": {"more": None}}, f)
            T = {i: {**t, "more": [{"t": "A - 2011 Remaster", "uri": "u:b", "img": ""}, {"t": "B", "uri": "u:c", "img": ""}]} for i, t in TOWNS.items()}; p = packs.Songs(self.f, T, d + "/m")
        self.assertEqual([s["uri"] for s in p.mem["artist1"]["more"]], ["u:a", "u:c"]); self.assertIsNone(p.mem["artist2"]["more"])

    def test_nothing_found_is_looked_for_again_after_a_start(self):
        with tempfile.TemporaryDirectory() as d:
            open(d + "/m", "w").write(json.dumps({"artist1": {"heard": ["x"], "more": []}})); p = packs.Songs(self.f, TOWNS, d + "/m")
        self.assertIsNone(p.mem["artist1"]["more"]); self.assertEqual(p.mem["artist1"]["heard"], ["x"])

    # -- concert nights --

    def festival(self, night):
        T = {"s1": dict(TOWNS["s1"]), "f1": {"k": "artist1", "own": True, "a": "Artist1", "t": "Title1", "uri": "", "img": "", "liked": [], "night": night}}; self.p = packs.Songs(self.f, T, rng=random.Random(4)); self.r = here(route.Route(self.f, self.p)); return self.p

    def test_an_island_plays_that_concert_first(self):
        p = self.festival(["Title21", "Title22", "Title23"]); l = []
        for _ in range(5): s = p.draw("f1", True); l.append((s["t"], bool(s.get("night")))); p.heard("artist1", s["t"])
        self.assertEqual(sorted(l[:3]), [("Title21", True), ("Title22", True), ("Title23", True)]); self.assertFalse(l[3][1]); self.assertEqual(p.draw("s1", False) and p.draw("s1", False).get("night"), None)

    def test_a_song_drawn_before_the_concert_was_known_gives_way(self):
        p = self.festival([]); self.assertFalse(p.draw("f1", True).get("night")); p.towns["f1"]["night"] = ["Title51"]; a = p.draw("f1", False); self.assertEqual((a["t"], a["night"]), ("Title51", True)); self.assertEqual(p.draw("f1", False), a)

    def test_a_concert_song_spotify_lacks_gives_way_to_another(self):
        self.festival(["Title31", "Title32", "Title33"]); self.f.lost = {"Title31", "Title33"}; self.r.replace([{"id": "f1"}]); self.r.look(); s = self.r.state()["route"][0]; self.assertEqual((s["state"], s["t"], s["night"]), ("found", "Title32", True))
        self.festival(["Title31", "Title33"]); self.r.replace([{"id": "f1"}]); self.r.look(); s = self.r.state()["route"][0]; self.assertEqual((s["state"], s["night"]), ("found", False))

    def test_a_concert_spotify_lacks_altogether(self):
        l = ["Title%d" % n for n in range(60, 80)]; self.festival(l); self.f.lost = set(l); self.r.replace([{"id": "f1"}]); self.r.look(); s = self.r.state()["route"][0]; self.assertEqual((s["state"], s["night"]), ("found", False))

    def test_what_plays_is_known_as_from_the_concert(self):
        self.festival(["Title41"]); self.r.replace([{"id": "f1"}]); self.r.look(); self.r.step(); self.end(); self.turn(); self.r.step(); self.assertTrue(self.r.state()["playing"]["night"]); self.assertEqual(self.r.state()["playing"]["id"], "f1")

    def test_a_new_map_is_noticed_once_it_is_whole(self):
        with tempfile.TemporaryDirectory() as d:
            f = d + "/towns.json"
            with open(f, "w") as x: x.write('{"a": 1}')
            was = os.stat(f).st_mtime_ns; self.assertFalse(route.renewed(f, was))
            with open(f, "w") as x: x.write('{"a": ')
            os.utime(f, ns=(1, 1)); self.assertFalse(route.renewed(f, was))
            with open(f, "w") as x: x.write('{"a": 2}')
            os.utime(f, ns=(2, 2)); self.assertTrue(route.renewed(f, was)); os.remove(f); self.assertFalse(route.renewed(f, was))

    def test_helpers_are_taken_along(self):
        import subprocess, sys
        r = subprocess.run([sys.executable, "-B", "-c", "import route, subprocess, time; p = subprocess.Popen(['sleep', '60']); route.leave(); time.sleep(.1); print(p.poll())"], capture_output=True, text=True, timeout=20); self.assertIn(r.stdout.strip(), ("-15", "0"), r.stderr)

    # -- radio --

    def tuned(self):
        b = self.starry(); b.on, ask = None, b.ask
        def more(path, body=None):
            if path == "/api/play": b.on = body["radio"]; self.f.st["status"] = "paused"; return {}
            if path == "/api/status": return {"state": "PLAYING", "radio": {"id": b.on, "name": "FIP Jazz", "now": {"title": "So What", "artist": "Miles Davis"}}} if b.on else {"state": "STOPPED"}
            return ask(path, body)
        b.ask = more; return b

    def test_a_station_plays_and_the_route_waits(self):
        b = self.tuned(); self.go(1, 2); self.assertTrue(self.r.tune("fipjazz")); before = self.ids()
        for _ in range(30): self.t[0] += 1; self.r.once()
        p = self.r.state()["playing"]; self.assertEqual((p["radio"], p["title"], p["station"]), ("fipjazz", "So What", "FIP Jazz")); self.assertEqual(self.ids(), before); self.assertEqual(self.f.q, []); self.assertEqual(self.p.world()["heard"], []); self.assertFalse(self.r.state()["going"])
        self.r.commit(); b.on = None; self.assertFalse(self.r.state()["playing"]["radio"])
        for _ in range(12): self.t[0] += 1; self.r.once()
        self.assertEqual((self.r.state()["playing"]["id"], self.r.state()["playing"]["radio"]), ("s1", None))

    def test_a_station_started_or_stopped_elsewhere(self):
        b = self.tuned(); self.f.st["status"] = "paused"; self.t[0] += 9; self.r.once(); self.assertIsNone(self.r.state()["playing"]["radio"]); b.on = "fip"; self.t[0] += 9; self.r.once(); self.assertEqual(self.r.state()["playing"]["radio"], "fip"); b.on = None; self.t[0] += 9; self.r.once(); self.assertIsNone(self.r.state()["playing"]["radio"])

    def test_radio_isnt_asked_about_while_spotify_plays(self):
        b = self.tuned(); asked = []; ask = b.ask; b.ask = lambda p, body=None: (asked.append(p), ask(p, body))[1]
        for _ in range(60): self.t[0] += 1; self.r.once()
        self.assertNotIn("/api/status", asked)

    def test_odd_stations_are_refused(self):
        self.tuned(); [self.assertFalse(self.r.tune(x)) for x in (None, "", "../x", "a b", {"a": 1}, "x" * 50)]

    def test_parts_are_different_songs(self):
        t = packs.title
        self.assertNotEqual(t("The Power To Believe (Pt. II)"), t("The Power To Believe (Pt. III)")); self.assertNotEqual(t("Shine On - Part One"), t("Shine On - Part Two"))
        for a in ("Out - 2026 Remaster", "Out (Live at Wembley)", "Out (feat. Somebody)", "Out - Single Version", "Out [Remastered]", "Out - Remastered 2009"): self.assertEqual(t(a), t("Out"), a)

    def test_broken_files_dont_stop_the_service(self):
        with tempfile.TemporaryDirectory() as d:
            for bad in ("", "[]", '{"songs": 3}', "null"):
                for n in ("a", "b"): open(d + "/" + n, "w").write(bad)
                p = packs.Songs(self.f, TOWNS, d + "/a", random.Random(1)); self.assertTrue(p.draw("s1", True)); r = route.Route(self.f, p, d + "/b"); r.step(); self.assertEqual(r.state()["route"], [])

    def test_a_full_disk_doesnt_stop_the_music(self):
        self.go(1, 2); self.p.file = "/proc/nowhere/memory.json"; self.r.file = "/proc/nowhere/route.json"; self.r.once(); self.end(); self.r.once(); self.assertEqual(self.f.q, [U % 1, U % 2]); self.r.replace(songs(3)); self.end(); self.assertEqual(self.f.q[-1], U % 3)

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
