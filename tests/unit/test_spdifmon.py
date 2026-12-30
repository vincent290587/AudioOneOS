"""spdifmon: the verdicts must be right, or no other sound test means much."""
import http.server
import io
import json
import os
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

import common
sys.path.insert(0, os.path.join(common.TOP, "tests", "board"))
import signals

M64 = (1 << 64) - 1


class LateThread:
    """Runs when the test says so: hash_source needs the lock poll() holds."""
    waiting = []

    def __init__(self, target, args=(), daemon=None):
        self.run = lambda: target(*args)

    def start(self):
        self.waiting.append(self.run)

    @classmethod
    def run_all(cls):
        while cls.waiting:
            cls.waiting.pop(0)()


class Track:
    """A track on the simulated wire: non-zero samples from start on."""
    RATE = 1000

    def __init__(self, uri, start, length, wire_sum=None):
        self.uri, self.start, self.length = uri, start, length
        self.n = int(length * self.RATE)
        self.h = random.Random(uri).getrandbits(64)
        self.wire = self.h if wire_sum is None else wire_sum

    def at(self, t):
        k = max(0, min(self.n, int((t - self.start) * self.RATE)))
        return (self.wire if k == self.n else self.wire * k // self.n), k


class VerifierTest(unittest.TestCase):
    def run_sim(self, tracks, renderer, until, polls=1.0, unseen=lambda t: False):
        """renderer(t) -> (state, uri, pos, dur) as gmrender reports it."""
        m = common.load("spdifmon")
        clock = m.time = common.Clock(time, 0.0)
        by_uri = {t.uri: t for t in tracks}

        class T:
            Thread = LateThread
            Lock = staticmethod(__import__("threading").Lock)
        m.threading = T
        m.pcmhash = lambda uri, **kw: {"hash": "0x%016x" % by_uri[uri].h, "nonzero": by_uri[uri].n,
                                 "format": "flac", "rate": 44100, "bits": 16, "md5": "ok"}
        m.lan_url = lambda u: u

        def state(url):
            s, uri, pos, dur = renderer(clock.t)
            return s, uri, "audio/flac", uri, pos, dur
        m.renderer_state = state
        m.log.disabled = True
        v = m.Verifier("x")
        hist, verdicts, last = [], [], None
        for i in range(int(until * 10)):
            clock.t = i / 10
            parts = [t.at(clock.t) for t in tracks]
            if not unseen(clock.t):
                hist.append((clock.t, sum(p[0] for p in parts) & M64, sum(p[1] for p in parts)))
            if i % int(polls * 10) == 3:
                v.poll(list(hist))
                LateThread.run_all()
                if v.last is not last:
                    last = v.last
                    verdicts.append((last["title"], last["state"]))
        return verdicts

    @staticmethod
    def play(*tracks, stopped=0.5):
        """gmrender playing tracks one after the other, STOPPED for `stopped`
        s after each one."""
        def r(t):
            for x in reversed(tracks):
                if t >= x.start - 0.3:
                    if t < x.start + x.length:
                        return "PLAYING", x.uri, max(0, int(t - x.start)), x.length
                    return "STOPPED", x.uri, 0, x.length
            return "STOPPED", "", 0, 0
        return r

    def test_good_track_is_verified(self):
        a = Track("a", 5, 20)
        self.assertEqual(self.run_sim([a], self.play(a), 45), [("a", "verified")])

    def test_one_altered_sample_is_a_mismatch(self):
        a = Track("a", 5, 20)
        a.wire = (a.h + 1) & M64
        self.assertEqual(self.run_sim([a], self.play(a), 45), [("a", "mismatch")])

    def test_stopped_early_is_incomplete(self):
        a = Track("a", 5, 20)

        def r(t):
            return self.play(a)(t) if t < 15 else ("STOPPED", "a", 0, 20)
        a.at = lambda t, at=a.at: at(min(t, 15))
        self.assertEqual(self.run_sim([a], r, 45), [("a", "incomplete")])

    def test_stopped_before_a_position_was_read(self):
        """2026-12-23: stopped about 1 s after its start, a 3-minute track
        was called NOT bit-perfect."""
        for last in (0.6, 0.9, 1.2, 1.6):
            a = Track("a", 5, 60)
            a.at = lambda t, at=a.at: at(min(t, 5 + last))

            def r(t):
                if 4.7 <= t < 5 + last:
                    return "PLAYING", "a", 0, 60
                return "STOPPED", "a" if t > 4 else "", 0, 60 if t > 4 else 0
            self.assertEqual(self.run_sim([a], r, 40), [("a", "incomplete")], last)

    def test_seek_is_incomplete(self):
        a = Track("a", 5, 40)
        full = a.at

        def wire(t):                    # at 15 s: jump 20 s ahead
            h, k = full(t)
            return (h + (7 if t > 15 else 0)) & M64, k

        def r(t):
            if t < 15:
                return self.play(a)(t)
            if t < 25:
                return "PLAYING", "a", int(t - 5 + 20), 40
            return "STOPPED", "a", 0, 40
        a.at = lambda t: wire(min(t, 25))
        self.assertEqual(self.run_sim([a], r, 45), [("a", "incomplete")])

    def test_queue_advance_between_polls(self):
        """soak-2026-12-21 §5: STOPPED falls between two polls, and the
        old track was called 'skipped' although it played to its end."""
        a = Track("a", 5, 20)
        b = Track("b", 25.6, 20)
        got = self.run_sim([a, b], self.play(a, b), 70)
        self.assertEqual(got, [("a", "verified"), ("b", "verified")])

    def test_queue_advance_with_the_wire_behind(self):
        """The old track's last second is still buffered when the next one
        is announced."""
        a = Track("a", 6, 20)
        b = Track("b", 26.4, 20)

        def early(t):
            return self.play(a, b)(t + 0.9)
        got = self.run_sim([a, b], early, 70)
        self.assertEqual(sorted(got), [("a", "verified"), ("b", "verified")])

    def test_gapless_advance_is_not_called_a_mismatch(self):
        a = Track("a", 5, 20)
        b = Track("b", 25, 20)
        got = self.run_sim([a, b], self.play(a, b), 70)
        self.assertNotIn("mismatch", [v for _, v in got if _ == "a"])

    def test_queue_advance_altered_is_still_a_mismatch(self):
        a = Track("a", 5, 20)
        a.wire = (a.h + 1) & M64
        b = Track("b", 25.6, 20)
        got = self.run_sim([a, b], self.play(a, b), 70)
        self.assertIn(("a", "mismatch"), got)
        self.assertIn(("b", "verified"), got)

    def test_stale_position_after_a_uri_change(self):
        """soak-2026-12-21 §5: right after a URI change gmrender still
        reports the old track's position and duration."""
        a = Track("a", 5, 72)
        a.wire = (a.h + 1) & M64         # only the end can be judged

        def r(t):
            if 4.7 <= t < 6.8:
                return "PLAYING", "a", 18, 97
            return self.play(a)(t)
        self.assertEqual(self.run_sim([a], r, 100), [("a", "mismatch")])

    def test_skipped_track_is_never_a_mismatch(self):
        a = Track("a", 5, 60)
        b = Track("b", 20, 20)
        a.at = lambda t, at=a.at: at(min(t, 19.5))
        got = self.run_sim([a, b], self.play(a, b), 60)
        self.assertEqual(sorted(got), [("a", "incomplete"), ("b", "verified")])


    def quick_skip(self, **kw):
        """20 ms of x still come out under y's title, then 0.25 s of silence."""
        x, y = Track("x", 5, 0.02), Track("y", 5.27, 20)
        return self.run_sim([x, y], self.play(y), 50, **kw)

    def test_quick_skip_is_verified(self):
        self.assertEqual(self.quick_skip(), [("y", "verified")])

    def test_silence_not_sampled_is_why(self):
        """The false mismatch of 2026-12-23, and the reason for Poller."""
        self.assertEqual(self.quick_skip(unseen=lambda t: 5.0 < t < 5.25), [("y", "mismatch")])


class PollerTest(unittest.TestCase):
    def test_a_slow_player_does_not_hold_up_the_sampling(self):
        import threading
        m = common.load("spdifmon")
        m.log.disabled = True
        go, calls = threading.Event(), []

        class Slow:
            def poll(self, hist):
                calls.append(hist)
                go.wait(5)
                raise ValueError("a bad reply")
        p = m.Poller(Slow())
        t = time.monotonic()
        p.tick([1])
        p.tick([2])                      # the first is still waiting
        self.assertLess(time.monotonic() - t, 1)
        go.set()
        p.thread.join(5)
        p.tick([3])                      # survived the bad reply
        p.thread.join(5)
        self.assertEqual(calls, [[1], [3]])


class DecodeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = common.load("spdifmon")

    def test_depth(self):
        self.assertIsNone(self.m.depth(0))
        self.assertEqual(self.m.depth(0xFFFF00), 16)
        self.assertEqual(self.m.depth(0xFFFFFF), 24)

    def test_channel_status(self):
        self.assertEqual(self.m.cs_decode(0x0B02000004),
                         {"rate": 48000, "bits": 24, "audio": True, "emphasis": False})
        self.assertTrue(self.m.cs_decode(0x020000000C)["emphasis"])
        self.assertFalse(self.m.cs_decode(0x020000000E)["emphasis"])    # not audio
        self.assertIsNone(self.m.cs_decode(1))

    def test_registers_are_written_as_whole_words(self):
        """Byte stores cleared the counters at random (2026-12-22)."""
        with open(common.path("spdifmon")) as f:
            src = f.read()
        cls = src[src.index("class Monitor"):src.index("\ndef depth")]
        self.assertNotIn("pack_into", cls)
        self.assertNotIn("unpack_from", cls)


class BoardTempTest(unittest.TestCase):
    def test_a_busy_sensor_does_not_stop_the_monitor(self):
        """The I2C bus was stuck: reading answered EAGAIN, on which Python's
        text files raise TypeError (box, 2026-12-28)."""
        spdifmon = common.load("spdifmon")

        class Busy(io.RawIOBase):
            def readable(self):
                return True

            def readinto(self, b):
                return None

        def fake_open(path, *a):
            if path.endswith("/name"):
                return io.StringIO("lm75\n")
            if path.endswith("temp1_input"):
                return io.TextIOWrapper(io.BufferedReader(Busy()))
            raise FileNotFoundError(path)

        with mock.patch.object(spdifmon.glob, "glob", lambda p: ["/hwmon0"]), \
                mock.patch.object(spdifmon, "open", fake_open, create=True):
            self.assertEqual(spdifmon.board_temp(), (None, None))


class CrystalTest(unittest.TestCase):
    """chrony's drift file: the crystal's error, or None if it isn't known."""

    def read(self, text):
        m = common.load("spdifmon")
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "drift")
            if text is not None:
                with open(path, "w") as f:
                    f.write(text)
            m.DRIFT = path
            return m.crystal_ppm(), m.ClockWatch().info({})["crystal_ppm"]

    def test_known(self):
        self.assertEqual(self.read("           -9.477158             0.083126\n"), (-9.48, -9.48))

    def test_not_known(self):
        for text in (None, "", "-9.4", "junk 0.1", "nan 0.1", "-9.4 nan", "-9.4 100.0", "9000 0.1"):
            self.assertEqual(self.read(text), (None, None), text)


