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
        t, a = self.names.get(u, ("Radio song", "R")); self.st.update(uri=u, title=t, artist=a, position=0, status="playing")

    def ctl(self, *a):
        self.said.append(a)
        if a[0] == "add-to-queue" and a[1] not in self.bad: self.q.append(a[1])
        if a[0] == "next": self.start(self.q.pop(0) if self.q else "x")
        if a[0] == "activate": self.st["active"] = True
        if a == ("play",): self.st["status"] = "playing"
        elif a[0] == "play": self.start(a[1])
        return ""


def shown(l, n):
    """Spotify's client shows no more than n."""
    q = route.Seen(l[:n]); q.whole = len(l) < n; return q


def songs(*n): return [{"id": "s%d" % i} for i in n]
def liked(*t): return [{"t": x, "uri": U % (500 + i), "img": ""} for i, x in enumerate(t)]
TOWNS = {"s%d" % i: {"k": "artist%d" % i, "a": "Artist%d" % i, "t": "Title%d" % i, "uri": "", "img": "", "liked": []} for i in range(1, 10)}
TOWNS["m1"] = {"k": "gold", "own": True, "a": "Gold1", "t": "L1", "uri": "", "img": "", "liked": liked("L1", "L2", "L2 - Live", "L3", "L4")}


def here(r):
    """Commits are over when they return; while one waits the finder works."""
    def until(f, seconds):
        for _ in range(int(seconds / .5)):
            if f(): return True
            r.look(); route.time.sleep(.5)
        return bool(f())
    r.spawn, r.until = lambda f, *a: f(*a), until; return r


