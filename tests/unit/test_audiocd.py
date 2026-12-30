"""audiocd: the track list, the stream's bytes, reading ahead, the titles."""
import http.client
import json
import os
import random
import stat
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock
import urllib.error

import common

C = common.load("audiocd")
C.log.disabled = True

# an enhanced CD: 15 tracks and a data session
STARTS = [0, 21597, 39604, 56211, 77372, 96601, 112520, 129199, 148553, 166887,
          181269, 209209, 225826, 245637, 269144]
ENHANCED = [(i + 1, s, True) for i, s in enumerate(STARTS)] + [(16, 292143, False)], 293939

# cd-paranoia for a made-up disc: "-d image.cue N[.off]- -"; it writes to
# the end of the disc, and dies at the sector named in the file "scratch".
# "joins" (sector:samples) is a disc burned track by track: from that sector on
# a new start lands so many samples beside the place an earlier run went on to
READER = """#!%s -I
import os, re, sys, time
dev, span = sys.argv[sys.argv.index("-d") + 1], sys.argv[-2]
d = os.path.dirname(dev)
open(d + "/runs", "a").write(span + "\\n")
t, off = map(int, re.fullmatch(r"(\\d+)\\[\\.(\\d+)\\]-", span).groups())
first = {int(a): int(b) for a, b in (x.split(":") for x in open(d + "/starts").read().split())}[t] + off
bad = int(open(d + "/scratch").read()) if os.path.exists(d + "/scratch") else 1 << 40
sys.stderr.write("##: 0 [read] @ 1176\\n##: 6 [skip] @ %%d\\n" %% (first * 1176) if os.path.exists(d + "/skip") else "")
sys.stderr.flush()
f = open(d + "/disc.bin", "rb"); f.seek(first * 2352)
if os.path.exists(d + "/joins"):
    j = [tuple(map(int, x.split(":"))) for x in open(d + "/joins").read().split()]
    f = open(d + "/burned.bin", "rb"); f.seek(first * 2352 + 4 * sum(n for a, n in j if a <= first))
s = first
while s < bad:
    b = f.read(2352)
    if not b: break
    try: sys.stdout.buffer.write(b)
    except BrokenPipeError: break
    s += 1
""" % sys.executable


class DiscTest(unittest.TestCase):
    def test_an_enhanced_cd(self):
        d = C.Disc(*ENHANCED)
        self.assertEqual(d.id, "Jgk8efgkZ8XTQ8cDD9hom5VSAGQ-")
        self.assertEqual((len(d.tracks), d.end, d.extra), (15, 280743, True))
        self.assertEqual(d.tracks[15], (269144, 280743 - 269144))

    def test_music_after_data(self):
        """Old games: the data is track 1, with no session of its own."""
        d = C.Disc([(1, 0, False), (2, 1000, True), (3, 2000, True)], 3000)
        self.assertEqual(d.tracks, {2: (1000, 1000), 3: (2000, 1000)})

    def test_pre_emphasis(self):
        """The flag is bit 0 of the control nibble; on data it means another thing."""
        control = {1: 0, 2: 1, 3: 3, 4: 5}

        def ioctl(fd, what, b):
            if what == C.Drive.TOCHDR:
                b[:] = bytes((1, 4))
            else:
                b[1] = 1 | control.get(b[0], 0) << 4        # ADR 1 below it
                b[4:8] = (20000 * min(b[0], 5)).to_bytes(4, sys.byteorder)
        with unittest.mock.patch.object(C.fcntl, "ioctl", ioctl):
            toc, end = C.Drive(os.devnull).toc()
        self.assertEqual(toc, [(1, 20000, True, False), (2, 40000, True, True),
                               (3, 60000, True, True), (4, 80000, False, False)])
        self.assertEqual((end, C.Disc(toc, end).emphasis), (100000, {2, 3}))
        self.assertEqual(C.Disc(*ENHANCED).emphasis, set())

    def test_only_data(self):
        self.assertEqual(C.Disc([(1, 0, False)], 1000).tracks, {})


