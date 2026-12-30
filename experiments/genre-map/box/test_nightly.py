"""The box fills its songs at night: when, whom, what, and how calmly. Against a made-up ListenBrainz."""
import email.message, io, json, os, sqlite3, sys, tempfile, threading, types, unittest, unittest.mock, urllib.error
sys.path.insert(1, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import collect_lib, living, nightly, route, shelf, songs, songsdb
DAY = 86400
S = lambda t, i: {"t": t, "uri": "spotify:track:" + i if i else "", "img": ""}


class Answer(io.BytesIO):
    def __init__(self, b, h={}): super().__init__(b); self.headers = h


class Night(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(); self.addCleanup(d.cleanup); self.d = d.name
        self.was = os.environ.get("TZ"); os.environ["TZ"] = nightly.ZONE; nightly.time.tzset(); self.addCleanup(self.zone)
        self.t = nightly.time.mktime((2027, 1, 12, 3, 0, 30, 0, 0, -1)); self.t0 = self.t; living.Web.last = -9.0
        self.asked, self.bad, self.top, self.ids, self.loud, self.who = [], lambda n: None, {}, {}, False, {}
        def sleep(s): self.t += s
        for n, f in (("sleep", sleep), ("monotonic", lambda: self.t - self.t0 + 1e6), ("time", lambda: self.t)):
            p = unittest.mock.patch.object(nightly.time, n, f); p.start(); self.addCleanup(p.stop)
        p = unittest.mock.patch.object(nightly.urllib.request, "urlopen", self.open); p.start(); self.addCleanup(p.stop)
        self.log = []; p = unittest.mock.patch.object(nightly.log, "info", lambda s, *a: self.log.append(s % a)); p.start(); self.addCleanup(p.stop)
        p = unittest.mock.patch.object(nightly.log, "warning", lambda s, *a: self.log.append(s % a)); p.start(); self.addCleanup(p.stop)
        with open(self.d + "/token", "w") as f: f.write("secret\n")

    def zone(self): os.environ.pop("TZ"); self.was and os.environ.update(TZ=self.was); nightly.time.tzset()

    def open(self, r, timeout=0):
        self.asked.append((self.t, r)); b = self.bad(len(self.asked)); u, d = r.full_url, json.loads(r.data or b"null"); self.t += .2
        if isinstance(b, int): raise urllib.error.HTTPError(u, b, "", email.message.Message(), io.BytesIO())
        if b: return Answer(b)
        if "top-recordings" in u: a = [{"recording_name": t, "recording_mbid": m + "/" + t, "artist_mbids": [m]} for m in [u.rsplit("/", 1)[1]] for t in self.top.get(m, [])]
        elif "from-mbid" in u: a = [{"recording_mbid": x["recording_mbid"], "spotify_track_ids": self.ids.get(x["recording_mbid"].split("/")[1], [])} for x in d]
        elif "from-metadata" in u: a = [{**x, "spotify_track_ids": self.ids.get("name:" + x["track_name"], [])} for x in d]
        else: a = {"artists": [{"id": i, "name": n, "score": 100} for n, i in self.who.items() if n in nightly.urllib.parse.unquote_plus(u)]}
        return Answer(json.dumps(a).encode())

    def job(self, towns, known=()):
        """towns: names; known: rows (k, title, id, src, days old) of songs.db"""
        if known: songsdb.write(self.d + "/songs.db", {i: (k, songs.title(t), t, x, "", 50, int(self.t - a * DAY), src, 1) for i, (k, t, x, src, a) in enumerate(known)}, {})
        self.s = shelf.Shelf(self.d + "/songs.db", self.d + "/finds.db"); self.addCleanup(lambda s: [c.close() for c in s.files], self.s)
        pick = types.SimpleNamespace(lock=threading.RLock(), shelf=self.s, towns={str(i): {"a": a, "k": songs.key(a), "mb": "m" + a} for i, a in enumerate(towns)})
        return nightly.Nightly(pick, lambda: self.loud, token=self.d + "/token", off=self.d + "/off", file=self.d + "/log")

    def wipe(self):
        with self.s.finds as f: f.execute("delete from asked")

    def names(self): return [r.full_url.rsplit("/", 1)[1][1:] for _, r in self.asked if "top-recordings" in r.full_url]

    def test_songs_come_with_date_and_source(self):
        self.top = {"mA": ["One", "Two", "Three"]}; self.ids = {"One": ["1"], "name:Two": ["2"]}; j = self.job(["A"]); self.assertEqual(j.once(), "nothing left")
        self.assertEqual([(s["t"], s["uri"]) for s in self.s.songs("a")], [("One", "spotify:track:1"), ("Two", "spotify:track:2")])
        self.assertEqual({x[4:] for x in self.s.finds.execute("select k, n, t, id, src, sure from song")}, {("nightly", 1)}); self.assertEqual(self.log, ["nightly: 1 artists asked, 2 songs added, 0 addresses changed; 0 to go; busy: ListenBrainz 0, MusicBrainz 0 times; nothing left"])
        self.assertIsNone(self.s.uri("a", "Three")); n = len(self.asked); j.once(); self.assertEqual(len(self.asked), n)       # not twice

    def test_few_songs_first_then_the_oldest_and_no_others(self):
        k = lambda a, d, n=3, src="listenbrainz": [(a, "s%d" % i, a + str(i), src, d) for i in range(n)]
        j = self.job("ABCDEF", k("a", 100) + k("b", 200) + k("c", 10) + k("d", 5, 2) + k("f", 300, src="box")); j.once(); self.assertEqual(self.names(), ["E", "D", "B", "A"])
        self.t += 31 * DAY; self.asked.clear(); j.once(); self.assertEqual(sorted(self.names()), ["D", "E"]); self.t += 60 * DAY; self.asked.clear(); j.once(); self.assertEqual(self.names()[:2] and sorted(self.names()), ["A", "B", "C", "D", "E"])

    def test_who_wins(self):
        self.top = {"mA": ["Box", "Same", "Moved", "None"]}; self.ids = {"Box": ["other"], "Same": ["x", "same"], "Moved": ["new"], "None": ["found"], "name:Old": ["old2"], "name:Fresh": ["no"]}
        j = self.job("A", [("a", "Box", "box", "box", 200), ("a", "Same", "same", "listenbrainz", 200), ("a", "Moved", "was", "listenbrainz", 200), ("a", "None", "", "box", 200), ("a", "Old", "old", "listenbrainz", 200), ("a", "Fresh", "fresh", "listenbrainz", 5), ("a", "Lost", "lost", "listenbrainz", 200)]); j.once()
        self.assertEqual({s["t"]: s["uri"][14:] for s in self.s.songs("a")}, {"Box": "box", "Same": "same", "Moved": "new", "None": "found", "Old": "old2", "Fresh": "fresh", "Lost": "lost"}); self.assertIn("1 songs added, 2 addresses changed", self.log[0])

    def test_home_to_the_pc_and_back(self):
        self.top = {"mA": ["One"]}; self.ids = {"One": ["n"]}; j = self.job("A", [("a", "One", "l", "listenbrainz", 200)]); j.once(); f = self.d + "/songs.db"
        c = sqlite3.connect(f); was = c.execute("select * from song").fetchall(), []; c.close(); lists = lambda: {("a", "one"): ("a", "one", "One", "l", "", 1)}; box = {"song": self.s.finds.execute("select * from song").fetchall(), "looked": [], "memory": {}}
        for b in (box, {**box, "song": []}):        # also one map later, when the box has dropped it
            out, l = songsdb.merge(lists(), was, b, self.t); self.assertEqual((out["a", "one"][3], out["a", "one"][7]), ("n", "nightly")); songsdb.write(f, out, l); was = list(out.values()), []
            s = shelf.Shelf(f, self.d + "/finds.db"); self.addCleanup(lambda s=s: [c.close() for c in s.files]); self.assertEqual(s.finds.execute("select * from song").fetchall(), []); self.assertEqual(s.uri("a", "One"), "spotify:track:n"); self.assertEqual(len(s.asked()), 1)
        out, _ = songsdb.merge(lists(), was, {**box, "song": [("a", "one", "One", "b", "", 1, int(self.t0 - 9 * DAY), "box", 1)]}, self.t); self.assertEqual(out["a", "one"][3], "b")     # a search on Spotify counts most

    def test_only_at_night_and_in_silence(self):
        for h, n in ((2, 0), (3, 1), (4, 1), (5, 0), (15, 0)):
            for m in (1, 7):        # winter and summer time
                self.t = nightly.time.mktime((2027, m, 12, h, 0, 1, 0, 0, -1)); self.asked.clear(); j = self.job("A"); self.wipe(); j.once(); self.assertEqual(bool(self.asked), bool(n), (h, m))
        self.t = self.t0 + 9 * DAY; self.asked.clear(); self.loud = True; j = self.job("A"); self.wipe(); j.once(); self.loud = False; self.t += 300; j.once(); self.assertEqual(self.asked, []); self.t += 400; j.once(); self.assertTrue(self.asked)

    def test_music_ends_it_at_once_also_while_it_rests(self):
        j = self.job("ABCDEFGH"); self.bad = lambda n: b"<html>" if n > 6 else None; at = []
        j.playing = lambda: self.t > self.t0 + 100 and (at.append(self.t) or True)
        self.assertEqual(j.once(), "music"); self.assertLess(self.t - at[0], 1); self.assertLess(self.asked[-1][0], at[0])

    def test_at_five_it_stops(self):
        self.t = nightly.time.mktime((2027, 1, 12, 4, 59, 0, 0, 0, -1)); j = self.job([str(i) for i in range(300)]); self.assertEqual(j.once(), "it is 5 o'clock"); self.assertLess(self.t, nightly.time.mktime((2027, 1, 12, 5, 0, 3, 0, 0, -1)))

    def test_so_many_a_night_also_after_a_restart(self):
        with unittest.mock.patch.object(nightly, "MOST", 5):
            t = [str(i) for i in range(12)]; self.bad = lambda n: 401 if n > 3 else None; self.assertIn("refuses", self.job(t).once()); self.assertEqual(len(self.names()), 4); self.bad = lambda n: None
            self.assertEqual(self.job(t).once(), "enough for a night"); self.assertEqual(len(self.names()), 6); self.job(t).once(); self.assertEqual(len(self.names()), 6); self.t += DAY; self.job(t).once(); self.assertEqual(len(self.names()), 11)

    def test_slowly_and_patiently(self):
        self.top = {"mA": ["One"]}; self.ids = {"One": ["1"]}; self.bad = lambda n: b"<html>" if n < 5 else None; self.job("AB").once(); w = [b[0] - a[0] for a, b in zip(self.asked, self.asked[1:])]
        self.assertEqual([round(x) for x in w[:4]], [5, 10, 30, 60]); self.assertGreaterEqual(min(w), 1.1 - .01); self.assertEqual(len({r.full_url for _, r in self.asked[:5]}), 1); self.assertEqual(len(self.s.songs("a")), 1)

    def test_they_stay_busy(self):
        self.bad = lambda n: 503; self.assertEqual(self.job("AB").once(), "ListenBrainz stayed busy"); self.assertEqual(len(self.asked), len(nightly.PAUSES) + 1); self.assertEqual(self.s.asked(), {})

    def test_musicbrainz_is_busy_the_others_go_on(self):
        t = [str(i) for i in range(12)]; self.who = {n: "mb" + n for n in t}; j = self.job(t); real = self.open; till = self.t + 700
        for i in range(6): j.pick.towns[str(i)]["mb"] = None
        def some(r, timeout=0):
            if "musicbrainz" in r.full_url and self.t < till: self.asked.append((self.t, r)); raise urllib.error.HTTPError(r.full_url, 503, "", email.message.Message(), io.BytesIO())
            return real(r, timeout)
        with unittest.mock.patch.object(nightly.urllib.request, "urlopen", some): self.assertEqual(j.once(), "nothing left")
        n = self.names(); self.assertEqual((sorted(n[:6], key=int), sorted(n[6:])), (t[6:], sorted("b" + x for x in t[:6]))); m = [x for x, r in self.asked if "musicbrainz" in r.full_url]; self.assertEqual([round(b - a) for a, b in zip(m, m[1:])][3:7], [60, 120, 240, 480]); self.assertIn("MusicBrainz 7 times", self.log[0])

    def test_musicbrainz_stays_busy(self):
        j = self.job("AB"); j.pick.towns["0"]["mb"] = None; real = self.open
        def some(r, timeout=0):
            if "musicbrainz" in r.full_url: self.asked.append((self.t, r)); raise OSError
            return real(r, timeout)
        with unittest.mock.patch.object(nightly.urllib.request, "urlopen", some): self.assertEqual(j.once(), "it is 5 o'clock")
        self.assertEqual(self.names(), ["B"]); self.assertLessEqual(len(self.asked), len(nightly.PAUSES) + 4); self.assertEqual(list(self.s.asked()), ["b"])
        m = [t for t, r in self.asked if "musicbrainz" in r.full_url]; self.assertEqual([round(b - a) for a, b in zip(m, m[1:])][:10], [*nightly.PAUSES, 1800])      # the last step again, until five

    def test_what_the_pc_asked(self):
        """Not again within a month; who they are, needn't be asked; an address that died since, is."""
        self.top = {"idC": ["One"]}; self.ids = {"One": ["1"]}; j = self.job("ABCD", [("d", "Dead", "x", "listenbrainz", 1)]); [j.pick.towns[i].update(mb=None) for i in "0123"]
        tops = {"a": {"a": "A", "mb": "idA", "s": [["Gone", "", "r", ""]]}, "b": {"a": "B", "mb": "idB", "s": [["Later", "", "r", ""]]}, "d": {"a": "D", "mb": "idD", "s": []}}
        l = songsdb.answered(tops, {"a/gone": ""}, {"b": "idB", "c": "idC"}, [], [], self.t); self.assertEqual(l, {"a": (int(self.t), "idA"), "b": (0, "idB"), "c": (0, "idC"), "d": (int(self.t), "idD")})
        c = sqlite3.connect(self.d + "/songs.db"); c.executemany("insert into asked values (?, ?, ?)", [(k, *x) for k, x in l.items()]); c.commit(); c.close(); self.s.fail("d", "spotify:track:x", True)
        self.assertEqual(songsdb.before(self.d + "/songs.db"), [(k, *x) for k, x in sorted(l.items())]); j.once(); n = [r.full_url.rsplit("/", 1)[1] for _, r in self.asked if "top-rec" in r.full_url]
        self.assertEqual((n[0], sorted(n)), ("idD", ["idB", "idC", "idD"])); self.assertFalse([1 for _, r in self.asked if "musicbrainz" in r.full_url])
        self.t += 9 * DAY; self.assertEqual(j.artists(self.t), []); self.t += 22 * DAY; self.assertIn("a", [x[0] for x in j.artists(self.t)])
        mine = self.s.finds.execute("select k, at, mb from asked").fetchall(); home = songsdb.answered(tops, {}, {}, [("a", 5, "idA")], mine, self.t); self.assertEqual(home["a"], (5, "idA")); self.assertEqual(home["c"][1], "idC"); self.assertGreater(home["c"][0], 0)

    def test_the_trace_says_it_all(self):
        self.top = {"mA": ["One", "Two"]}; self.ids = {"One": ["1"]}; self.bad = lambda n: b"<html>" if n < 3 else b'{"x": 1}' if n == 7 else None; j = self.job("AB"); self.loud = True; j.once(); j.once(); self.loud = False; self.t += 700; j.once(); l = open(self.d + "/log").read().splitlines(); t = [x[20:] for x in l]
        self.assertTrue(l[0].startswith("2027-01-12 03:00:30 music plays")); self.assertIn("begins: 2 artists due, 0 of them first who they are; 500 may be asked tonight", t[1]); self.assertEqual(t[2:4], ["api.listenbrainz.org is busy (a page for browsers): resting %d s" % s for s in (5, 10)]); self.assertTrue(any(x.startswith("A: ") for x in t)); self.assertTrue(t[-1].startswith("ends: 2 artists asked")); self.assertNotIn("secret", str(l))
        with open(self.d + "/log", "a") as f: f.write("x" * nightly.FULL)
        j.trace("again %d", 1); self.assertEqual(len(open(self.d + "/log").read().splitlines()), 1); self.assertTrue(os.path.exists(self.d + "/log.1")); j.file = "/nonexistent/x"; j.trace("no place")

    def test_an_odd_answer_about_one_doesnt_end_the_night(self):
        self.bad = lambda n: 400 if n == 1 else b'{"x": 1}' if n == 2 else None; self.assertEqual(self.job("ABC").once(), "nothing left"); self.assertEqual(len(self.s.asked()), 3)

    def test_the_token_goes_to_listenbrainz_only(self):
        self.who = {"New": "mb9"}; self.top = {"mb9": ["One"]}; j = self.job(["New"]); j.pick.towns["0"]["mb"] = None; j.once(); self.assertEqual(len(self.asked), 4)
        for _, r in self.asked: self.assertEqual(r.has_header("Authorization") and r.get_header("Authorization"), "Token secret" if r.full_url.startswith("https://api.listenbrainz.org/") else False); self.assertNotIn("secret", str(self.log)); self.assertNotIn("Authorization", r.headers)
        self.assertEqual(self.s.asked()["new"][1], "mb9")

    def test_switched_off_or_without_token(self):
        j = self.job("A"); open(self.d + "/off", "w").close(); j.once(); os.remove(self.d + "/off"); os.remove(self.d + "/token"); [j.once() for _ in range(3)]; self.assertEqual((self.asked, self.log), ([], ["nightly: no ListenBrainz token"]))

    def test_the_nights_go_by(self):
        """run() itself, for three days: every artist once, then nothing."""
        class End(BaseException): pass
        j = self.job([str(i) for i in range(12)]); real = nightly.time.sleep
        def sleep(s):
            real(s)
            if self.t > self.t0 + 3 * DAY: raise End
        with unittest.mock.patch.object(nightly, "MOST", 5), unittest.mock.patch.object(nightly.time, "sleep", sleep): self.assertRaises(End, j.run)
        self.assertEqual(sorted(map(int, self.names())), list(range(12))); self.assertEqual(len([l for l in self.log if "asked" in l]), 3)

    def test_the_pc_waits_for_the_box(self):
        self.t = nightly.time.mktime((2027, 1, 12, 3, 30, 0, 0, 0, -1))
        with unittest.mock.patch("builtins.print"): collect_lib.box_time()
        self.assertEqual(nightly.time.localtime(self.t)[3:5], (5, 0)); t = self.t; collect_lib.box_time(); self.assertEqual(self.t, t)

    def test_does_the_box_play(self):
        b = route.Box(); st = lambda s="STOPPED", src=None, by=False: {"state": s, "output": {"source": src, "bypass": by}}
        for d, x in ((st(), False), (st("PLAYING"), True), (st(src="airplay"), True), (st(by=True), True), ({}, True), (None, True)):
            b.ask = lambda p, d=d: d; self.assertEqual(b.sounds(), x, d)
        def no(p): raise OSError
        b.ask = no; self.assertTrue(b.sounds())


if __name__ == "__main__": unittest.main()