class RouteTest(unittest.TestCase):
    def setUp(self):
        route.time = type("T", (), {"time": staticmethod(lambda: 5000), "strftime": staticmethod(lambda *a: ""), "gmtime": staticmethod(lambda *a: 0), "sleep": staticmethod(lambda s: None), "monotonic": staticmethod(lambda: 0)})
        self.f = Fake(); self.p = packs.Songs(self.f, TOWNS, rng=random.Random(1)); self.r = here(route.Route(self.f, self.p))

    def go(self, *n):
        self.r.replace(songs(*n))
        while self.r.look(): pass
        self.r.step()

    def ids(self): return [(s["id"], s["state"]) for s in self.r.state()["route"]]
    def lined(self): return [s["id"] for s in self.r.state()["queue"]]
    def turn(self): self.f.start(self.f.q.pop(0) if self.f.q else "x"); self.r.step()       # the next song begins
    def now(self): return self.r.state()["playing"].get("id")

    def test_nothing_reaches_spotify_without_a_commit(self):
        self.go(1, 2, 3); self.f.st["position"] = 199
        for _ in range(9): self.r.once()
        self.turn(); self.assertEqual((self.f.q, self.f.said), ([], [])); self.assertEqual([i for i, _ in self.ids()], ["s1", "s2", "s3"])

    def test_commit_then_it_plays_in_order(self):
        self.go(1, 2, 3); self.assertTrue(self.r.commit()); self.assertEqual(self.f.q, [U % 1, U % 2, U % 3]); self.assertEqual((self.ids(), self.lined()), ([], ["s1", "s2", "s3"])); heard = []
        for left in ([2, 3], [3], []): self.turn(); heard.append(self.now()); self.assertEqual(self.lined(), ["s%d" % i for i in left])
        self.assertEqual(heard, ["s1", "s2", "s3"]); self.turn(); self.assertIsNone(self.now()); self.assertEqual([a[0] for a in self.f.said], ["add-to-queue"] * 3)

    def test_a_second_commit_goes_to_the_tail(self):
        self.go(1, 2); self.r.commit(); self.go(3, 4); self.assertEqual((self.lined(), self.ids()), (["s1", "s2"], [("s3", "found"), ("s4", "found")])); self.turn(); self.r.commit(); self.assertEqual(self.f.q, [U % 2, U % 3, U % 4]); self.assertEqual(self.lined(), ["s2", "s3", "s4"])

    def test_staged_songs_can_be_taken_off_and_moved(self):
        self.go(1, 2, 3); self.go(3, 1); self.r.commit(); self.assertEqual(self.f.q, [U % 3, U % 1])

    def test_committed_songs_are_no_longer_the_pages_to_change(self):
        self.go(1, 2); self.r.commit(); self.r.replace([]); self.assertEqual(self.lined(), ["s1", "s2"]); self.go(1, 5); self.assertEqual(self.ids(), [("s5", "found")])       # nor twice

    def test_only_what_the_page_showed_is_committed(self):
        self.go(1, 2, 3); self.r.commit(["s1", "s3", "zz"]); self.assertEqual((self.lined(), self.ids()), (["s1", "s3"], [("s2", "found")]))

    def test_songs_still_looked_for_go_too_missing_ones_stay(self):
        """The button doesn't wait for the finder, nor does the order change."""
        self.f.lost.add("Title9"); self.r.replace(songs(9, 1, 2)); self.assertEqual([s for _, s in self.ids()], ["new"] * 3); self.assertTrue(self.r.commit()); self.assertEqual((self.lined(), self.ids()), (["s1", "s2"], [("s9", "missing")])); self.assertEqual(self.f.q, [U % 1, U % 2]); self.assertFalse(self.r.commit())

    def test_a_search_that_never_ends_holds_nobody_up_for_long(self):
        self.go(1, 3); self.r.replace(songs(1, 2, 4, 3)); self.r.look = lambda: False; n = [0]; route.time.sleep = staticmethod(lambda s: n.__setitem__(0, n[0] + s)); self.r.commit(); self.assertEqual((self.lined(), self.ids()), (["s1", "s3"], [("s2", "new"), ("s4", "new")])); self.assertLess(n[0], 40); self.assertFalse(self.r.state()["busy"])

    def test_known_songs_are_ready_at_once(self):
        T = {k: dict(t, uri=U % int(k[1:])) if k in ("s1", "s2") else t for k, t in TOWNS.items()}; self.p = packs.Songs(self.f, T, rng=random.Random(1)); self.r = here(route.Route(self.f, self.p)); self.r.replace(songs(1, 3, 2) + [{"id": "m1"}]); self.assertEqual(self.ids(), [("s1", "found"), ("s3", "new"), ("s2", "found"), ("m1", "found")])

    def test_three_finders_share_the_work(self):
        import time as clock
        real, n = self.f.find, []
        def slow(s, a): n.append(a); clock.sleep(.15); return real(s, a)
        self.f.find = slow; route.time.sleep = staticmethod(clock.sleep); self.r = route.Route(self.f, self.p); t = clock.monotonic()
        for _ in range(3): threading.Thread(target=self.r.finder, daemon=True).start()
        self.r.replace(songs(1, 2, 3, 4, 5, 6)); self.r.commit()        # at once, as somebody quick does
        while self.r.state()["busy"] and clock.monotonic() - t < 8: clock.sleep(.02)
        self.assertEqual(self.lined(), ["s%d" % i for i in range(1, 7)]); self.assertEqual(sorted(n), ["Artist%d" % i for i in range(1, 7)])

    def test_plays_on_another_device_it_goes_there(self):
        """A laptop has Spotify: its queue is fed, and the music stays there."""
        self.f.st["active"] = False; self.go(1, 2); self.r.commit(); self.assertEqual(self.f.said, [("add-to-queue", U % 1), ("add-to-queue", U % 2)]); self.turn(); self.assertEqual((self.now(), self.lined(), self.f.st["active"]), ("s1", ["s2"], False)); self.assertTrue(self.r.state()["going"])

    def test_nothing_plays_the_box_starts(self):
        self.f.st.update(active=False, status="paused"); self.go(1, 2, 3); self.r.step(); self.assertFalse(self.r.state()["going"]); self.r.commit(); self.assertEqual(self.f.said[:2], [("activate",), ("play", U % 1)]); self.r.step(); self.assertEqual((self.now(), self.lined(), self.f.q), ("s1", ["s2", "s3"], [U % 2, U % 3])); self.assertTrue(self.f.st["active"])

    def test_paused_with_songs_waiting_goes_on_and_adds_at_the_tail(self):
        self.go(1, 2); self.r.commit(); self.turn(); self.f.st["status"] = "paused"; self.r.step(); self.go(3); self.r.commit(); self.assertEqual(self.f.q, [U % 2, U % 3]); self.assertEqual((self.f.said[-1], self.now()), (("play",), "s1"))
        self.f.st["status"] = "paused"; self.r.step(); self.assertTrue(self.r.commit()); self.assertEqual((self.f.st["status"], self.f.q), ("playing", [U % 2, U % 3]))       # nothing new: just go on

    def test_nothing_to_commit(self):
        self.assertFalse(self.r.commit()); self.go(1); self.r.commit(); self.r.replace([]); n = len(self.f.said); self.assertFalse(self.r.commit()); self.assertEqual(len(self.f.said), n)

    def test_spotify_fails_halfway_nothing_is_lost_or_doubled(self):
        real, n = self.f.ctl, [0]
        def two(*a): n[0] += 1; return real(*a) if n[0] <= 2 else None
        self.f.ctl = two; self.go(1, 2, 3, 4); self.r.commit(); self.assertEqual((self.lined(), self.ids()), (["s1", "s2"], [("s3", "found"), ("s4", "found")])); self.assertIn("2 songs are still here", self.r.state()["note"]); self.assertFalse(self.r.state()["busy"])
        self.f.ctl = real; self.r.commit(); self.assertEqual(self.f.q, [U % i for i in (1, 2, 3, 4)])

    def test_spotifys_client_is_away(self):
        self.f.queued = lambda: None; self.go(1, 2); self.r.commit(); self.assertEqual((self.lined(), self.f.said), ([], [])); self.assertIn("didn't answer", self.r.state()["note"]); self.r.replace(songs(1, 2)); self.assertEqual(self.r.state()["note"], "")

    def test_song_spotify_doesnt_take(self):
        """It says "ok" to anything: another by the artist waits in staging."""
        self.f.bad.add(U % 1); self.go(1, 2); self.r.commit(); self.r.look(); self.assertEqual(self.lined(), ["s2"]); s = self.r.state()["route"]; self.assertEqual((s[0]["id"], s[0]["state"], "other" in s[0]["t"]), ("s1", "found", True))

    def test_the_queue_shows_the_songs_late(self):
        """Seen on 28 December 2026: twelve songs took five seconds."""
        real, n = self.f.queued, [0]
        def late(): n[0] += 1; return real()[:max(0, n[0] - 3)]
        self.f.queued = late; self.go(1, 2, 3); self.r.commit(); self.assertEqual((self.lined(), self.ids()), (["s1", "s2", "s3"], []))

    def test_a_crash_doesnt_block_the_next_commit(self):
        self.go(1, 2); real = self.r.taken; self.r.taken = lambda s: 1 / 0; self.r.commit(["s1"]); self.assertFalse(self.r.state()["busy"]); self.r.taken = real; self.assertTrue(self.r.commit()); self.assertEqual(self.lined(), ["s1", "s2"])

    def test_no_answer_though_spotify_took_it(self):
        real = self.f.ctl; self.f.ctl = lambda *a: (real(*a), None)[1]; self.go(1, 2); self.r.commit(); self.assertEqual((self.lined(), self.f.q), (["s1", "s2"], [U % 1, U % 2]))

    def test_the_power_goes_during_a_commit(self):
        import tempfile
        class Off(BaseException): pass
        for early in (False, True):
            with tempfile.TemporaryDirectory() as d:
                self.setUp(); f = d + "/route.json"; self.r.file = f; self.go(1, 2, 3, 4); real = self.f.ctl; n = [0]
                def dies(*a):
                    n[0] += 1; real(*a)
                    if n[0] == 2:
                        with open(f) as x: kept.append(x.read())
                        raise Off
                kept = []; self.f.ctl = dies; self.assertRaises(Off, self.r.commit)
                with open(f, "w") as x: x.write(kept[0])       # as it was that moment
                self.f.ctl = real; self.r = here(route.Route(self.f, self.p, f))
                route.time.monotonic = staticmethod(lambda: 20)
                if not early: self.r.once(); self.assertEqual((self.lined(), self.ids()), (["s1", "s2"], [("s3", "found"), ("s4", "found")]))
                self.r.commit(); self.assertEqual(self.f.q, [U % i for i in (1, 2, 3, 4)]); self.assertEqual(self.lined(), ["s1", "s2", "s3", "s4"])

    def test_no_answer_and_it_began_at_once(self):
        """Seen once in 1200 simulated evenings: added as the last song ended."""
        real = self.f.ctl
        def ends(*a): real(*a); self.f.start(self.f.q.pop(0)); return None
        self.f.ctl = ends; self.go(1); self.r.commit(); self.r.step(); self.assertEqual((self.ids(), self.now()), ([], "s1"))

    def test_the_far_end_of_a_long_queue_isnt_shown(self):
        t = [0]; route.time.monotonic = staticmethod(lambda: t[0]); self.f.names["z"] = ("Someone's", "else"); real = self.f.queued; self.f.queued = lambda: shown(real(), 80)
        self.f.q = ["z"] * 78; self.go(1, 2, 3, 4); self.r.commit(); self.assertEqual((self.lined(), self.ids()), (["s1", "s2", "s3", "s4"], []))
        for _ in range(90): t[0] += 1; self.r.step()
        self.assertEqual(self.lined(), ["s1", "s2", "s3", "s4"])

    def test_ten_songs_shown_after_a_change(self):
        """For two seconds; the rest isn't gone. But if it stays so, it is."""
        t = [0]; route.time.monotonic = staticmethod(lambda: t[0]); T = {"s%d" % i: dict(TOWNS["s1"], k="k%d" % i, a="Somebody%d" % i, t="Title%d" % i, uri=U % i) for i in range(1, 30)}; self.f.names.update({U % i: (T["s%d" % i]["t"], T["s%d" % i]["a"]) for i in range(1, 30)})
        self.p = packs.Songs(self.f, T, rng=random.Random(1)); self.r = here(route.Route(self.f, self.p)); real, n = self.f.queued, [10]; self.f.queued = lambda: shown(real(), n[0])
        self.go(*range(1, 30)); self.r.commit(); self.assertEqual((len(self.lined()), self.ids()), (29, []))
        for _ in range(20): t[0] += 1; self.r.step()
        self.assertEqual(len(self.lined()), 29); n[0] = 80
        for _ in range(20): t[0] += 1; self.r.step()
        n[0] = 10
        for _ in range(120): t[0] += 1; self.r.step()
        self.assertEqual(len(self.lined()), 10)

    def test_a_queued_song_started_by_hand(self):
        """Spotify keeps the queue then: nothing is behind us."""
        self.go(1, 2, 3); self.r.commit(); self.f.start(self.f.q[2])
        for _ in range(9): self.r.step()
        self.assertEqual(self.lined(), ["s1", "s2", "s3"]); self.turn(); self.assertEqual((self.lined(), self.now()), (["s2", "s3"], "s1"))

    def test_the_same_song_twice_in_the_queue(self):
        """The second copy hasn't begun when the first has."""
        self.go(1, 2, 3); self.r.commit(); self.r.queue.append(dict(self.r.queue[0])); self.f.q.append(self.f.q[0]); self.turn()
        for _ in range(3): self.r.step()
        self.assertEqual(self.lined(), ["s2", "s3", "s1"])
        for _ in range(3): self.turn(); [self.r.step() for _ in range(3)]
        self.assertEqual(self.lined(), [])

    def test_a_song_out_of_sight_looks_like_one_in_sight(self):
        """Seen on 29 December 2026: 85 songs, 38 taken for missing."""
        t = [0]; route.time.monotonic = staticmethod(lambda: t[0]); T = {"s%d" % i: dict(TOWNS["s1"], k="k%d" % i, a="Somebody%d" % i, t="Title%d" % i, uri=U % i) for i in range(1, 100)}; T["s97"].update(a="Somebody3", t="Title3 again"); self.f.names.update({U % i: (T["s%d" % i]["t"], T["s%d" % i]["a"]) for i in range(1, 100)})
        self.p = packs.Songs(self.f, T, rng=random.Random(1)); self.r = here(route.Route(self.f, self.p)); real = self.f.queued; self.f.queued = lambda: shown(real(), 80); self.f.bad.add(U % 40); self.go(*range(1, 100)); self.r.commit()
        self.assertEqual([i for i, _ in self.ids()], ["s40"]); self.assertEqual(len(self.lined()), 98)
        for _ in range(90): t[0] += 1; self.r.step()
        self.assertEqual(len(self.lined()), 98)

    def test_changes_while_a_commit_is_on_its_way(self):
        real = self.f.ctl
        def meanwhile(*a):
            if a == ("add-to-queue", U % 1): self.assertTrue(self.r.state()["busy"]); self.r.replace(songs(5)); self.assertFalse(self.r.commit())
            return real(*a)
        self.f.ctl = meanwhile; self.go(1, 2); self.r.commit(); self.assertEqual((self.lined(), [i for i, _ in self.ids()]), (["s1", "s2"], ["s5"]))

    def test_cleared_in_spotifys_app(self):
        t = [0]; route.time.monotonic = staticmethod(lambda: t[0]); self.go(1, 2, 3); self.r.commit(); self.f.q.pop(1)
        for _ in range(60): t[0] += 1; self.r.step()
        self.assertEqual(self.lined(), ["s1", "s3"]); self.f.q.clear()
        for _ in range(60): t[0] += 1; self.r.step()
        self.assertEqual(self.lined(), [])

    def test_skipped_in_spotifys_app(self):
        self.go(1, 2, 3); self.r.commit(); self.f.q.clear(); self.f.start(U % 3); self.r.step(); self.assertEqual((self.now(), self.lined()), ("s3", []))

    def test_missing_song_gives_way_to_another_by_the_artist(self):
        self.f.lost.add("Title1"); self.go(1); s = self.r.state()["route"][0]; self.assertEqual(s["state"], "found"); self.assertIn("Artist1 other", s["t"])

    def test_another_edition(self):
        self.go(1); self.r.commit(); self.f.q.clear(); self.f.st.update(uri="other", title="Title1 - Remastered", artist="Artist1", position=0); self.r.step(); self.assertEqual((self.now(), self.lined()), ("s1", []))

    def test_restart_keeps_both(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            self.r.file = d + "/route.json"; self.go(1, 2); self.r.commit(); self.go(3); self.r.save(); again = lambda: here(route.Route(self.f, self.p, d + "/route.json"))
            self.r = again(); self.assertEqual((self.lined(), self.ids()), (["s1", "s2"], [("s3", "found")])); self.turn(); self.assertEqual(self.now(), "s1"); self.r.commit(); self.assertEqual(self.f.q, [U % 2, U % 3])
            # as the service before the staging area wrote it
            old = lambda i, st: {"id": "s%d" % i, "a": "Artist%d" % i, "t": "Title%d" % i, "uri": U % i, "img": "", "state": st, "night": False}
            with open(d + "/route.json", "w") as f: json.dump({"songs": [old(4, "handed"), old(5, "found")], "dropped": [], "done": [None, None], "trail": []}, f)
            self.r = again(); self.assertEqual((self.lined(), self.ids()), (["s4"], [("s5", "found")]))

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
        self.assertEqual(ask("/api/commit", b"{}"), 403); self.r.look(); self.assertEqual(ask("/api/commit", b'{"ids": ["s1"]}', **J), 200); self.assertEqual(self.f.q, [U % 1]); self.assertEqual(ask("/api/state", Host="evil.example.com"), 403); self.assertEqual(ask("/covers/../route.py"), 404); self.assertEqual(ask("/api/route", b"[1]", **J), 400); s.shutdown()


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