class ServiceTest(unittest.TestCase):
    T = {1: (0, 151), 2: (151, 310), 3: (461, 75), 4: (536, 464)}

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.write("disc.bin", random.Random(3).randbytes(1000 * 2352))
        self.cue(self.T)
        r = self.write("reader", READER)
        os.chmod(r, stat.S_IRWXU)
        for k, v in (("PARANOIA", r), ("DISCS_DIR", self.dir.name + "/discs")):
            self.addCleanup(setattr, C, k, getattr(C, k))
            setattr(C, k, v)
        self.addCleanup(setattr, C.Service, "FIRST", C.Service.FIRST)
        C.Service.FIRST = 2
        self.svc = C.Service(C.Image(self.dir.name + "/disc.cue"), ahead=6, low=3, lookup=False)
        self.addCleanup(self.svc.forget)
        self.svc.look()
        self.srv = C.ThreadingHTTPServer(("127.0.0.1", 0), C.Handler)
        self.srv.daemon_threads, self.srv.svc = True, self.svc
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)

    def write(self, name, data):
        p = os.path.join(self.dir.name, name)
        with open(p, "wb" if isinstance(data, bytes) else "w") as f:
            f.write(data)
        return p

    def cue(self, tracks):
        msf = lambda s: "%02d:%02d:%02d" % (s // 4500, s // 75 % 60, s % 75)
        self.write("disc.cue", 'FILE "disc.bin" BINARY\n' + "".join(
            f"  TRACK {t:02d} AUDIO\n    INDEX 01 {msf(a)}\n" for t, (a, _) in tracks.items()))
        self.write("starts", " ".join(f"{t}:{a}" for t, (a, _) in tracks.items()))

    def open(self, tracks, rng=None, method="GET"):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.server_port, timeout=20)
        self.addCleanup(c.close)
        c.request(method, tracks if isinstance(tracks, str) else
                  "/%s/%s.wav" % (self.svc.disc.id, "-".join(map(str, tracks))),
                  headers={"Range": rng} if rng else {})
        return c.getresponse()

    def sound(self, *tracks, t=None):
        with open(self.dir.name + "/disc.bin", "rb") as f:
            d = f.read()
        return b"".join(d[a * 2352:(a + n) * 2352] for a, n in ((t or self.T)[x] for x in tracks))

    def runs(self):
        with open(self.dir.name + "/runs") as f:
            return f.read().split()

    def test_pre_emphasis_is_told(self):
        self.assertFalse(any(t["emphasis"] for t in self.svc.status()["tracks"]))
        with open(self.dir.name + "/disc.cue") as f:
            s = f.read()
        self.write("disc.cue", s.replace("TRACK 03 AUDIO\n", "TRACK 03 AUDIO\n    FLAGS DCP PRE\n"))
        self.svc.forget()
        self.svc.look()
        self.assertEqual([t["n"] for t in self.svc.status()["tracks"] if t["emphasis"]], [3])
        r = self.open(f"/{self.svc.disc.id}/3.emphasis.wav")    # the same sound
        self.assertEqual((r.status, r.read()[44:]), (200, self.sound(3)))

    def test_tracks_in_a_row_without_a_gap(self):
        for row in ([1, 2, 3, 4], [2], [4, 2, 3], [3, 4]):
            r = self.open(row)
            b = r.read()
            self.assertEqual(int(r.getheader("Content-Length")), len(b))
            self.assertEqual(b[44:], self.sound(*row), row)
            self.assertEqual(int.from_bytes(b[40:44], "little"), len(b) - 44)

    def test_the_whole_disc_is_read_in_one_go(self):
        self.svc.reader.low = self.svc.reader.ahead     # no rest
        self.open([1, 2, 3, 4]).read()
        self.assertLessEqual(len(self.runs()), 2)       # the start, then the rest
        self.assertEqual(self.runs()[0], "1[.0]-")

    def test_no_jump_when_the_drive_goes_on_after_a_rest(self):
        """A disc burned track by track: every start lands beside the last."""
        with open(self.dir.name + "/disc.bin", "rb") as f:
            d = f.read()
        for joins, music in (("151:12 461:-30 536:102", d), ("151:-12 461:-40", d),
                             ("151:12 536:90", d[:460 * 2352] + bytes(80 * 2352) + d[540 * 2352:])):
            self.svc.forget()
            self.write("burned.bin", music + d[:20 * 2352])
            self.write("joins", joins)
            open(self.dir.name + "/runs", "w").close()
            self.svc.look()
            rd, got = self.svc.reader, b""
            for piece in C.Stream(self.svc.disc, [1, 2, 3, 4]).chunks(rd, 0):
                got += piece
                end = time.monotonic() + 5      # play on once the drive rests
                while (rd.proc or rd.filling) and time.monotonic() < end:
                    time.sleep(.005)
            self.assertGreater(len(self.runs()), 2, "it never rested")
            n = next((i for i in range(0, len(music), 4) if got[i:i + 4] != music[i:i + 4]), None)
            # a start that lands early or late may only cost the last samples
            self.assertEqual(len(got), len(music))
            self.assertTrue(n is None or n >= len(music) - 4 * 102 and not any(got[n:]),
                            (joins, n and n / 4 / 588))

    def test_the_start_is_ready_and_the_drive_let_go(self):
        end = time.monotonic() + 5
        while (len(self.svc.reader.blocks) < 2 or self.svc.reader.proc) and time.monotonic() < end:
            time.sleep(.02)
        self.assertEqual((sorted(self.svc.reader.blocks), self.svc.reader.proc), ([0, 1], None))
        r = self.open([1, 2, 3, 4])
        self.assertEqual(r.read()[44:], self.sound(1, 2, 3, 4))
        self.assertEqual(self.runs()[:2], ["1[.0]-", "1[.75]-"])  # a second twice, to join them

    def test_jumps(self):
        w = self.sound(1, 2, 3, 4)
        for at in (0, 1, 2352 * 75, 2352 * 700 + 5, len(w) - 1, 2352 * 100):
            r = self.open([1, 2, 3, 4], f"bytes={at + 44}-")
            self.assertEqual((r.status, r.read()), (206, w[at:]), at)
        r = self.open([1], "bytes=10-49")
        self.assertEqual(r.read()[-6:], w[:6])
        self.assertEqual(self.open([1], "bytes=99999999-").status, 416)

    def test_a_jump_back_needs_no_drive(self):
        r = self.open([1, 2, 3, 4])
        r.read(44 + 2352 * 75 * 5)
        time.sleep(.3)
        n = len(self.runs())
        self.open([1, 2, 3, 4], "bytes=44-").read(2352 * 75 * 2)
        self.assertEqual(len(self.runs()), n)

    def test_it_reads_only_so_far_ahead(self):
        r = self.open([1, 2, 3, 4])
        r.read(1000)
        time.sleep(.5)
        with self.svc.reader.cv:
            # what the network took counts as played
            have = max(self.svc.reader.blocks)
        self.assertLessEqual(len(self.svc.reader.blocks), 60 + 6)
        self.assertEqual(self.svc.status()["reading"]["error"], "")
        self.assertGreaterEqual(have, 3)

    def test_the_start_stays_ready(self):
        self.svc.reader.BEHIND = 0
        for row in ([1, 2, 3, 4], [4]):         # played past it, and elsewhere
            self.open(row).read()
            self.assertTrue({0, 1} <= set(self.svc.reader.blocks), row)

    def test_music_that_starts_late(self):
        t = {1: (33, 118), 2: (151, 849)}
        self.cue(t)
        self.svc.forget()
        self.svc.look()
        self.assertEqual(self.open([1, 2]).read()[44:], self.sound(1, 2, t=t))

    def test_a_place_that_can_not_be_read(self):
        self.write("scratch", "500")
        t = time.monotonic()
        r = self.open([1, 2, 3, 4])
        with self.assertRaises(http.client.IncompleteRead) as e:
            r.read()
        self.assertEqual(e.exception.partial[44:], self.sound(1, 2, 3, 4)[:450 * 2352])
        self.assertLess(time.monotonic() - t, 10)
        self.assertIn("can't be read", self.svc.status()["reading"]["error"])
        os.remove(self.dir.name + "/scratch")
        self.assertEqual(self.open([4]).read()[44:], self.sound(4))     # cleaned: it goes on

    def test_doubtful_places_are_counted(self):
        self.write("skip", "")
        self.open([1]).read()
        time.sleep(.1)
        self.assertEqual(self.svc.status()["reading"]["skips"], 1)

    def test_out_of_the_drive(self):
        did = self.svc.disc.id
        r = self.open([1, 2, 3, 4])
        r.read(100)
        self.assertEqual(self.open("/eject", method="POST").status, 200)
        self.svc.look()
        self.assertEqual(self.svc.status(), {"state": "open"})
        self.assertEqual(self.open(f"/{did}/1.wav").status, 404)

    def test_nonsense(self):
        for p in ("/", "/x/1.wav", f"/{self.svc.disc.id}/9.wav", f"/{self.svc.disc.id}/.wav", "/art"):
            self.assertEqual(self.open(p).status, 404, p)