class CaptureTest(unittest.TestCase):
    def test_saving_does_not_hold_up_the_sampling(self):
        m = common.load("spdifmon")
        with tempfile.TemporaryDirectory() as d:
            m.CAP_DIR = d
            real, done = m.write_capture, []

            def slow(*a):
                time.sleep(0.4)
                real(*a)
                done.append(1)
            m.write_capture = slow

            class Mon:
                cap_read = lambda s: ([1, 2, 3], 1)
                cap_state = lambda s: {"cause": 8}
            t = time.monotonic()
            name, n, trig = m.save_capture(Mon(), 44100)
            self.assertLess(time.monotonic() - t, 0.1)
            while not done and time.monotonic() - t < 5:
                time.sleep(0.02)
            with open(os.path.join(d, name)) as f:
                self.assertEqual(json.load(f)["entries"], [1, 2, 3])


@unittest.skipUnless(os.path.exists("/usr/include/FLAC/stream_decoder.h") and shutil.which("gcc"),
                     "needs gcc and libflac-dev")
class FetchTest(unittest.TestCase):
    """The monitor's download must leave the line to the player."""

    def fetch(self, size, **kw):
        m = common.load("spdifmon")
        got = []

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(h):
                h.send_response(200)
                h.send_header("Content-Length", str(size))
                h.end_headers()
                try:
                    h.wfile.write(bytes(size))
                    got.append(size)
                except OSError:
                    pass

            def log_message(h, *a):
                pass
        with tempfile.TemporaryDirectory() as d:
            m.PCMHASH = os.path.join(d, "count")
            with open(m.PCMHASH, "w") as f:
                f.write("#!/bin/sh\necho \"{\\\"bytes\\\": $(wc -c)}\"\n")
            os.chmod(m.PCMHASH, 0o755)
            srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
            srv.daemon_threads = True
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            t = time.monotonic()
            try:
                res = m.pcmhash(f"http://127.0.0.1:{srv.server_port}/x", **kw)
            finally:
                srv.shutdown()
                srv.server_close()
            return res, time.monotonic() - t, m

    def test_whole_file_at_the_set_pace(self):
        res, t, m = self.fetch(1500000)
        self.assertEqual(res, {"bytes": 1500000})
        self.assertGreater(t, 1500000 / m.FETCH_BPS - 0.2)

    def test_gives_up_when_unwanted(self):
        end = time.monotonic() + 0.4
        res, t, m = self.fetch(30000000, unwanted=lambda: time.monotonic() > end)
        self.assertIsNone(res)
        self.assertLess(t, 3)

    def test_only_a_track_left_early_is_given_up(self):
        m = common.load("spdifmon")
        for ended, pos, state, want in ((None, 5, "hashing", False), (9, 5, "hashing", True),
                                        (9, 199, "hashing", False), (9, None, "hashing", False),
                                        (9, 199, "incomplete", True)):
            t = m.Track("u", "audio/flac", "t", 200, 0)
            t.ended, t.last_pos, t.state = ended, pos, state
            self.assertEqual(m.Verifier.skipped(t), want, (ended, pos, state))

    def test_given_up_is_incomplete(self):
        m = common.load("spdifmon")
        m.log.disabled = True
        v, t = m.Verifier("x"), m.Track("u", "audio/flac", "t", 200, 0)
        m.pcmhash = lambda uri, **kw: None
        v.hash_source(t)
        self.assertEqual((t.state, v.last["state"]), ("incomplete", "incomplete"))


