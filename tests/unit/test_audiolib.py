"""audiolib: clicks, the queue, the caches, the stars and the HTTP API."""
import http.client
import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock

import common

A = common.load("audiolib")
A.log.disabled = True


def item(i):
    return {"id": f"t{i}", "title": f"T{i}", "artist": "A", "album": "", "art": "",
            "url": f"http://m/{i}.flac", "rate": 44100, "bits": 16, "didl": "<item/>"}


class FakeRadio:
    stations = {"fip": {"id": "fip"}}

    def item(self, sid):
        return dict(item(sid), radio=sid)


class FakePlayer(A.Player):
    """The real Player with a simulated gmrender."""

    def __init__(self):
        self.started, self.calls = [], []
        self.state, self.uri, self.rel = "STOPPED", "", 0
        super().__init__(0, FakeRadio())

    def _watch(self):
        pass                            # run by watch() below

    def watch(self, rounds=1):
        """Run the real watcher for some rounds."""
        n = [0]

        class Stop(Exception):
            pass

        def sleep(s):
            if s == 1:
                n[0] += 1
                if n[0] > rounds:
                    raise Stop
        real, A.time = A.time, common.Clock(time, time.monotonic())
        A.time.sleep = sleep
        try:
            A.Player._watch(self)
        except Stop:
            pass
        finally:
            A.time = real

    def avt(self, action, args=()):
        self.calls.append(action)
        if action == "SetAVTransportURI":
            self.uri = args[0][1]
        elif action == "Seek":
            self.rel = A.seconds(args[1][1])
        elif action == "Play":
            self.state = "PLAYING"
            self.started.append(self.uri)
        elif action == "Stop":
            self.state = "STOPPED"
        return (f"<RelTime>{A.clock(self.rel)}</RelTime>"
                f"<CurrentTransportState>{self.state}</CurrentTransportState>"
                f"<CurrentURI>{self.uri}</CurrentURI>")


class PlayerTest(unittest.TestCase):
    def setUp(self):
        self.p = FakePlayer()
        self.items = [item(i) for i in range(4)]

    def test_only_the_newest_click_plays(self):
        old, new = self.p.ticket(), self.p.ticket()
        self.assertFalse(self.p.play(self.items, 0, old))
        self.assertTrue(self.p.play(self.items, 1, new))
        self.assertEqual(self.p.started, ["http://m/1.flac"])

    def test_a_repeated_click_does_not_restart(self):
        self.p.play(self.items, 0, self.p.ticket())
        self.assertFalse(self.p.play(self.items, 0, self.p.ticket()))
        self.assertEqual(len(self.p.started), 1)

    def test_click_storm_starts_once(self):
        th = [threading.Thread(target=lambda: self.p.play(self.items, 2, self.p.ticket()))
              for _ in range(20)]
        [t.start() for t in th]
        [t.join() for t in th]
        self.assertEqual(len(self.p.started), 1)

    def test_a_click_with_shuffle_on_plays_that_song(self):
        many = [item(i) for i in range(60)]
        self.p.shuffle = True
        self.p.play(many, 5)
        self.assertEqual(self.p.started, ["http://m/5.flac"])
        self.assertEqual(self.p.queue[self.p.pos]["id"], "t5")

    def test_the_queue_advances_at_the_end(self):
        self.p.play(self.items, 2)
        self.p.watch()
        self.p.state = "STOPPED"
        self.p.watch()
        self.assertEqual(self.p.started[-1], "http://m/3.flac")
        self.p.watch()
        self.p.state = "STOPPED"
        self.p.watch()
        self.assertEqual(self.p.queue, [])
        self.assertEqual(len(self.p.started), 2)

    def test_another_controller_takes_over(self):
        self.p.play(self.items, 0)
        self.p.uri = "http://phone/x.flac"
        self.p.watch()
        self.assertEqual(self.p.queue, [])
        self.p.state = "STOPPED"
        self.p.watch()
        self.assertEqual(len(self.p.started), 1)

    def test_a_dropped_radio_reconnects(self):
        self.p.play_radio("fip")
        self.p.state = "STOPPED"
        self.p.watch()
        self.assertEqual(len(self.p.started), 2)

    def test_next_and_previous_stay_inside_the_queue(self):
        self.p.play(self.items, 0)
        self.p.step(-1)
        self.assertEqual(self.p.pos, 0)
        self.p.step(1)
        self.assertEqual(self.p.pos, 1)

    def test_late_queue_attaches_only_to_its_track(self):
        class Lib:
            fetch = lambda s, key: self.items
        self.p.play([self.items[1]], 0)
        self.p.attach_queue(Lib(), ("c", "x"), self.items[1])
        self.assertEqual((len(self.p.queue), self.p.pos), (4, 1))
        self.p.play([item(9)], 0)
        self.p.attach_queue(Lib(), ("c", "x"), self.items[1])
        self.assertEqual(len(self.p.queue), 1)


class StarsTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = d.name
        self.s = A.Stars(d.name)

    def test_kept_across_a_restart_and_only_once(self):
        self.s.add({"title": "One", "artist": "X"})
        _, added = self.s.add({"title": "one!", "artist": "x"})
        self.assertFalse(added)
        again = A.Stars(self.dir)
        self.assertEqual([i["title"] for i in again.items], ["One"])
        self.assertTrue(again.is_starred("ONE", "X"))

    def test_a_damaged_file_does_not_stop_the_service(self):
        with open(os.path.join(self.dir, "starred.json"), "w") as f:
            f.write('[{"title": ')
        self.assertEqual(A.Stars(self.dir).items, [])

    def test_art_path_cannot_escape(self):
        self.assertIsNone(self.s.art("../starred.json"))

    def test_filters(self):
        self.s.add({"title": "a", "artist": "x", "source": "Radio"})
        self.s.add({"title": "show", "source": "Radio"})
        self.s.add({"title": "b", "artist": "y", "source": "AirPlay"})
        self.assertEqual(len(self.s.query({"source": "radio"})), 2)
        self.assertEqual(len(self.s.query({"songs": "1"})), 2)
        self.assertEqual(self.s.query({"order": "asc", "limit": "1"})[0]["title"], "a")
        with self.assertRaises(ValueError):
            A.parse_when("yesterday")


class RecentTest(unittest.TestCase):
    """The last songs played: the list, and what counts as playing."""

    def setUp(self):
        self.r, self.t = A.Recent(None), 0.0
        self.addCleanup(setattr, A, "output_status", A.output_status)
        self.addCleanup(setattr, A, "shown", A.shown)

    def play(self, title, seconds, art=None, artist="X"):
        got = title and ({"title": title, "artist": artist, "source": "Spotify"}, art)
        for _ in range(0, seconds, 3):
            self.r.look(got, self.t)
            self.t += 3

    def titles(self):
        return [i["title"] for i in self.r.items]

    def test_newest_first_without_the_skipped_ones(self):
        self.play("One", 60)
        self.play("Skipped", 27)
        self.play("Two", 60)
        self.assertEqual(self.titles(), ["Two", "One"])

    def test_a_pause_does_not_count_and_does_not_start_over(self):
        self.play("One", 21)
        self.play(None, 600)
        self.play("One", 9)
        self.assertEqual(self.titles(), [])
        self.play("One", 12)
        self.assertEqual(self.titles(), ["One"])

    def test_the_same_song_twice_in_a_row_is_there_once(self):
        self.play("One", 200)
        self.play("Skipped", 6)
        self.play("One", 60)
        self.assertEqual(self.titles(), ["One"])
        self.play("Two", 60)
        self.play("One", 60)
        self.assertEqual(self.titles(), ["One", "Two", "One"])

    def test_only_the_last_ten(self):
        for i in range(13):
            self.play(f"T{i}", 36)
        self.assertEqual(self.titles(), [f"T{i}" for i in range(12, 2, -1)])

    def test_only_what_sounds_here_counts(self):
        songs = {"title": "S", "artist": "X", "source": "Spotify"}

        class Spotify:
            now = "playing"

            def status(self):
                return {"status": self.now}

            def song(self):
                return dict(songs)

        class Stations:
            stations = {"fip": {"meta": ("fip", 7)}, "plain": {"meta": None}}
            said = {}

            def latest(self, sid):
                return self.said, False

        class Box:
            spotify, radio = Spotify(), Stations()
            st = {}

            def status(self):
                return self.st
        box, out, np = Box(), {}, {}
        A.output_status, A.shown = lambda: out, lambda: np

        def title():
            got = A.playing_song(box)
            return got and got[0]["title"]
        self.assertIsNone(title())      # Spotify plays, but on another device
        out["source"] = "spotify"
        self.assertEqual(title(), "S")
        box.spotify.now = "paused"
        self.assertIsNone(title())
        out["source"] = "airplay"
        np.update(mode="airplay", title="A", artist=None, playing=True)
        self.assertEqual(title(), "A")
        np["playing"] = False
        self.assertIsNone(title())
        out["source"] = "upnp"
        box.st = {"state": "PLAYING", "track": {"title": "L"}}
        self.assertEqual(title(), "L")
        box.st["state"] = "PAUSED_PLAYBACK"
        self.assertIsNone(title())
        box.st = {"state": "PLAYING", "radio": {"id": "fip", "name": "FIP"}}
        self.assertIsNone(title())      # it hasn't said yet what it plays
        box.radio.said = {"title": "On air"}
        self.assertEqual(title(), "On air")
        box.st["radio"] = {"id": "plain", "name": "Plain"}
        box.radio.said = {}
        self.assertEqual(title(), "Plain")
        out["source"] = "spdif"
        self.assertIsNone(title())


