"""radiokeep: cutting songs out of a station's stream, and staying out of the way."""
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

import common

K = common.load("radiokeep")
K.log.disabled = True
FF = shutil.which("ffmpeg")


def sound(codec, seconds=60):
    """A stream like the station's: noise, so that every second differs."""
    rate = 44100 if codec != "AAC" else 48000
    out = {"FLAC": ["-c:a", "flac", "-f", "ogg"], "AAC": ["-c:a", "aac", "-b:a", "192k", "-f", "adts"],
           "MP3": ["-c:a", "mp3", "-b:a", "256k", "-write_xing", "0", "-id3v2_version", "0", "-f", "mp3"]}[codec]
    return subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"anoisesrc=d={seconds}:r={rate}:a=0.2:seed=7",
                           "-ac", "2", "-sample_fmt", "s16" if codec == "FLAC" else "fltp" if codec == "AAC" else "s16p"] + out + ["-"], capture_output=True, check=True).stdout


def pcm(data):
    return subprocess.run(["ffmpeg", "-v", "error", "-i", "pipe:0", "-f", "s16le", "-ac", "2", "-"],
                          input=data, capture_output=True).stdout


def play(tape, data, seconds, t0, burst=3):
    """The station sends `burst` seconds at once, then in real time."""
    n = len(data)
    for i in range(seconds * 4 + 1):
        done = min(1, (i / 4 + burst) / seconds)
        a = int(n * min(1, ((i - 1) / 4 + burst) / seconds)) if i else 0
        tape.feed(data[a:int(n * done)], t0 + i / 4)
        if done == 1:
            return t0 + i / 4


@unittest.skipUnless(FF, "needs ffmpeg")
class CutTest(unittest.TestCase):
    def tape(self, codec, junk=b""):
        t = K.Tape(codec)
        t.connect()
        data = sound(codec)
        play(t, junk + data, 60, 1000.0)
        return t, data

    def test_the_clock_is_the_live_edge(self):
        for codec in ("AAC", "MP3", "FLAC"):
            t, _ = self.tape(codec)
            # second 0 came at 1000, but 3 s in advance
            self.assertAlmostEqual(t.since(), 997, delta=1.2, msg=codec)
            self.assertAlmostEqual(t.until(), 1057, delta=1.2, msg=codec)

    def test_a_cut_holds_what_was_asked(self):
        for codec in ("AAC", "MP3", "FLAC"):
            t, _ = self.tape(codec, b"\xffhalf a frame")
            (a, b, raw), = t.cut(1010, 1030)
            self.assertTrue(1008 < a <= 1010 and 1030 <= b < 1032, (codec, a, b))
            self.assertAlmostEqual(len(pcm(raw)) / 4 / (48000 if codec == "AAC" else 44100), b - a, delta=0.15, msg=codec)

    def test_flac_keeps_every_sample(self):
        t, data = self.tape("FLAC")
        whole = pcm(data)
        with tempfile.TemporaryDirectory() as d:
            f = d + "/x.flac"
            s = K.encode("FLAC", 44100, [p[2] for p in t.cut(1010, 1030)], None, f, {"title": 'é "quoted" ;=x'})
            with open(f, "rb") as x:
                got = x.read()
            self.assertEqual(os.listdir(d), ["x.flac"])
        cut = pcm(got)
        self.assertAlmostEqual(len(cut) / 4 / 44100, s, places=3)
        self.assertIn(cut, whole)
        self.assertIn('é "quoted" ;=x'.encode(), got)

    def test_forgetting(self):
        t, _ = self.tape("AAC")
        before = t.bytes
        t.forget(1040)
        self.assertTrue(1038 < t.since() <= 1040)
        self.assertLess(t.bytes, before / 2)
        self.assertEqual(t.bytes, sum(len(c[2]) for p in t.pieces for c in p["chunks"]))

    def test_a_broken_connection(self):
        """What the station sends twice goes; a real hole is seen."""
        t = K.Tape("AAC")
        data = sound("AAC", 20)
        t.connect()
        play(t, data, 20, 1000.0)               # 997 to 1017
        t.connect()
        play(t, data, 20, 1018.0)               # 1015 to 1035
        parts = t.cut(1005, 1030)
        self.assertEqual(len(parts), 2)
        self.assertLess(abs(parts[1][0] - parts[0][1]), 1.6)
        with tempfile.TemporaryDirectory() as d:
            self.assertAlmostEqual(K.encode("AAC", 48000, [p[2] for p in parts], None, d + "/x", {}), 25, delta=3)

    def test_not_a_stream(self):
        for codec in ("AAC", "MP3", "FLAC"):
            t = K.Tape(codec)
            t.connect()
            t.feed(b"<html>sorry</html>" * 5000 + b"\xff" * 5000 + b"OggS" * 50, 1.0)
            self.assertIsNone(t.since())
            self.assertLess(len(t.parser.buf), 70000)