class PcmhashTest(unittest.TestCase):
    """pcmhash against the independent Python hash of tests/board/signals."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        cls.exe = os.path.join(cls.dir.name, "pcmhash")
        subprocess.run(["gcc", "-O2", "-o", cls.exe, common.path("spdifmon", "pcmhash.c"),
                        "-lFLAC"], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.dir.cleanup()

    def hash(self, data):
        r = subprocess.run([self.exe], input=data, capture_output=True)
        return json.loads(r.stdout)

    def test_wav(self):
        for bits in (16, 24):
            s = signals.noise(1, 0.2, 44100, bits)
            want = signals.wire_hash(s, bits)
            got = self.hash(signals.wav(s, 44100, bits))
            self.assertEqual((int(got["hash"], 16), got["nonzero"]), want)

    @unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
    def test_flac(self):
        for bits in (16, 24):
            s = signals.noise(2, 0.2, 96000, bits)
            got = self.hash(signals.flac(signals.wav(s, 96000, bits), bits))
            self.assertEqual((int(got["hash"], 16), got["nonzero"]), signals.wire_hash(s, bits))
            self.assertEqual((got["md5"], got["bits"]), ("ok", bits))

    def test_one_lsb_changes_the_hash(self):
        s = signals.noise(3, 0.1, 44100, 24)
        a = self.hash(signals.wav(s, 44100, 24))
        self.assertNotEqual(a["hash"], self.hash(signals.wav(signals.alter(s), 44100, 24))["hash"])

    def test_swapped_channels_change_the_hash(self):
        s = signals.noise(4, 0.1, 44100, 24)
        t = s[:]
        t[0::2], t[1::2] = s[1::2], s[0::2]
        self.assertNotEqual(signals.wire_hash(s, 24), signals.wire_hash(t, 24))


if __name__ == "__main__":
    unittest.main()