class ApiTest(unittest.TestCase):
    """The real HTTP handler, a fake player, and a slow media server."""

    def setUp(self):
        lib = A.Library("x", "")
        lib.items["t1"] = item(1)

        def slow(key):
            time.sleep(1.5)
            return [item(i) for i in range(4)]
        lib.fetch = slow
        self.srv = A.ThreadingHTTPServer(("127.0.0.1", 0), A.Handler)
        self.srv.daemon_threads = True
        self.srv.lib, self.srv.player = lib, FakePlayer()
        self.srv.radio = FakeRadio()
        self.srv.recent = A.Recent(None)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)

    def req(self, method, path, body=None):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.server_port, timeout=5)
        c.request(method, path, None if body is None else json.dumps(body))
        r = c.getresponse()
        data = r.read()
        c.close()
        return r, data

    def test_a_click_does_not_wait_for_a_slow_server(self):
        t = time.monotonic()
        r, data = self.req("POST", "/api/play", {"container": "big", "item": "t1"})
        self.assertLess(time.monotonic() - t, 0.5)
        self.assertTrue(json.loads(data)["started"])
        time.sleep(2)
        self.assertEqual(len(self.srv.player.queue), 4)

    def test_queue_jump_and_seek(self):
        p = self.srv.player
        p.spotify = A.Spotify()         # not started: nothing active
        p._set_queue([item(i) for i in range(80)], 10)
        q = json.loads(self.req("GET", "/api/queue")[1])
        self.assertEqual((q["pos"], q["length"], q["items"][0]["pos"]), (10, 80, 7))
        self.assertNotIn("url", q["items"][0])
        r, _ = self.req("POST", "/api/play", {"queue": p.queue[12]["qid"]})
        self.assertEqual((r.status, p.pos), (200, 12))
        r, _ = self.req("POST", "/api/play", {"queue": 99999})
        self.assertEqual((r.status, p.pos), (409, 12))
        self.assertEqual(self.req("POST", "/api/play", {"queue": "x"})[0].status, 400)
        self.assertEqual(self.req("POST", "/api/control", {"action": "seek", "time": 75.4})[0].status, 200)
        self.assertIn("Seek", p.calls)
        self.assertEqual(self.req("POST", "/api/control", {"action": "seek", "time": "x"})[0].status, 400)

    def test_play_goes_to_the_paused_track_not_to_the_paused_spotify(self):
        p, asked = self.srv.player, []
        p.spotify = A.Spotify()
        p.spotify.status = lambda: {"active": True, "status": "paused"}
        p.spotify.control = lambda a: asked.append(a) or True
        p.state = "PAUSED_PLAYBACK"
        self.req("POST", "/api/control", {"action": "resume"})
        self.assertEqual((p.state, asked), ("PLAYING", []))
        p.state = "STOPPED"
        self.req("POST", "/api/control", {"action": "resume"})
        self.assertEqual(asked, ["resume"])

    def test_play_starts_the_waiting_queue_before_a_paused_airplay_or_spotify(self):
        p, asked = self.srv.player, []
        for k in ("airplay", "airplay_control", "output_status"):
            self.addCleanup(setattr, A, k, getattr(A, k))
        A.airplay = lambda src: {"playing": False, "title": "T", "remote": True}
        A.airplay_control = lambda s, a: asked.append(a) or True
        A.output_status = lambda: {"source": None}
        p.spotify = A.Spotify()
        p.spotify.status = lambda: {"active": True, "status": "paused"}
        p.spotify.control = lambda a: asked.append("spotify") or True
        p.queue = [p._entry(item(1)), p._entry(item(2))]
        st = json.loads(self.req("GET", "/api/status")[1])
        self.assertEqual((st["queue"]["first"], "airplay" in st), (True, False))
        self.req("POST", "/api/control", {"action": "pause"})
        self.req("POST", "/api/control", {"action": "resume"})
        self.assertEqual((p.uri, asked), (item(1)["url"], []))
        p.interrupted, p.held, p.held_at = True, "airplay", time.monotonic()
        self.assertIn("airplay", json.loads(self.req("GET", "/api/status")[1]))
        self.req("POST", "/api/control", {"action": "resume"})
        self.assertEqual(asked, ["resume"])

    def test_no_gap_while_airplay_pauses(self):
        """audiohub says "nothing plays" a second before nowplaying says
        "paused": Play in between must still reach the phone."""
        p, asked = self.srv.player, []
        for k in ("airplay", "airplay_control", "output_status"):
            self.addCleanup(setattr, A, k, getattr(A, k))
        air, src = {"playing": True, "title": "T", "remote": True}, "airplay"
        A.airplay = lambda s: air
        A.airplay_control = lambda s, a: asked.append((a, s["playing"])) or True
        A.output_status = lambda: {"source": src}
        p.spotify = A.Spotify()
        p.queue = [p._entry(item(1)), p._entry(item(2))]
        self.req("POST", "/api/control", {"action": "pause"})
        air = src = None
        st = json.loads(self.req("GET", "/api/status")[1])
        self.assertEqual((st["airplay"]["title"], st["airplay"]["playing"]), ("T", False))
        self.assertNotIn("first", st["queue"])
        self.req("POST", "/api/control", {"action": "resume"})
        self.assertEqual((asked, p.started), ([("pause", True), ("resume", False)], []))
        p.held_at -= 11                                 # the phone has left
        self.assertTrue(json.loads(self.req("GET", "/api/status")[1])["queue"]["first"])

    def test_play_all_shuffled(self):
        p, lib = self.srv.player, self.srv.lib
        p.spotify = A.Spotify()
        def children(oid, start, count):
            time.sleep(0.02 if count < 100 else 0.5)
            return {"containers": [], "total": 50,
                    "items": [item(i) for i in range(50)][start:start + count]}
        lib._children = children
        firsts = set()
        for _ in range(6):
            p.started_at = 0
            t = time.monotonic()
            self.req("POST", "/api/play", {"container": "all", "shuffle": True})
            self.assertLess(time.monotonic() - t, 0.4)      # not after all 50
            firsts.add(p.uri)
            time.sleep(0.8)
        self.assertGreater(len(firsts), 1)
        self.assertEqual(len(p.queue), 50)
        self.assertTrue(json.loads(self.req("GET", "/api/queue")[1])["shuffle"])
        self.req("POST", "/api/queue", {"shuffle": False})
        self.assertEqual([x["title"] for x in p.queue], [item(i)["title"] for i in range(50)])

    def test_undo_is_offered_and_taken(self):
        p = self.srv.player
        p.spotify = A.Spotify()
        p.play([item(5), item(6)], 0)
        r = json.loads(self.req("POST", "/api/queue", {"clear": True})[1])
        self.assertEqual(self.req("POST", "/api/queue", {"undo": r["undo"]})[0].status, 200)
        self.assertEqual(len(p.queue), 2)
        self.assertEqual(self.req("POST", "/api/queue", {"undo": r["undo"]})[0].status, 409)
        self.assertNotIn("undo", json.loads(self.req("POST", "/api/queue", {"remove": p.queue[1]["qid"]})[1]))

    def test_the_page_is_kept_but_checked(self):
        """An update of the box must show at once, yet nothing is sent twice."""
        self.srv.page = common.path("audiolib", "index.html")
        for p, kind in (("/", "text/html"), ("/app.js", "text/javascript"),
                        ("/preact.js", "text/javascript"), ("/status", "text/html")):
            r, data = self.req("GET", p)
            self.assertEqual((r.status, r.headers["Cache-Control"]), (200, "no-cache"), p)
            self.assertTrue(r.headers["Content-Type"].startswith(kind))
            c = http.client.HTTPConnection("127.0.0.1", self.srv.server_port, timeout=5)
            c.request("GET", p, headers={"If-None-Match": r.headers["ETag"]})
            r2 = c.getresponse()
            self.assertEqual((r2.status, r2.read()), (304, b""), p)
            c.close()
        self.assertEqual(self.req("GET", "/audiolib")[0].status, 404)
        self.assertEqual(self.req("GET", "/../audiolib")[0].status, 404)

    def test_media_server_gone_is_an_error_not_a_hang(self):
        def gone(*a):
            raise OSError("no route to host")
        self.srv.lib.fetch = self.srv.lib._children = gone
        r, _ = self.req("POST", "/api/play", {"container": "c"})
        self.assertEqual(r.status, 502)

    def test_a_recent_song_can_be_starred_with_its_cover(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.srv.stars = A.Stars(d.name)
        kicks = []
        self.srv.link = type("Link", (), {"kick": lambda self: kicks.append(1)})()
        for t in range(0, 40, 3):
            self.srv.recent.look(({"title": "One", "artist": "X", "source": "AirPlay"}, b"jpeg"), t)
        e = json.loads(self.req("GET", "/api/recent")[1])[0]
        self.assertEqual((e["title"], e["starred"], "_art" in e), ("One", False, False))
        self.assertEqual(self.req("GET", e["art"])[1], b"jpeg")
        self.assertEqual(self.req("GET", "/api/recent/art/nope")[0].status, 404)
        r = json.loads(self.req("POST", "/api/star", {"recent": e["id"]})[1])
        self.assertEqual((r["added"], len(kicks)), (True, 1))
        self.assertEqual(self.req("GET", r["entry"]["art"])[1], b"jpeg")
        self.assertTrue(json.loads(self.req("GET", "/api/recent")[1])[0]["starred"])
        self.assertEqual(self.req("POST", "/api/star", {"recent": "gone"})[0].status, 404)

    def test_other_sites_may_read_but_not_control(self):
        r, _ = self.req("GET", "/api")
        self.assertEqual(r.getheader("Access-Control-Allow-Origin"), "*")
        r, _ = self.req("OPTIONS", "/api/play")
        self.assertNotIn("POST", r.getheader("Access-Control-Allow-Methods"))
        r, _ = self.req("POST", "/api/play", {"radio": "nope"})
        self.assertEqual(r.status, 404)
        self.assertIsNone(r.getheader("Access-Control-Allow-Origin"))

    def test_spotify_playlists(self):
        p, asked, uri = self.srv.player, [], "spotify:playlist:" + "a1" * 11
        with tempfile.TemporaryDirectory() as d:
            pl = self.srv.playlists = A.Playlists(d)
            pl.lookup = lambda u: ("daylist", "")
            p.spotify = A.Spotify()
            p.spotify.start_list = lambda u, s: asked.append((u, s))
            p.spotify.status = lambda: {"context_uri": uri, "context": "sunny morning"}
            self.assertEqual(self.req("POST", "/api/play", {"spotify": uri})[0].status, 404)
            self.assertEqual(self.req("POST", "/api/playlists", {"add": "nonsense"})[0].status, 409)
            self.assertEqual(self.req("POST", "/api/playlists", {})[0].status, 400)
            self.assertEqual(self.req("POST", "/api/playlists", {"add": "playing"})[0].status, 200)
            self.assertEqual(json.loads(self.req("GET", "/api/playlists")[1])[0]["id"], uri)
            self.assertEqual(self.req("POST", "/api/play", {"spotify": uri, "shuffle": True})[0].status, 200)
            self.assertEqual(asked, [(uri, True)])
            self.assertEqual(self.req("POST", "/api/playlists", {"remove": uri})[0].status, 200)
            self.assertEqual(json.loads(self.req("GET", "/api/playlists")[1]), [])

    def test_kept_songs(self):
        """Files with their name, in part, as queue items; and only those listed."""
        p = self.srv.player
        with tempfile.TemporaryDirectory() as d, unittest.mock.patch.object(A, "KEPT_DIR", d):
            self.assertEqual(self.req("POST", "/api/play", {"kept": ""})[0].status, 404)
            song = {"title": 'Say "what"/é', "artist": "Me & <You>", "album": "", "art": "", "rate": 48000, "bits": 0,
                    "mime": "audio/mp4", "seconds": 200.4}
            for k in "ab":
                with open(f"{d}/{k}.m4a", "wb") as f:
                    f.write(bytes(range(100)))
            with open(d + "/index.json", "w") as f:
                json.dump([dict(song, id="b", file="b.m4a", title="B"), dict(song, id="a", file="a.m4a", art="a.jpg")], f)
            with open(d + "/a.jpg", "wb") as f:
                f.write(b"jpeg")
            r, b = self.req("GET", "/api/kept/a/song?save=1")
            self.assertEqual((r.status, b, r.getheader("Content-Type")), (200, bytes(range(100)), "audio/mp4"))
            self.assertEqual(r.getheader("Content-Disposition"),
                             "attachment; filename*=UTF-8''Me%20%26%20%20You%20%20-%20Say%20%20what%20%C3%A9.m4a")
            for ask, code, want in (("bytes=10-19", 206, range(10, 20)), ("bytes=90-", 206, range(90, 100)),
                                    ("bytes=-5", 206, range(95, 100)), ("bytes=5-999", 206, range(5, 100)),
                                    ("bytes=100-", 416, ()), ("nonsense", 200, range(100))):
                c = http.client.HTTPConnection("127.0.0.1", self.srv.server_port, timeout=5)
                c.request("GET", "/api/kept/a/song", headers={"Range": ask})
                r = c.getresponse()
                self.assertEqual((r.status, r.read()), (code, bytes(want)), ask)
                c.close()
            self.assertEqual(self.req("GET", "/api/kept/a/art")[1], b"jpeg")
            self.assertEqual(self.req("GET", "/api/cover?item=kept/a")[1], b"jpeg")
            for bad in ("b/art", "c/song", "../index.json", "a", "", "%2e%2e/song"):
                self.assertEqual(self.req("GET", "/api/kept/" + bad)[0].status, 404, bad)
            self.assertEqual(self.req("POST", "/api/play", {"kept": "a"})[0].status, 200)
            self.assertEqual(([x["id"] for x in p.queue], p.pos), (["kept/b", "kept/a"], 1))
            A.ET.fromstring("<x xmlns:dc='a' xmlns:upnp='b'>" + p.queue[1]["didl"] + "</x>")
            shown = A.parse_didl('<DIDL-Lite xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/" xmlns:dc="http://purl.org/dc/elements/1.1/" '
                                 'xmlns:upnp="urn:schemas-upnp-org:metadata-1-0/upnp/">' + p.queue[1]["didl"] + "</DIDL-Lite>")["items"][0]
            self.assertEqual((shown["title"], shown["art"]), (song["title"], f"http://127.0.0.1:{self.srv.server_port}/api/kept/a/art"))
            self.assertEqual(self.req("GET", p.uri.split(str(self.srv.server_port))[1])[1], bytes(range(100)))
            self.assertEqual(self.req("POST", "/api/play", {"kept": "gone"})[0].status, 404)

    def test_without_radiokeep_only_keep_is_missing(self):
        with unittest.mock.patch.object(A, "RADIOKEEP", "http://127.0.0.1:9"):
            for m, path, body in (("GET", "/api/keep", None), ("GET", "/api/kept", None), ("POST", "/api/keep", {"minutes": 5})):
                self.assertEqual(self.req(m, path, body)[0].status, 503)

    def test_what_radiokeep_follows(self):
        """Only a station that has the output, and no question to the player."""
        p = self.srv.player
        on = lambda: json.loads(self.req("GET", "/api/radio/on")[1])
        with unittest.mock.patch.object(A, "output_status", lambda: {"source": src}):
            src = "upnp"
            self.assertEqual(on(), {})
            p.play_radio("fip")
            p.calls.clear()
            self.assertEqual(on(), {"id": "fip"})
            self.assertEqual(p.calls, [])
            src = "spotify"
            self.assertEqual(on(), {})
            src = "upnp"
            p.play([item(1)], 0)
            self.assertEqual(on(), {})

    def test_bad_json(self):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.server_port, timeout=5)
        c.request("POST", "/api/play", "{")
        self.assertEqual(c.getresponse().status, 400)
        c.close()


