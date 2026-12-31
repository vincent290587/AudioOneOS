"""songs.db and finds.db: nothing is searched twice, nothing is lost between PC and box."""
import json, os, sqlite3, sys, tempfile, threading, unittest, unittest.mock
sys.path.insert(1, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import route, shelf, songs, songsdb
S = lambda t, i, img="": {"t": t, "uri": "spotify:track:" + i if i else "", "img": img}


class Shelves(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(); self.addCleanup(d.cleanup); self.d = d.name; self.t = 1.8e9
        p = unittest.mock.patch.object(shelf.time, "time", lambda: self.t); p.start(); self.addCleanup(p.stop)
        shelf.log.disabled = True; self.addCleanup(setattr, shelf.log, "disabled", False)

    def pc(self, rows=(), looked=(), box=None):
        """The PC makes songs.db: rows from its lists, with the box's finds."""
        f, was = self.d + "/songs.db", ([], [])
        if os.path.exists(f): c = sqlite3.connect(f); was = c.execute("select * from song").fetchall(), c.execute("select * from looked").fetchall(); c.close()
        out = {(k, songs.title(t)): (k, songs.title(t), t, i, "", r) for r, (k, t, i) in enumerate(rows)}
        out, l = songsdb.merge(out, was, box or {"song": [], "looked": [], "memory": {}}, self.t); songsdb.write(f, out, {**l, **dict(looked)})

    def home(self):
        """What fetch would bring."""
        with unittest.mock.patch.dict(os.environ, {"HOME": self.d + "/home"}):
            os.makedirs(self.d + "/home/genre-map/site", exist_ok=True)
            for a, b in (("songs.db", "site/songs.db"), ("finds.db", "finds.db")):
                if os.path.exists(self.d + "/" + a) and not os.path.lexists(self.d + "/home/genre-map/" + b): os.symlink(self.d + "/" + a, self.d + "/home/genre-map/" + b)
            return json.loads(songsdb.subprocess.run([sys.executable, "-"], input=songsdb.THERE, capture_output=True, text=True, check=True).stdout)

    def box(self): s = shelf.Shelf(self.d + "/songs.db", self.d + "/finds.db"); self.addCleanup(lambda: [c.close() for c in s.files]); return s

    def client(self, s, hits, songs_=()):
        """The real Client; hits: title -> id on Spotify."""
        c = route.Client.__new__(route.Client); c.shelf, self.n = s, []
        def match(e): self.n.append(e["title"]); return ("spotify:track:" + hits[e["title"]], "search") if e["title"] in hits else (None, "not found")
        c.link = type("L", (), {"match": staticmethod(match)}); c.search = lambda t: self.n.append(t["a"]) or list(songs_); return c

    def test_the_pcs_songs_need_no_search(self):
        self.pc([("blur", "Song 2", "a"), ("blur", "Parklife", "b"), ("blur", "Tender", "c")]); c = self.client(self.box(), {})
        self.assertEqual(c.find({"t": "Song 2 - 2012 Remaster"}, "Blur"), "spotify:track:a"); self.assertEqual([s["t"] for s in c.songs_of({"a": "Blur", "t": ""})], ["Song 2", "Parklife", "Tender"]); self.assertEqual(self.n, [])

    def test_a_find_is_searched_once_also_after_a_restart(self):
        self.pc(); c = self.client(self.box(), {"X": "x"}); self.assertEqual([c.find({"t": "X"}, "A") for _ in range(3)], ["spotify:track:x"] * 3); self.assertEqual(self.n, ["X"])
        c = self.client(self.box(), {}); self.assertEqual(c.find({"t": "X"}, "A"), "spotify:track:x"); self.assertEqual(self.n, [])

    def test_not_on_spotify_is_asked_again_after_a_month(self):
        c = self.client(self.box(), {}); self.assertIsNone(c.find({"t": "X"}, "A")); self.assertIsNone(c.find({"t": "X"}, "A")); self.assertEqual(self.n, ["X"])
        self.t += 31 * 86400; c.find({"t": "X"}, "A"); self.assertEqual(self.n, ["X", "X"])

    def test_an_artist_with_few_songs_is_looked_for_once_a_month(self):
        self.pc([("a", "One", "1")]); c = self.client(self.box(), {}, [S("Two", "2", "https://i.scdn.co/x")]); t = {"a": "A", "t": ""}
        for _ in range(3): self.assertEqual({s["t"] for s in c.songs_of(t)}, {"One", "Two"})
        self.assertEqual(self.n, ["A"]); self.t += 31 * 86400; c.songs_of(t); self.assertEqual(self.n, ["A", "A"])

    def test_the_finds_come_home_and_leave_the_box(self):
        self.pc([("a", "One", "1")]); s = self.box(); s.put("a", [S("Two", "2"), S("Three", "3")], True); s.put("b", [S("No", "")]); box = self.home()
        s.put("c", [S("Late", "9")])                    # found while the map was made
        self.pc([("a", "One", "1")], box=box); s = self.box(); self.assertEqual([x[0] for x in s.finds.execute("select k from song")], ["c"]); self.assertEqual(s.finds.execute("select * from looked").fetchall(), [])
        self.assertEqual({x["t"] for x in s.songs("a")}, {"One", "Two", "Three"}); self.assertTrue(s.looked("a")); self.assertEqual((s.uri("b", "No"), s.uri("c", "Late")), ("", "spotify:track:9"))
        self.pc([("a", "One", "1")], box=self.home()); self.assertEqual(len(self.box().finds.execute("select * from song").fetchall()), 0); self.assertEqual(self.box().uri("a", "Two"), "spotify:track:2")      # still there two maps later

    def test_the_boxs_word_counts(self):
        self.pc([("a", "One", "old")]); s = self.box(); s.put("a", [S("One", "new")]); self.assertEqual(s.uri("a", "One"), "spotify:track:new"); self.pc([("a", "One", "old")], box=self.home()); self.assertEqual(self.box().uri("a", "One"), "spotify:track:new")

    def dates(self): c = sqlite3.connect(self.d + "/songs.db"); r = {x[0]: x[1:] for x in c.execute("select t, at - 1800000000, src, sure from song")}; c.close(); return r

    def test_every_address_has_its_date_and_who_filled_it_in(self):
        self.pc([("a", "One", "1")]); self.assertEqual(self.dates(), {"One": (0, "listenbrainz", 0)})       # the first time: who knows since when
        self.t += 50; self.box().put("a", [S("Two", "2")]); self.t += 50; self.pc([("a", "One", "1"), ("a", "Three", "3")], box=self.home()); self.assertEqual(self.dates(), {"One": (0, "listenbrainz", 0), "Two": (50, "box", 1), "Three": (100, "listenbrainz", 1)})
        self.t += 50; self.pc([("a", "One", "new"), ("a", "Three", "3")]); self.assertEqual(self.dates(), {"One": (150, "listenbrainz", 1), "Two": (50, "box", 1), "Three": (100, "listenbrainz", 1)})

    def test_a_file_from_before_there_were_dates(self):
        c = sqlite3.connect(self.d + "/songs.db"); c.executescript("create table song (k, n, t, id, img, r, at); create table looked (k, at); insert into song values ('a', 'one', 'One', '1', '', 0, 0), ('a', 'two', 'Two', '2', '', 0, 1700000000)"); c.commit(); c.close()
        self.pc([("a", "One", "1")]); self.assertEqual(self.dates(), {"One": (0, "listenbrainz", 0), "Two": (0, "box", 0)})

    def test_a_find_the_pc_never_got_stays(self):
        s = self.box(); s.put("a", [S("One", "box")]); self.t += 50; self.pc([("a", "One", "lb")]); self.assertEqual(self.box().uri("a", "One"), "spotify:track:box")

    def test_the_pc_lost_its_file(self):
        self.pc(); self.box().put("a", [S("One", "1")]); self.pc(box=self.home()); box = self.home(); os.rename(self.d + "/songs.db", self.d + "/x"); self.pc(box=box); self.assertEqual(self.box().uri("a", "One"), "spotify:track:1")

    def test_songs_in_the_memory_come_home_and_nothing_else_of_it(self):
        os.makedirs(self.d + "/home/genre-map"); m = {"a": {"heard": ["secret"], "gone": [], "next": {}, "more": [S("One", "1")], "at": 7}}
        with open(self.d + "/home/genre-map/memory.json", "w") as f: json.dump(m, f)
        box = self.home(); self.assertEqual(box["memory"], {"a": [S("One", "1")]}); self.pc(box=box); self.assertEqual(self.box().uri("a", "One"), "spotify:track:1")

    def test_broken_or_missing_files_stop_nothing(self):
        for f in ("songs.db", "finds.db"):
            with open(self.d + "/" + f, "w") as h: h.write("not a database at all, but long enough to look at" * 40)
        s = self.box(); self.assertTrue(os.path.exists(self.d + "/finds.db.broken")); s.put("a", [S("One", "1")]); self.assertEqual(self.box().uri("a", "One"), "spotify:track:1")
        c = self.client(shelf.Shelf("/nowhere/s", "/nowhere/f"), {"X": "x"}, [S("Two", "2")]); self.assertEqual(c.find({"t": "X"}, "A"), "spotify:track:x"); self.assertEqual(c.songs_of({"a": "A", "t": ""}), [S("Two", "2")])

    def test_many_at_once(self):
        s = self.box(); l = [threading.Thread(target=lambda n=n: [(s.put("a%d" % n, [S("T%d" % i, "x%d" % i)]), s.songs("a%d" % n)) for i in range(20)]) for n in range(6)]; [x.start() for x in l]; [x.join() for x in l]
        self.assertEqual([len(s.songs("a%d" % n)) for n in range(6)], [20] * 6)

    def test_the_map_uses_them_without_a_search(self):
        self.pc([("a", t, t.lower()) for t in ("One", "Two", "Three")]); s = self.box(); T = {"f1": {"k": "a", "own": True, "a": "A", "t": "", "uri": "", "img": "", "liked": [], "night": ["Two"]}, "s1": {"k": "a", "own": True, "a": "A", "t": "", "uri": "", "img": "", "liked": []}}
        p = songs.Songs(None, T, shelf=s); self.assertEqual(p.known("f1")["uri"], "spotify:track:two"); self.assertTrue(p.known("s1")["uri"])

    def test_songs_of_a_namesake_stay_away(self):
        row = lambda k, n, src: (k, n, n, "i" + n, "", 0, int(self.t), src, 1); box = {"song": [row("zzz", "wrong", "box"), row("zzz", "night", "nightly"), row("a", "one", "box")], "looked": [], "memory": {"zzz": [{"t": "Bad", "uri": "spotify:track:9"}]}}
        out, _ = songsdb.merge({("zzz", "grip"): ("zzz", "grip", "Grip", "g", "", 0)}, ([row("zzz", "old", "box")], []), box, self.t); self.assertEqual(sorted(out), [("a", "one"), ("zzz", "grip"), ("zzz", "night")])


    def test_guests(self):
        """The artists of the line-ups the box found come home, and who they are goes back with songs.db."""
        os.makedirs(self.d + "/home/genre-map"); json.dump({"f-1": {"k": "a", "a": "A", "uri": "", "at": 1}, "f-2": {"k": "b", "a": "B", "mb": "idB"}, "f-3": {"k": "c", "a": "C", "gone": True}, "f-4": {"at": 1}}, open(self.d + "/home/genre-map/festivals.json", "w"))
        got = self.home()["guests"]; self.assertEqual(got, {"f-1": {"k": "a", "a": "A", "mb": None}, "f-2": {"k": "b", "a": "B", "mb": "idB"}})
        there = {songsdb.GUESTS: got, "towns.json": {"t": {"k": "d", "a": "D", "mb": "idD"}}, "who.json": {"a": "idA"}}
        with unittest.mock.patch.object(songsdb, "load", lambda f, d: there.get(f, d)):
            self.assertEqual({t["k"] for t in songsdb.people().values()}, {"a", "b", "d"}); who = songsdb.ids(songsdb.people())
        self.assertEqual(who, {"a": "idA", "b": "idB", "d": "idD"}); self.assertEqual(songsdb.answered({}, {}, who, [], [], self.t)["a"], (0, "idA"))


if __name__ == "__main__": unittest.main()