class SongsTest(unittest.TestCase):
    def fip(self, *songs):
        return {"steps": {str(i): dict(zip(("title", "start", "end"), s), embedType="song", authors="A") for i, s in enumerate(songs)}}

    def test_fip_corrects_itself(self):
        now = int(time.time())
        s = K.Songs(["fip", 7])
        s.fip(self.fip(("One", now - 160, now - 10), ("Two", now - 12, now + 140)))
        s.fip(self.fip(("One", now - 148, now - 8), ("Two", now - 2, now + 150), ("Three", now + 148, now + 300)))
        self.assertEqual(len(s.list), 3)
        a, b, extra = s.span(s.find("one", "a"))
        self.assertEqual((a, b), (now - 148 + 3 - 5, now - 2 + 3 + 5))   # to the true start of the next
        self.assertIsNone(s.find("Three", "A"))                          # not on yet

    def test_a_song_broken_off_for_the_next(self):
        """2026-12-27, 19:58 on FIP: 15 s of a song, its end still announced
        for minutes later, and at 20:00 a show with no songs at all."""
        now = int(time.time())
        s = K.Songs(["fip", 7])
        s.fip(self.fip(("One", now - 300, now - 80), ("Cut", now - 80, now + 400), ("Next", now - 65, now + 100), ("Never", now + 100, now + 300)))
        a, b, extra = s.span(s.find("Cut", "A"))
        self.assertEqual(b - a - 2 * extra, 15)
        s.fip({"steps": {"x": {"embedType": "expression", "title": "Show", "start": now, "end": now + 3600}}})
        self.assertEqual([x["title"] for x in s.list], ["One", "Cut", "Next"])
        self.assertEqual(s.span(s.find("Next", "A"))[1], now + 100 + 3 + 5)

    def test_what_was_broken_off_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            on = {"id": "x", "name": "X", "url": "http://127.0.0.1:9/", "codec": "AAC", "rate": 48000, "meta": None}
            st = K.Station(on, K.Shelf(d))
            self.addCleanup(st.over.set)
            st.songs, now = K.Songs(["fip", 7]), int(time.time())
            st.songs.fip(self.fip(("Cut", now - 80, now + 400), ("Next", now - 65, now + 100)))
            st.tape.since = lambda: now - 600
            self.assertEqual([x["title"] for x in st.listing()], ["Next"])
            st._work({"song": st.songs.find("Cut", "A"), "from": now - 82})
            end = time.time() + 5
            while not st.shelf.troubles and time.time() < end:
                time.sleep(0.02)
            self.assertEqual([x["why"] for x in st.shelf.troubles], ["the station broke it off"])
            self.assertEqual(st.jobs, [])

    def test_paradise_counts_down(self):
        t = time.time()
        s = K.Songs(["rp", 0])
        say = lambda title, left, now: s.paradise({"title": title, "artist": "A", "time": left}, now)
        say("One", 60, t - 100)
        say("One", 50, t - 90)
        say("Two", 97, t - 37)
        say(None, 5, t + 60)
        one, two = s.list
        self.assertTrue(one["joined"])
        self.assertFalse(two["joined"])
        self.assertAlmostEqual(two["start"], t - 40, places=3)
        self.assertAlmostEqual(two["end"], t + 60, places=3)


class Web(BaseHTTPRequestHandler):
    """A station that plays `data` in a loop, much faster than real time."""

    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        try:
            for _ in range(200):
                self.wfile.write(self.server.data)
                time.sleep(0.05)
        except OSError:
            pass


class KeeperTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.shelf = K.Shelf(self.dir.name)
        self.keeper = K.Keeper(self.shelf)
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), Web)
        self.srv.daemon_threads = True
        self.srv.data = b""
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.on = {"id": "x", "name": "X", "url": f"http://127.0.0.1:{self.srv.server_port}/", "codec": "AAC", "kbps": 192, "rate": 48000, "meta": None}
        self.clock = common.Clock(time)
        self.clock.time = time.time

    def tearDown(self):
        for s in self.keeper.stations:
            s.over.set()
        self.srv.shutdown()
        self.srv.server_close()
        self.dir.cleanup()

    def test_it_waits_for_the_start_and_forgets_after_the_end(self):
        with mock.patch.object(K, "time", self.clock):
            k = self.keeper
            k.look(self.on, 10 ** 6)
            self.assertEqual(k.stations, [])            # the player is only starting
            self.clock.t += K.SETTLE
            k.look(self.on, 10 ** 6)
            self.assertEqual(len(k.stations), 1)
            s = k.now
            self.clock.t += K.GRACE - 1
            k.look({}, 10 ** 6)                         # a short pause
            self.assertIs(k.now, s)
            self.clock.t += 2
            k.look({}, 10 ** 6)
            self.assertTrue(s.over.is_set())
            self.assertEqual((k.stations, k.now), ([], None))

    def test_one_station_at_a_time(self):
        with mock.patch.object(K, "time", self.clock):
            for sid in "abcd":
                for _ in range(2):
                    self.keeper.look(dict(self.on, id=sid), 10 ** 6)
                    self.assertLessEqual(len(self.keeper.stations), 1)
                    self.clock.t += K.SETTLE

    def test_short_of_memory(self):
        with mock.patch.object(K, "time", self.clock):
            k = self.keeper
            k.look(self.on, 10 ** 6)
            self.clock.t += K.SETTLE
            k.look(self.on, 10 ** 6)
            s = k.now
            k.look(self.on, K.SHORT_KB - 1)
            self.assertTrue(s.over.is_set())
            self.assertEqual(k.stations, [])
            k.look(self.on, K.SHORT_KB + 1000)          # not back at once
            self.assertEqual(k.stations, [])
            k.look(self.on, K.ENOUGH_KB + 1)
            self.assertEqual(len(k.stations), 1)

    @unittest.skipUnless(FF, "needs ffmpeg")
    def test_a_song_from_the_button_to_the_file(self):
        self.srv.data = sound("AAC", 30)
        s = K.Station(self.on, self.shelf)
        s.songs = K.Songs(["fip", 7])
        self.keeper.stations.append(s)
        self.keeper.now = s
        time.sleep(1)
        s.tape.connect = lambda: None
        now = time.time()
        s.songs.put({"title": "A/B: é?", "artist": "Me", "album": "", "year": 2020, "art": "", "start": now - 60, "end": now - 20})
        self.assertEqual([(x["title"], x["state"]) for x in self.keeper.songs()["songs"]], [("A/B: é?", "")])
        self.assertTrue(self.keeper.keep({"title": "A/B: é?", "artist": "Me"}))
        self.assertFalse(self.keeper.keep({"title": "A/B: é?", "artist": "Me"}))        # pressed twice
        end = time.time() + 20
        while not self.shelf.items and time.time() < end:
            time.sleep(0.05)
        e, = self.shelf.items
        self.assertEqual((e["title"], e["missing"], e["mime"]), ("A/B: é?", [], "audio/mp4"))
        self.assertAlmostEqual(e["seconds"], 50, delta=3)
        self.assertEqual(sorted(os.listdir(self.dir.name)), sorted([e["file"], "index.json", "songs"]))
        self.assertEqual(os.listdir(self.dir.name + "/songs"), ["Me - A B e.m4a"])
        self.assertEqual(K.Shelf(self.dir.name).items, self.shelf.items)                # after a restart
        self.assertEqual(self.keeper.songs()["songs"][0]["state"], "kept")
        self.assertTrue(self.shelf.remove(e["id"]))
        self.assertEqual(sorted(os.listdir(self.dir.name)), ["index.json", "songs"])
        self.assertEqual(os.listdir(self.dir.name + "/songs"), [])

    def test_full(self):
        self.shelf.items = [{"bytes": K.FULL, "title": "", "artist": ""}]
        with self.assertRaises(K.Refused):
            self.shelf.room()

    def test_readable_names_for_ftp(self):
        d = self.dir.name
        def song(kid, artist, title):
            with open(f"{d}/{kid}.flac", "w") as f:
                f.write(kid)
            return {"id": kid, "artist": artist, "title": title, "file": kid + ".flac", "art": "", "bytes": 1}
        def names():
            return {n: open(f"{d}/songs/{n}").read() for n in os.listdir(d + "/songs")}
        a, b, c = song("1", "Émilie", "L’été/cœur"), song("2", "emilie", "L'ete coeur"), song("3", "", "東京")
        e, g = song("4", "..", "../x"), song("5", "A" * 300, "é" * 300)
        self.shelf._save([g, e, c, b, a])
        self.assertEqual(names(), {"Emilie - L'ete coeur.flac": "1", "emilie - L'ete coeur (2).flac": "2", "3.flac": "3",
                                   "- .. x.flac": "4", "A" * 80 + " - " + "e" * 100 + ".flac": "5"})
        self.assertTrue(self.shelf.remove("1"))
        self.assertEqual(names()["emilie - L'ete coeur.flac"], "2")
        self.assertEqual(len(names()), 4)
        open(d + "/songs/stray", "w").close()
        os.remove(d + "/songs/3.flac")
        self.assertEqual(len(K.Shelf(d).items), 4)                                      # a restart mends it
        self.assertEqual((len(names()), "3.flac" in names(), "stray" in names()), (4, True, False))

    def test_a_broken_list_is_set_aside(self):
        with open(self.dir.name + "/index.json", "w") as f:
            f.write("{oops")
        self.assertEqual(K.Shelf(self.dir.name).items, [])
        self.assertTrue(os.path.exists(self.dir.name + "/index.broken"))


if __name__ == "__main__":
    unittest.main()