class LibraryTest(unittest.TestCase):
    def test_a_complete_listing_is_cached_then_expires(self):
        lib = A.Library("x", "")
        lib._keep(("c", "1"), [item(1)])
        self.assertEqual(len(lib.cached(("c", "1"))), 1)
        lib.LIST_TTL = -1
        self.assertIsNone(lib.cached(("c", "1")))



class QueueTest(unittest.TestCase):
    def setUp(self):
        self.p = FakePlayer()
        self.source = None
        self.addCleanup(setattr, A, "output_status", A.output_status)
        A.output_status = lambda: {"source": self.source}

    def names(self):
        return [x["title"] for x in self.p.queue]

    def titles(self, *n):
        return [item(i)["title"] for i in n]

    def test_add_at_the_end_and_next(self):
        p = self.p
        p.play([item(1), item(2)], 0)
        self.assertEqual(p.add([item(3)]), "queued")
        self.assertEqual(p.add([item(4), item(5)], soon=True), "queued")
        self.assertEqual(self.names(), self.titles(1, 4, 5, 2, 3))
        self.assertEqual((p.pos, len(p.started)), (0, 1))       # it plays on
        p.state = "STOPPED"
        p.watch()
        self.assertEqual((p.pos, p.uri), (1, item(4)["url"]))

    def test_the_same_track_twice(self):
        p = self.p
        p.play([item(1)], 0)
        p.add([item(1), item(1)])
        ids = [x["qid"] for x in p.queue]
        self.assertEqual(len(set(ids)), 3)
        self.assertTrue(p.edit(remove=ids[1]))
        self.assertEqual([x["qid"] for x in p.queue], [ids[0], ids[2]])

    def test_added_to_nothing_it_plays(self):
        self.assertEqual(self.p.add([item(1), item(2)]), "started")
        self.assertEqual((self.p.pos, self.p.uri), (0, item(1)["url"]))

    def test_added_while_spotify_plays_it_waits(self):
        p = self.p
        self.source = "spotify"
        self.assertEqual(p.add([item(1)]), "waiting")
        self.assertEqual(p.add([item(2)], soon=True), "waiting")
        p.watch(5)
        self.assertEqual((p.started, p.pos, len(p.queue)), ([], -1, 2))
        self.source = None
        p.resume()
        self.assertEqual((p.pos, p.uri), (0, item(2)["url"]))

    def test_a_waiting_queue_ignores_what_another_controller_plays(self):
        for interrupted in (False, True):
            p = self.p = FakePlayer()
            if interrupted:
                p.play([item(1), item(2)], 0)
                p.stop()
                p.undo_change(p.undo["id"])
            else:
                self.source = "airplay"
                p.add([item(1), item(2)])
                self.source = None
            n, pos = len(p.started), p.pos
            for p.state, p.uri in (("PLAYING", "http://phone/x"), ("STOPPED", "http://phone/x")):
                p.watch(2)
            self.assertEqual((len(p.started), p.pos, len(p.queue)), (n, pos, 2))
            p.resume()
            self.assertEqual(p.uri, item(1)["url"])

    def test_another_source_takes_over_and_the_queue_survives(self):
        p = self.p
        p.play([item(1), item(2), item(3)], 1)
        p.watch()
        self.source, p.state = "airplay", "STOPPED"     # audiohub stopped us
        p.watch(5)
        self.assertEqual((len(p.started), p.pos, len(p.queue)), (1, 1, 3))
        self.source = None
        p.watch(3)
        self.assertEqual(len(p.started), 1)
        p.resume()
        self.assertEqual((p.uri, p.pos), (item(2)["url"], 1))
        p.state = "STOPPED"             # and on it goes
        p.watch()
        self.assertEqual(p.uri, item(3)["url"])

    def test_edit_keeps_the_current_track(self):
        p = self.p
        p.play([item(i) for i in range(6)], 2)
        q = [x["qid"] for x in p.queue]
        self.assertFalse(p.edit(remove=q[2]))
        self.assertTrue(p.edit(remove=q[0]))
        self.assertTrue(p.edit(move=q[5], before=q[1]))
        self.assertTrue(p.edit(move=q[3]))
        self.assertEqual(self.names(), self.titles(5, 1, 2, 4, 3))
        self.assertEqual(p.queue[p.pos]["qid"], q[2])
        self.assertFalse(p.edit(remove=12345))
        p.edit(clear=True)
        self.assertEqual((self.names(), p.pos), (self.titles(2), 0))

    def test_undo_of_a_replaced_queue(self):
        p, sought = self.p, []
        p.play([item(1), item(2), item(3)], 1)
        ids = [x["qid"] for x in p.queue]
        real = p.avt
        # what gmrender told on the box: the old song's time at first
        told = ["0:01:15", "0:00:02", "0:00:02", "0:00:00", "0:00:00", "0:00:01"]
        p.avt = lambda a, args=(): (f"<RelTime>{told.pop(0)}</RelTime>" if a == "GetPositionInfo"
                                    else real(a, args))
        p._output = lambda: None
        p.seek = sought.append
        p.started_at -= 60
        p.play([item(7), item(8)], 0)
        uid = p.undo["id"]
        self.assertFalse(p.undo_change(uid + 1))
        self.assertTrue(p.undo_change(uid))
        for _ in range(100):
            if sought:
                break
            time.sleep(0.02)
        self.assertEqual(([x["qid"] for x in p.queue], p.pos, p.uri, sought),
                         (ids, 1, item(2)["url"], [75]))
        self.assertEqual(told, [])
        self.assertFalse(p.undo_change(uid))            # once

    def test_no_undo_where_nothing_is_lost(self):
        p = self.p
        p.play([item(1), item(2)], 0)
        self.assertIsNone(p.undo)
        p.started_at -= 60
        p.play([item(1), item(2)], 1)                   # another song of the album
        self.assertIsNone(p.undo)
        p.edit(clear=True)                              # the last song: nothing after it
        self.assertIsNone(p.undo)

    def order(self):
        return [int(x["title"][1:]) for x in self.p.queue]

    def test_shuffle_plays_each_song_once(self):
        p = self.p
        p.play([item(i) for i in range(30)], 4)
        p.set_shuffle(True)
        o = self.order()
        self.assertEqual((o[0], p.pos, len(p.started), sorted(o)), (4, 0, 1, list(range(30))))
        self.assertNotEqual(o[1:], sorted(o[1:]))
        for _ in range(29):
            p.watch()
            p.state = "STOPPED"
            p.watch()
        self.assertEqual(sorted(p.started), sorted(item(i)["url"] for i in range(30)))

    def test_shuffle_off_goes_on_in_the_album_s_order(self):
        p = self.p
        p.play([item(i) for i in range(30)], 0, None, True)
        p.step(1)
        now = self.order()[1]
        qid = p.queue[1]["qid"]
        p.set_shuffle(False)
        self.assertEqual((self.order(), p.pos), (list(range(30)), now))
        self.assertEqual((p.queue[p.pos]["qid"], len(p.started)), (qid, 2))
        p.set_shuffle(True)             # on again: the two that played stay behind
        self.assertEqual((p.pos, self.order()[:2], len(set(self.order()))), (1, [0, now], 30))

    def test_shuffle_and_new_songs(self):
        p = self.p
        p.play([item(i) for i in range(20)], 0, None, True)
        p.add([item(i) for i in range(20, 40)])
        self.assertLess(min(self.order().index(i) for i in range(20, 40)), 20)      # in between
        p.add([item(50), item(51)], soon=True)
        self.assertEqual(self.order()[:3], [0, 50, 51])
        p.set_shuffle(False)
        self.assertEqual(self.order(), [0, 50, 51] + list(range(1, 40)))
        self.assertEqual(p.pos, 0)

    def test_shuffle_of_a_waiting_queue_starts_nothing(self):
        p, self.source = self.p, "airplay"
        p.add([item(i) for i in range(20)])
        p.set_shuffle(True)
        self.assertEqual((p.pos, p.started, sorted(self.order())), (-1, [], list(range(20))))
        p.set_shuffle(False)
        self.assertEqual((p.pos, self.order()), (-1, list(range(20))))

    def test_undo_of_the_shuffle_button(self):
        p = self.p
        p.play([item(i) for i in range(9)], 3)
        p.play([item(i) for i in range(20, 29)], 0, None, True)
        self.assertTrue(p.shuffle)
        p.undo_change(p.undo["id"])
        self.assertEqual((p.shuffle, self.order(), p.pos), (False, list(range(9)), 3))

    def test_undo_too_late(self):
        self.p.play([item(1), item(2)], 0)
        self.p.edit(clear=True)
        self.p.undo["at"] -= self.p.UNDO_S + 1
        self.assertFalse(self.p.undo_change(self.p.undo["id"]))

    def test_undo_of_clear_plays_on(self):
        p = self.p
        p.play([item(i) for i in range(5)], 2)
        p.edit(clear=True)
        p.add([item(9)])
        self.assertTrue(p.undo_change(p.undo["id"]))
        self.assertEqual((self.names(), p.pos, len(p.started)), (self.titles(0, 1, 2, 9, 3, 4), 2, 1))

    def test_undo_of_clear_after_the_song_ended(self):
        p = self.p
        p.play([item(1), item(2), item(3)], 0)
        p.watch()
        p.edit(clear=True)
        p.state = "STOPPED"
        p.watch(2)
        self.assertEqual(p.queue, [])
        p.undo_change(p.undo["id"])
        p.watch(3)
        self.assertEqual((len(p.started), p.waits()), (1, True))
        p.resume()
        self.assertEqual(p.uri, item(2)["url"])

    def test_undo_of_stop_and_of_a_waiting_queue_stays_quiet(self):
        p = self.p
        p.play([item(1), item(2)], 0)
        p.stop()
        p.undo_change(p.undo["id"])
        p.watch(3)
        self.assertEqual((p.state, len(p.started), p.waits()), ("STOPPED", 1, True))
        p.play([item(7)], 0)                            # replaces what waits
        p.undo_change(p.undo["id"])
        p.watch(3)
        self.assertEqual((p.state, p.waits(), self.names()), ("STOPPED", True, self.titles(1, 2)))

    def test_undo_while_airplay_took_over_does_not_interrupt_it(self):
        p = self.p
        p.play([item(1), item(2)], 0)
        p.play([item(7), item(8)], 0)
        self.source = "airplay"
        n = len(p.started)
        p.undo_change(p.undo["id"])
        self.assertEqual((len(p.started), p.waits(), self.names()), (n, True, self.titles(1, 2)))

    def test_who_goes_first_when_play_is_pressed(self):
        p, air, on = self.p, {"playing": False}, {"active": True, "status": "paused"}
        first = lambda s=None, a=air, sp=on: A.next_up(p, s, a, sp)
        self.assertFalse(first())                       # no queue
        p.queue = [p._entry(item(1))]
        self.assertTrue(first())                        # paused on the phone
        self.assertFalse(first("airplay"))
        self.assertFalse(first(sp={"status": "playing"}))
        p.held, p.held_at = "airplay", time.monotonic()
        self.assertFalse(first())                       # paused on the page
        self.assertTrue(first(a=None))                  # the phone is gone
        first("airplay", {"playing": True})             # the last moments of the pause
        self.assertFalse(first())
        p.held_at -= 10
        first("airplay", {"playing": True})             # it played again
        self.assertTrue(first())
        p.held, p.held_at = "spotify", time.monotonic()
        self.assertFalse(first(a=None))

    def test_tracks_after_a_radio(self):
        self.p.play_radio("fip")
        self.assertEqual(self.p.add([item(1)]), "queued")
        self.p.step(1)
        self.assertEqual(self.p.uri, item(1)["url"])

    def test_an_artist_each_track_once_in_album_order(self):
        lib = A.Library("x", "")
        tree = {"artist": ([("all", "- All Albums -"), ("a1", "One"), ("a2", "Two")], []),
                "all": ([], [4, 3, 2, 1]), "a1": ([], [1, 2]), "a2": ([], [3, 4, 2]),
                "odd": ([("all", "- All Albums -")], [])}

        def children(oid, start, count):
            c, t = tree[oid]
            return {"containers": [{"id": i, "title": n} for i, n in c],
                    "items": [item(i) for i in t], "total": len(c) + len(t)}
        lib._children = children
        t = lambda oid: [x["title"] for x in lib.tracks_below(oid)]
        for oid in ("artist", "a2", "odd"):
            self.assertEqual(lib.one_below(oid, False)["title"], t(oid)[0])
        real, lib._children = lib._children, lambda oid, start, count: (
            lambda r, n: dict(r, containers=r["containers"][start:start + count],
                              items=r["items"][max(0, start - n):max(0, start - n + count)]))(
            children(oid, 0, 0), len(tree[oid][0]))
        got = {lib.one_below("artist", True)["title"] for _ in range(80)}
        lib._children = real
        self.assertEqual(got, set(self.titles(1, 2, 3, 4)))
        self.assertEqual(t("artist"), self.titles(1, 2, 3, 4))
        self.assertEqual(t("odd"), self.titles(4, 3, 2, 1))


