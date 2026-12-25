"""nowplaying: what the screen says, the AirPlay metadata and K1."""
import base64
import json
import os
import tempfile
import threading
import time
import unittest

import common

try:
    N = common.load("nowplaying")
    N.log.disabled = True
except ImportError:
    N = None


def meta(typ, code, data=b""):
    return (b"<item><type>%s</type><code>%s</code><length>%d</length>" % (
        typ.hex().encode(), code.hex().encode(), len(data)) + (
        b'\n<data encoding="base64">\n' + base64.b64encode(data) + b"</data>" if data else b"")
        + b"</item>\n")


@unittest.skipUnless(N, "needs python3-pil")
class AirPlayTest(unittest.TestCase):
    def test_items_split_across_reads(self):
        a = N.AirPlayMeta("/none")
        raw = (meta(b"ssnc", b"pbeg") + meta(b"core", b"minm", "Été".encode())
               + meta(b"core", b"asar", b"Artist"))
        buf = b""
        for i in range(0, len(raw), 7):
            buf = a.parse(buf + raw[i:i + 7])
        s = a.snapshot()
        self.assertEqual((s["title"], s["artist"], s["playing"]), ("Été", "Artist", True))

    def test_remote_survives_the_session_end(self):
        """K1 resumes an iPhone that closed its session after a pause."""
        a = N.AirPlayMeta("/none")
        for c, v in ((b"clip", b"1.2.3.4"), (b"dapo", b"3689"), (b"acre", b"tok")):
            a.parse(meta(b"ssnc", c, v))
        a.parse(meta(b"ssnc", b"pend"))
        self.assertTrue(a.snapshot()["remote"])
        a.last_dacp_at -= a.DACP_KEEP + 1
        self.assertFalse(a.snapshot()["remote"])


@unittest.skipUnless(N, "needs python3-pil")
class ViewTest(unittest.TestCase):
    def view(self, status, air=None, mon=None):
        m = N.Model("http://none")
        m.status, m.mon, m.fetched = status, mon or {}, time.monotonic()
        return N.view(m, air)

    def track(self, verdict):
        return self.view(
            {"state": "PLAYING", "time": "0:00:10", "duration": "0:03:00",
             "output": {"source": "upnp"}, "queue": {"length": 1},
             "track": {"title": "T", "artist": "A", "rate": 44100, "bits": 16}},
            mon={"locked": True, "nominal": 96000, "bits": 24,
                 "track": {"title": "T", "state": verdict}})

    def test_badges(self):
        self.assertEqual(self.track("verified")["badge"][2], "tick")
        self.assertEqual(self.track("mismatch")["badge"][2], "cross")

    def test_quality_is_what_the_wire_carries(self):
        self.assertEqual(self.track("verified")["quality"], "96 kHz · 24-bit")

    def test_a_cd(self):
        v = self.view({"state": "PLAYING", "cd": 2, "time": "0:00:05", "duration": "0:04:00",
                       "output": {"source": "upnp"}, "queue": {"length": 15},
                       "track": {"title": "Song 2", "artist": "Band", "album": "Album",
                                 "art": "/api/cd/art?v=x", "rate": 44100, "bits": 16}})
        self.assertEqual((v["chip"], v["title"], v["art"], v["quality"]),
                         ("CD", "Song 2", "http://none/api/cd/art?v=x", "44.1 kHz · 16-bit"))

    def test_idle(self):
        self.assertEqual(self.view({"state": "STOPPED"})["mode"], "idle")

    def test_every_view_can_be_drawn(self):
        N.geometry(240, 240, "cover")
        r = N.Renderer()
        for v in (self.track("verified"), self.view({}),
                  self.view({"output": {"source": "airplay"}}, {"playing": True, "version": 1})):
            self.assertEqual(r.frame(v, None).size, (240, 240))

    def test_song_key_is_audiolibs(self):
        a = common.load("audiolib")
        for t in (("Don't Stop!", "Émile & Co"), ("", None)):
            self.assertEqual(N.song_key(*t), a.song_key(*t))


@unittest.skipUnless(N, "needs python3-pil")
class PublishTest(unittest.TestCase):
    def test_a_paused_airplay_song_keeps_its_name(self):
        """The iPhone ends its session on a pause, which clears the song."""
        with tempfile.TemporaryDirectory() as d:
            for k, f in (("NP_JSON", "np.json"), ("NP_ART", "art")):
                self.addCleanup(setattr, N, k, getattr(N, k))
                setattr(N, k, os.path.join(d, f))
            app = N.App.__new__(N.App)
            app.out_png, app.last_air, app.last_mode = None, {}, "airplay"
            app.pub_sig, app.pub_at, app.pub_art = None, 0, None
            app.air = N.AirPlayMeta("/none")
            for c, v in ((b"clip", b"1.2.3.4"), (b"dapo", b"3689"), (b"acre", b"tok"), (b"pbeg", b"")):
                app.air.parse(meta(b"ssnc", c, v))

            def publish(source):
                m = N.Model("http://none")
                m.status, m.mon, m.fetched = {"output": {"source": source}}, {}, time.monotonic()
                app.publish(N.view(m, app.air.snapshot()), force=True)
                with open(N.NP_JSON) as f:
                    return json.load(f)
            app.air.parse(meta(b"core", b"minm", b"Song") + meta(b"core", b"asar", b"Artist"))
            self.assertEqual(publish("airplay")["title"], "Song")
            app.air.parse(meta(b"ssnc", b"pend"))
            closing = publish("airplay")            # the output closes 2 s later
            self.assertEqual((closing["title"], closing["artist"], closing["playing"]),
                             ("Song", "Artist", False))
            paused = publish(None)
            self.assertEqual((paused["mode"], paused["airplay"]["title"]), ("idle", "Song"))


@unittest.skipUnless(N, "needs python3-pil")
class ButtonTest(unittest.TestCase):
    def press(self, *held_gap):
        """Press K1 for `held` s, then wait `gap` s, for each pair."""
        with tempfile.TemporaryDirectory() as d:
            fifo = os.path.join(d, "ev")
            os.mkfifo(fifo)
            got = []
            b = N.Button({}, got.append)

            def reader():
                try:
                    b.read(fifo)
                except OSError:
                    pass
            t = threading.Thread(target=reader, daemon=True)
            t.start()
            with open(fifo, "wb", buffering=0) as f:
                for held, gap in held_gap:
                    f.write(N.EVENT.pack(0, 0, N.EV_KEY, b.KEY_HOME, 1))
                    time.sleep(held)
                    f.write(N.EVENT.pack(0, 0, N.EV_KEY, b.KEY_HOME, 0))
                    time.sleep(gap)
            t.join(2)
            return got

    def test_single_double_long(self):
        self.assertEqual(self.press((0.05, 0.5)), ["play"])
        self.assertEqual(self.press((0.05, 0.1), (0.05, 0.5)), ["star"])
        self.assertEqual(self.press((0.9, 0.5)), ["next"])


if __name__ == "__main__":
    unittest.main()