def release(title, n=15, disc=None, **kw):
    return dict({"id": "r-" + title, "title": title, "artist-credit": [{"name": "The Servant"}],
                 "status": "Official", "date": "2004-03-01", "media": [{
                     "position": 1, "discs": [{"id": disc}] if disc else [],
                     "tracks": [{"position": i + 1, "title": f"Song {i + 1}"} for i in range(n)]}]}, **kw)


class NamesTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.disc = C.Disc(*ENHANCED, "3700290201299")
        self.answers, self.asked = [], []
        for k, v in (("DISCS_DIR", self.dir.name), ("fetch", self.fetch)):
            self.addCleanup(setattr, C, k, getattr(C, k))
            setattr(C, k, v)

    def fetch(self, url, limit=0):
        self.asked.append(url)
        a = self.answers.pop(0) if self.answers else OSError("down")
        if isinstance(a, Exception):
            raise a
        return a if isinstance(a, bytes) else json.dumps(a).encode()

    def names(self, again=(0, 0)):
        n = C.Names.__new__(C.Names)
        n.AGAIN = again
        n.__init__(self.disc)
        if n.ident:
            n.join(5)
        return n

    def test_the_right_release_among_several(self):
        d = {"id": self.disc.id, "releases": [
            release("Other", disc=self.disc.id),
            release("Right", disc=self.disc.id, barcode="3700290201299"),
            release("Longer", 18)]}
        got = C.pick(d, self.disc)
        self.assertEqual((got["title"], got["sure"], got["tracks"]["15"]),
                         ("Right", True, {"title": "Song 15", "artist": "The Servant"}))

    def test_only_similar_discs(self):
        self.assertEqual(C.pick({"releases": [release("Longer", 18)]}, self.disc), None)
        self.assertFalse(C.pick({"releases": [release("Similar")]}, self.disc)["sure"])
        self.assertEqual(C.pick({}, self.disc), None)

    def test_the_second_disc_of_a_set(self):
        r = release("Set")
        r["media"].append(dict(release("x", 15, self.disc.id)["media"][0], position=2))
        self.assertEqual(C.pick({"id": self.disc.id, "releases": [r]}, self.disc)["title"], "Set (CD 2)")

    def test_asked_again_and_then_kept(self):
        self.answers = [OSError("502"), {"id": self.disc.id, "releases": [release(
            "T", disc=self.disc.id, **{"cover-art-archive": {"front": True}})]}, OSError("502"), b"JPEG"]
        n = self.names((0, 0, 0))
        self.assertEqual((n.state, n.info["title"], n.art), ("found", "T", b"JPEG"))
        asked = len(self.asked)
        n = self.names()
        self.assertEqual((n.info["title"], n.art, len(self.asked)), ("T", b"JPEG", asked))

    def test_the_cover_of_another_edition(self):
        none = urllib.error.HTTPError("", 404, "", {}, None)
        self.answers = [{"id": self.disc.id, "releases": [release("T", disc=self.disc.id, **{
            "release-group": {"id": "g"}, "cover-art-archive": {"front": True}})]}, none, b"JPEG"]
        self.assertEqual(self.names().art, b"JPEG")
        self.assertEqual([u.split(".org/")[1] for u in self.asked[1:]],
                         ["release/r-T/front-500", "release-group/g/front-500"])

    def test_no_cover_anywhere(self):
        none = urllib.error.HTTPError("", 404, "", {}, None)
        self.answers = [{"id": self.disc.id, "releases": [release("T", disc=self.disc.id, **{
            "release-group": {"id": "g"}})]}, none]
        self.assertEqual((self.names().state, len(self.asked)), ("found", 2))
        self.assertEqual((self.names().state, len(self.asked)), ("found", 2))   # kept: not asked again

    def test_a_busy_server_is_asked_again_soon_but_not_too_often(self):
        waits, busy = [], lambda h={}: urllib.error.HTTPError("", 503, "busy", h, None)

        class Gone:
            is_set = staticmethod(lambda: False)
            wait = staticmethod(lambda s: waits.append(s))
        n = C.Names.__new__(C.Names)
        n.enabled, n.disc, n.path = True, self.disc, self.dir.name + "/x"
        n.gone, n.state, n.info, n.art = Gone, "asking", None, None
        self.answers = [busy(), busy({"Retry-After": "30"}), busy({"Retry-After": "2"})]
        n.run()                         # then nothing but failures
        self.assertEqual(waits[:4], [5, 30, 5, 5])
        self.assertGreaterEqual(min(waits), 5)
        self.assertEqual(waits[-4:], [60, 300, 900, 3600])
        self.assertLess(sum(C.Names.AGAIN[:-4]), 150)

    def test_down_or_unknown(self):
        self.assertEqual(self.names().state, "waiting")
        self.answers = [urllib.error.HTTPError("", 404, "", {}, None)]
        self.assertEqual(self.names().state, "unknown")
        self.assertEqual(os.listdir(self.dir.name), [])

    def test_only_the_track_positions_are_sent(self):
        self.names(())
        self.assertRegex(self.asked[0], r"^https://musicbrainz\.org/ws/2/discid/Jgk8efgkZ8XTQ8cDD9hom5VSAGQ-"
                         r"\?toc=1\+15\+280893\+150(\+\d+){14}&fmt=json&cdstubs=no&inc=artist-credits\+recordings\+release-groups$")


if __name__ == "__main__":
    unittest.main()