class RadioTest(unittest.TestCase):
    def test_slow_stations_do_not_hold_up_the_list(self):
        asked = []

        def slow(url):
            asked.append(url)
            time.sleep(0.4)
            if "nts" in url:
                return {"results": [{"channel_name": "1", "now": {
                    "broadcast_title": "Rich &amp; Johnny&#039;s", "embeds": {}}}]}
            if "paradise" in url:
                raise OSError("no route to host")
            return {"steps": {"a": {"start": 0, "end": 9e12, "embedType": "song", "title": "T"}}}
        self.addCleanup(setattr, A, "fetch_json", A.fetch_json)
        A.fetch_json = slow
        r = A.Radio()
        t = time.monotonic()
        for _ in range(5):
            first = r.listing()
        self.assertLess(time.monotonic() - t, 0.2)
        self.assertEqual(len(first), len(A.RADIOS))
        self.assertTrue(first[0]["pending"])
        time.sleep(2)
        got = {x["id"]: x for x in r.listing()}
        self.assertEqual(got["fip"]["now"]["title"], "T")
        self.assertEqual(got["nts1"]["now"]["title"], "Rich & Johnny's")
        self.assertEqual(got["rp"]["now"], {})
        self.assertFalse(any(x["pending"] for x in got.values()))
        self.assertEqual(len(asked), sum(1 for x in A.RADIOS if x[7]))      # each once



