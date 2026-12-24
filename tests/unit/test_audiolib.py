"""audiolib: clicks, the queue, the caches, the stars and the HTTP API."""
import http.client
import json
import os
import tempfile
import threading
import time
import unittest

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
        self.state, self.uri = "STOPPED", ""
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
        elif action == "Play":
            self.state = "PLAYING"
            self.started.append(self.uri)
        elif action == "Stop":
            self.state = "STOPPED"
        return (f"<CurrentTransportState>{self.state}</CurrentTransportState>"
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
        self.p.attach_queue(Lib(), None, self.items[1])
        self.assertEqual((len(self.p.queue), self.p.pos), (4, 1))
        self.p.play([item(9)], 0)
        self.p.attach_queue(Lib(), None, self.items[1])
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

    def test_other_sites_may_read_but_not_control(self):
        r, _ = self.req("GET", "/api")
        self.assertEqual(r.getheader("Access-Control-Allow-Origin"), "*")
        r, _ = self.req("OPTIONS", "/api/play")
        self.assertNotIn("POST", r.getheader("Access-Control-Allow-Methods"))
        r, _ = self.req("POST", "/api/play", {"radio": "nope"})
        self.assertEqual(r.status, 404)
        self.assertIsNone(r.getheader("Access-Control-Allow-Origin"))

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


if __name__ == "__main__":
    unittest.main()