class ServiceTest(unittest.TestCase):
    def test_the_service_starts_and_answers(self):
        """The program itself, all its threads included, as at boot."""
        with socket.socket() as c:
            c.bind(("127.0.0.1", 0))
            port = c.getsockname()[1]
        with tempfile.TemporaryDirectory() as d:
            conf = os.path.join(d, "conf")
            with open(conf, "w") as f:
                f.write("[http]\nport = %d\n[library]\nserver = none\n" % port)
            with open(os.path.join(d, "log"), "w+") as out:
                p = subprocess.Popen([sys.executable, "-B", A.__file__, conf], stdout=out, stderr=out,
                                     env=dict(os.environ, AUDIOLIB_STARS=d, AUDIOLIB_COVERS=d + "/covers",
                                              AUDIOLIB_PAGE=os.path.join(os.path.dirname(A.__file__), "index.html")))
                try:
                    end = time.monotonic() + 15
                    while True:
                        try:
                            c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
                            c.request("GET", "/api/playlists")
                            break
                        except OSError:
                            if p.poll() is not None or time.monotonic() > end:
                                out.seek(0)
                                self.fail("it doesn't run: " + out.read()[-1500:])
                            time.sleep(0.1)
                    self.assertEqual(json.loads(c.getresponse().read()), [])
                    for path in ("/", "/app.js", "/api/status", "/api/radios", "/api/recent"):
                        c.request("GET", path)
                        r = c.getresponse()
                        r.read()
                        self.assertEqual((path, r.status), (path, 200))
                    self.assertIsNone(p.poll())
                finally:
                    p.kill()
                    p.wait()


class PlaylistsTest(unittest.TestCase):
    P, Q = "spotify:playlist:" + "a1" * 11, "spotify:album:" + "b2" * 11

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = d.name

    def lists(self):
        pl = A.Playlists(self.dir)

        def lookup(uri):
            if uri not in self.known:
                raise A.SpotifyError("unknown")
            return self.known[uri], "http://art"
        pl.lookup = lookup
        return pl
    known = {P: "daylist", Q: "An album"}

    def test_links(self):
        i = "a1" * 11
        for x in ("https://open.spotify.com/playlist/" + i, " open.spotify.com/playlist/%s?si=abc&pt=1 " % i,
                  "https://open.spotify.com/intl-fr/playlist/" + i, self.P):
            self.assertEqual(A.spotify_uri(x), self.P)
        for x in ("", None, 5, "https://open.spotify.com/track/" + i, "https://evil.example/playlist/" + i,
                  self.P + "x", "--help", "https://open.spotify.com/playlist/short"):
            with self.assertRaises(A.SpotifyError):
                A.spotify_uri(x)

    def test_kept_in_order_once_and_removed(self):
        pl = self.lists()
        self.assertTrue(pl.add(self.P)[1])
        self.assertTrue(pl.add(self.Q)[1])
        self.assertFalse(pl.add(self.P)[1])
        self.assertEqual([i["name"] for i in self.lists().listing()], ["daylist", "An album"])
        self.assertTrue(pl.remove(self.P))
        self.assertFalse(pl.remove(self.P))
        self.assertEqual([i["id"] for i in self.lists().listing()], [self.Q])

    def test_an_unknown_one_only_with_the_player_s_name(self):
        pl, x = self.lists(), "spotify:playlist:" + "c3" * 11
        with self.assertRaises(A.SpotifyError):
            pl.add(x)
        self.assertEqual(pl.add(x, "Mine")[0]["name"], "Mine")

    def test_names_are_asked_again_after_a_while(self):
        pl = self.lists()
        pl.add(self.P)
        pl.add(self.Q)
        for i in pl.items:
            i["at"] -= 90000
        self.known = {self.P: "new name"}       # the album is gone: its name stays
        pl.listing()
        end = time.monotonic() + 3
        while pl.busy and time.monotonic() < end:
            time.sleep(0.01)
        self.assertEqual([i["name"] for i in pl.listing()], ["new name", "An album"])
        self.assertFalse(pl.busy)

    def spotify(self, exists=True):
        """A Spotify whose player answers like Soloist."""
        sp, said = A.Spotify(), []
        sp.connected, sp.auth = True, {"logged_in": True, "is_active": True}

        def ctl(*a):
            said.append(" ".join(a))
            if a[0] == "play" and exists:
                sp.event("x " + json.dumps({"type": "playback_state", "status": "playing",
                                            "context": {"uri": a[1]}, "options": {"shuffle": False}}))
        sp._ctl = ctl
        return sp, said

    def test_start_in_order_and_shuffled(self):
        sp, said = self.spotify()
        sp.start_list(self.P)
        self.assertEqual(said, ["play " + self.P])
        said.clear()
        sp.start_list(self.P, shuffle=True)
        self.assertEqual(said, ["play " + self.P, "shuffle on"])
        said.clear()
        sp.event('x {"type": "options_changed", "options": {"shuffle": true}}')
        sp.start_list(self.P)
        self.assertEqual(said, ["shuffle off", "play " + self.P])

    def test_a_list_that_does_not_start_is_an_error(self):
        sp, said = self.spotify(exists=False)
        sp.pb = {"status": "playing", "item": {"uri": "spotify:track:x"}, "context": {"uri": self.Q}}
        with self.assertRaises(A.SpotifyError):
            sp.start_list(self.P, shuffle=True, wait=0.3)
        self.assertEqual(said, ["play " + self.P, "deactivate"])
        self.assertNotIn("title", sp.status())      # not "playing" for ever
        sp.connected = False
        with self.assertRaises(A.SpotifyError):
            sp.start_list(self.P)


class SpotifyVerdictTest(unittest.TestCase):
    def test_a_mixed_start_is_not_an_altered_song(self):
        real, A.time = A.time, common.Clock(time, 1000.0)
        self.addCleanup(setattr, A, "time", real)
        s, q = A.Spotify(), {"tier": "lossless", "source_bit_depth": 16}
        s.changed_at, n, off, got = 1000.0, 0, 0, []
        for t in range(0, 30, 2):       # crossfade: 5 s off the grid
            A.time.t = 1000.0 + t
            n, off = n + 2 * 88200, off + (2 * 88200 if 2 < t <= 6 else 0)
            got.append(s.verdict(q, {"samples": n, "off_grid_16": off})[0])
        self.assertEqual(got[0], "checking")
        self.assertNotIn("altered", got)
        self.assertEqual(got[-1], "partly")
        s.snap = None
        for t in range(30, 60, 2):      # changed all along
            A.time.t = 1000.0 + t
            n, off = n + 2 * 88200, off + 88200
            v = s.verdict(q, {"samples": n, "off_grid_16": off})[0]
        self.assertEqual(v, "altered")



class CoverTest(unittest.TestCase):
    """Pictures inside music files, served by a real little web server."""

    PIC = b"\xff\xd8front" + bytes(range(256)) * 40

    def cover(self, data):
        self.files["/f"] = data
        return A.embedded_cover("http://127.0.0.1:%d/f" % self.srv.server_port)

    def setUp(self):
        files = self.files = {}

        class H(A.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                try:
                    self.wfile.write(files[self.path])
                except OSError:
                    pass
        self.srv = A.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)

    @staticmethod
    def flac(*blocks):
        out = b"fLaC"
        for i, (t, b) in enumerate(blocks):
            out += bytes([t | (128 if i == len(blocks) - 1 else 0)]) + len(b).to_bytes(3, "big") + b
        return out + b"\xff\xf8" + b"audio" * 1000

    @staticmethod
    def picture(kind, data):
        n = lambda x: x.to_bytes(4, "big")
        return n(kind) + n(10) + b"image/jpeg" + n(3) + b"abc" + bytes(16) + n(len(data)) + data

    def test_flac(self):
        info = (0, bytes(34))
        self.assertEqual(self.cover(self.flac(info, (6, self.picture(4, b"back")), (1, bytes(9000)),
                                              (6, self.picture(3, self.PIC)))), self.PIC)
        self.assertEqual(self.cover(self.flac(info, (6, self.picture(4, b"back")))), b"back")
        self.assertIsNone(self.cover(self.flac(info)))
        with self.assertRaises(ValueError):
            self.cover(self.flac(info, (6, self.picture(3, self.PIC)))[:300])

    def test_id3(self):
        def tag(ver, frames, flags=0):
            n = len(frames)
            return b"ID3" + bytes([ver, 0, flags, n >> 21, n >> 14 & 127, n >> 7 & 127, n & 127]) + frames
        text = b"TIT2" + (6).to_bytes(4, "big") + b"\0\0" + b"\0Title"
        a = b"\0image/jpeg\0\x03desc\0" + self.PIC
        self.assertEqual(self.cover(tag(3, text + b"APIC" + len(a).to_bytes(4, "big") + b"\0\0" + a) + b"x" * 99), self.PIC)
        a = b"\x01image/jpeg\0\x03" + "dé".encode("utf-16") + b"\0\0" + self.PIC
        n = len(a)
        size = bytes([n >> 21, n >> 14 & 127, n >> 7 & 127, n & 127])
        self.assertEqual(self.cover(tag(4, b"APIC" + size + b"\0\0" + a)), self.PIC)
        a = b"\0JPG\x03\0" + self.PIC
        self.assertEqual(self.cover(tag(2, b"PIC" + len(a).to_bytes(3, "big") + a)), self.PIC)
        self.assertIsNone(self.cover(tag(3, text)))
        self.assertIsNone(self.cover(b"\xff\xfb" + bytes(500)))

    def test_kept_and_not_asked_twice(self):
        with tempfile.TemporaryDirectory() as d:
            c, asked = A.Covers(None, d), []
            c.scale = lambda raw: raw
            real = A.embedded_cover
            self.addCleanup(setattr, A, "embedded_cover", real)
            A.embedded_cover = lambda url: asked.append(url) or (self.PIC if "1" in url else None)
            one, two = dict(item(1), url="u1"), dict(item(2), url="u2")
            for _ in range(3):
                self.assertEqual(c.of_item(one), self.PIC)
                self.assertIsNone(c.of_item(two))
            self.assertEqual(asked, ["u1", "u2"])


class AirPlayTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        for k in ("NOWPLAYING", "NOWPLAYING_ART", "NOWPLAYING_SOCK"):
            self.addCleanup(setattr, A, k, getattr(A, k))
            setattr(A, k, os.path.join(self.tmp.name, k))

    def shows(self, **d):
        with open(A.NOWPLAYING, "w") as f:
            json.dump(dict({"t": time.time()}, **d), f)

    def test_what_it_plays(self):
        self.shows(mode="airplay", title="T", playing=True, remote=True, elapsed=10, duration=100)
        a = A.airplay("airplay")
        self.assertEqual((a["title"], a["playing"], a["remote"], round(a["position"])), ("T", True, True, 10))
        self.assertIsNone(A.airplay("upnp"))
        self.assertIsNone(A.airplay(None))
        self.shows(mode="airplay", title="T")       # the program of an older slot
        self.assertFalse(A.airplay("airplay")["remote"])
        self.shows(mode="idle", airplay={"title": "T"})     # paused: can be resumed
        a = A.airplay(None)
        self.assertEqual((a["title"], a["playing"], a["remote"]), ("T", False, True))
        self.shows(t=time.time() - 60, mode="idle", airplay={"title": "T"})
        self.assertIsNone(A.airplay(None))

    def test_control_reaches_the_sender_through_nowplaying(self):
        N = common.load("nowplaying")
        N.log.disabled = True
        got = []

        class Air:
            def control(self, word):
                got.append(word)
                return word != "prev"
        N.Remote(Air(), A.NOWPLAYING_SOCK).start()
        while not os.path.exists(A.NOWPLAYING_SOCK):
            time.sleep(0.01)
        time.sleep(0.05)
        on, off = {"playing": True}, {"playing": False}
        self.assertTrue(A.airplay_control(on, "pause"))
        self.assertTrue(A.airplay_control(off, "pause"))    # already: no toggle
        self.assertTrue(A.airplay_control(off, "resume"))
        self.assertTrue(A.airplay_control(on, "next"))
        self.assertFalse(A.airplay_control(on, "prev"))
        self.assertFalse(A.airplay_control(on, "seek"))
        self.assertEqual(got, ["play", "play", "next", "prev"])


class FakeDisc(A.Disc):
    def __init__(self, tracks=(100, 60, 200, 4), title="Album", did="D"):
        super().__init__()
        self.now = {"state": "disc", "id": did, "title": title, "artist": "Band", "art": True,
                    "tracks": [{"n": i + 1, "title": title and f"Song {i + 1}", "artist": "",
                                "sectors": s * 75} for i, s in enumerate(tracks)]}

    def art(self):
        return b"JPEG"


class CdTest(unittest.TestCase):
    """The CD: tracks in the queue, one stream for a row of them."""
    U = A.AUDIOCD + "/D/%s.wav"

    def setUp(self):
        self.p = FakePlayer()
        self.p.disc = FakeDisc()
        real = A.output_status
        A.output_status = lambda: {"source": "upnp"}
        self.addCleanup(setattr, A, "output_status", real)

    def play(self, i=0):
        self.p.play(self.p.disc.items(), i)
        self.p.watch()
        self.p.started_at -= 10

    def at(self, t, rounds=1):
        self.p.rel = t
        self.p.watch(rounds)
        s = self.p.status()
        return self.p.pos, s["track"]["title"], s["time"], s["duration"]

    def test_one_stream_and_the_queue_follows(self):
        self.play()
        self.assertEqual(self.at(99), (0, "Song 1", "0:01:39", "0:01:40"))
        self.assertEqual(self.at(100), (1, "Song 2", "0:00:00", "0:01:00"))
        self.assertEqual(self.at(161), (2, "Song 3", "0:00:01", "0:03:20"))
        self.assertEqual(self.p.started, [self.U % "1-2-3-4"])

    def test_pre_emphasis_reaches_the_page(self):
        self.p.disc.now["tracks"][1]["emphasis"] = True
        self.assertEqual([x["emphasis"] for x in self.p.disc.status()["items"]],
                         [False, True, False, False])
        self.play()
        self.at(99)
        self.assertNotIn("emphasis", self.p.status()["track"])
        self.p.step(1)
        self.p.started_at -= 10
        self.at(1)
        self.assertTrue(self.p.status()["track"]["emphasis"])

    def test_pre_emphasis_gets_a_stream_of_its_own(self):
        """The DAC is told when a stream starts: a new one where it changes."""
        for n in (2, 3):
            self.p.disc.now["tracks"][n - 1]["emphasis"] = True
        self.play()
        self.at(99)
        for _ in range(2):
            self.p.state = "STOPPED"
            self.p.watch()
            self.p.started_at -= 10
            self.at(self.p.stream["length"] - 1)
        self.assertEqual(self.p.started, [self.U % "1", self.U % "2-3.emphasis", self.U % "4"])

    def test_a_whole_disc_with_pre_emphasis_has_no_gaps(self):
        for t in self.p.disc.now["tracks"]:
            t["emphasis"] = True
        self.play()
        self.assertEqual(self.at(161)[1], "Song 3")
        self.assertEqual(self.p.started, [self.U % "1-2-3-4.emphasis"])

    def test_the_time_of_the_song_before_is_not_believed(self):
        self.p.play(self.p.disc.items(), 1)
        self.p.rel = 150
        self.p.watch()
        self.assertEqual((self.p.pos, self.p.status()["track"]["title"]), (1, "Song 2"))

    def test_the_end_also_after_a_short_last_track(self):
        self.play()
        self.at(359)                    # the last 4 s were never seen
        self.p.state = "STOPPED"
        self.p.watch()
        self.assertEqual((self.p.queue, len(self.p.started)), ([], 1))

    def test_next_and_jump_begin_a_stream(self):
        self.play()
        self.p.step(1)
        self.assertEqual(self.p.started[-1], self.U % "2-3-4")
        self.p.jump(self.p.queue[3]["qid"])
        self.assertEqual(self.p.started[-1], self.U % "4")
        self.p.step(-1)
        self.assertEqual((self.p.started[-1], self.p.pos), (self.U % "3-4", 2))

    def test_seek_within_the_track(self):
        self.play()
        self.at(110)
        self.p.state = "PAUSED_PLAYBACK"
        self.p.seek(30)
        self.assertEqual(self.p.rel, 130)
        self.p.stream["from"][1] = 100.4
        self.p.seek(0)
        self.assertEqual(self.p.rel, 101)       # not in the track before

    def test_library_songs_among_the_tracks(self):
        self.p.play(self.p.disc.items()[:2] + [item(9)] + self.p.disc.items()[2:], 0)
        self.p.started_at -= 10
        self.assertEqual(self.p.started, [self.U % "1-2"])
        self.at(159)
        for want in ("http://m/9.flac", self.U % "3-4"):
            self.p.state = "STOPPED"
            self.p.watch()
            self.assertEqual(self.p.started[-1], want)
            self.p.watch()

    def test_the_queue_changed_meanwhile(self):
        self.play()
        self.at(50)
        self.p.edit(remove=self.p.queue[1]["qid"])
        self.at(100)                    # track 2 begins, but it was taken out
        self.assertEqual((self.p.started[-1], self.p.pos), (self.U % "3-4", 1))
        self.p.edit(clear=True)
        self.p.started_at -= 10
        self.at(50)
        self.p.rel = 201
        self.p.watch()
        self.assertEqual((self.p.queue, self.p.state), ([], "STOPPED"))

    def test_another_order(self):
        self.play()
        self.p.set_shuffle(True)
        self.at(50)
        self.assertEqual(len(self.p.started), 1)        # what plays, plays on
        want = [x["cd"] for x in self.p.queue[1:]]
        self.at(100)
        if want[0] != 2:
            self.assertEqual(self.p.started[-1], self.U % "-".join(map(str, want)))

    def test_it_stops_too_soon(self):
        self.play()
        self.at(120)
        self.p.state = "STOPPED"
        self.p.watch()
        self.assertTrue(self.p.waits())
        self.assertEqual((len(self.p.started), self.p.pos), (1, 1))
        self.p.resume()
        self.assertEqual(self.p.started[-1], self.U % "2-3-4")

    def test_the_disc_goes(self):
        self.p.play([item(1)] + self.p.disc.items(), 2)
        self.p.disc.now = {"state": "empty"}
        self.p.disc_changed(self.p.disc)
        self.assertEqual(([x["id"] for x in self.p.queue], self.p.pos, self.p.state), (["t1"], -1, "STOPPED"))

    def test_titles_that_come_late(self):
        self.p.disc = FakeDisc(title="")
        self.play()
        self.assertEqual(self.p.status()["track"]["title"], "Track 1")
        self.p.disc = FakeDisc()
        self.p.disc_changed(self.p.disc)
        t = self.p.status()["track"]
        self.assertEqual((t["title"], t["artist"], t["album"]), ("Song 1", "Band", "Album"))
        self.assertEqual((self.p.pos, len(self.p.started)), (0, 1))

    def test_starred_with_its_cover(self):
        self.play()
        e, art = A.upnp_song(self.p, self.p.status())
        self.assertEqual((e["title"], e["source"], e["art"], art), ("Song 1", "CD", "", b"JPEG"))

    def test_undo_goes_back_to_the_place_in_the_track(self):
        self.play()
        self.at(130)
        self.p.play([item(1), item(2)], 0)
        self.assertEqual(self.p.undo["time"], 30)

    def test_no_service_no_drive(self):
        real, A.AUDIOCD = A.AUDIOCD, "http://127.0.0.1:1"
        self.addCleanup(setattr, A, "AUDIOCD", real)
        self.p.disc.look()
        self.assertEqual(self.p.disc.status(), {"state": "nodrive", "items": []})


class SpotifySearches(unittest.TestCase):
    """Counted for both services, and none while Spotify says no."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.t = 1.8e9
        p = unittest.mock.patch.object(A.time, "time", lambda: self.t)
        p.start()
        self.addCleanup(p.stop)
        A.Searches.log.disabled = True

    def other(self):
        """Another program, or the same after a restart."""
        return A.Searches(lambda: self.dir.name + "/searches.json")

    def link(self, answers, stars=()):
        """The real link; answers: what Spotify says to each request, a
        dict, or (code, headers, body)."""
        l = A.SpotifyLink(unittest.mock.Mock(items=[dict(i) for i in stars]))
        l.path = lambda: self.dir.name + "/webapi.json"
        l.token = lambda: "t"
        self.asked = []

        def urlopen(req, timeout=0):
            self.asked.append(req.full_url)
            a = answers(req.full_url)
            if isinstance(a, tuple):
                raise A.urllib.error.HTTPError(req.full_url, a[0], "", a[1], io.BytesIO(a[2]))
            return io.BytesIO(json.dumps(a).encode())
        p = unittest.mock.patch.object(A.urllib.request, "urlopen", urlopen)
        p.start()
        self.addCleanup(p.stop)
        return l

    FULL = (429, {"Retry-After": "7000"}, b'{"error":{"status":429,"reason":"QUOTA_EXCEEDED"}}')

    def test_two_programs_count_together(self):
        a, b = self.other(), self.other()
        for _ in range(3):
            a.ask("map")
            b.ask("stars")
        self.assertEqual((a.status()["day"], b.status()["by"]), (6, "map 3, stars 3"))
        self.t += 25 * 3600
        self.assertEqual(self.other().status()["day"], 0)

    def test_many_at_once_lose_none(self):
        l = [threading.Thread(target=lambda: [self.other().ask("map") for _ in range(20)]) for _ in range(6)]
        [x.start() for x in l]
        [x.join() for x in l]
        self.assertEqual(self.other().status()["day"], 120)

    def test_spotify_says_no_and_both_wait_also_after_a_restart(self):
        l = self.link(lambda u: self.FULL)
        for _ in range(4):
            self.assertRaises(A.LinkBusy, l.api, "GET", "/search", query={"q": "x"})
        self.assertEqual(len(self.asked), 1)
        self.assertEqual(self.other().until(), self.t + 7030)
        self.assertRaises(A.LinkBusy, self.other().ask, "map")
        self.t += 7031
        self.other().ask("map")

    def test_too_fast_is_a_short_wait_and_no_limit(self):
        l = self.link(lambda u: (429, {"Retry-After": "3"}, b"{}"))
        self.assertRaises(A.LinkBusy, l.api, "GET", "/search", query={"q": "x"})
        self.assertEqual((l.searches.until(), l.searches.status()["full"]), (self.t + 33, []))

    def test_the_limit_is_learned_after_a_whole_day_of_counting(self):
        s = self.other()
        [s.ask("map") for _ in range(5)]
        s.refused(60, True)
        self.assertIsNone(s.status()["limit"])
        self.t += 90000
        [s.ask("map") for _ in range(50)]
        s.refused(60, True)
        self.assertEqual(self.other().status()["limit"], 50)

    def test_settlers_stop_first(self):
        s = self.other()
        [s.ask("settlers") for _ in range(40)]
        self.assertRaises(A.LinkBusy, s.ask, "settlers")
        self.assertEqual((s.spare("settlers"), s.until()), (0, 0))
        s.ask("map")
        self.t += 90000
        [s.ask("map") for _ in range(50)]
        s.refused(60, True)                     # the limit is 50: half is for the listener alone
        self.t += 90000
        [s.ask("map") for _ in range(20)]
        self.assertEqual(s.spare("settlers"), 5)
        [s.ask("map") for _ in range(9)]
        self.assertEqual(s.spare("settlers"), 0)

    def test_an_allowance_for_tests(self):
        s = self.other()
        s.allow(2, 600)
        [self.other().ask(w) for w in ("map", "stars")]
        self.assertRaises(A.LinkBusy, s.ask, "map")
        self.assertEqual(s.until(), self.t + 600)
        self.t += 601
        s.ask("map")
        s.allow(0, 600)
        s.allow(None, 0)
        s.ask("map")

    def test_a_broken_file_or_a_wrong_clock_blocks_nothing(self):
        for text in ("{broken", "[]", json.dumps({"quiet": self.t + 9e6})):
            with open(self.dir.name + "/searches.json", "w") as f:
                f.write(text)
            s = self.other()
            self.assertEqual(s.until(), 0)
            s.ask("map")
        A.Searches(lambda: "/nowhere/searches.json").ask("map")

    def test_a_star_waits_without_asking_every_minute(self):
        l = self.link(lambda u: self.FULL if "/search" in u else {"items": []},
                      [{"id": "1", "artist": "A", "title": "T"}])
        l.playlist = lambda: "p"
        self.assertRaises(A.LinkBusy, l.sync)
        n = len(self.asked)
        for _ in range(5):
            self.t += 60
            l.sync()
        self.assertEqual(len(self.asked), n)
        self.t += 7000
        self.assertRaises(A.LinkBusy, l.sync)


if __name__ == "__main__":
    unittest.main()
