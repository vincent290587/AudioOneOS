"""tvscreen: when the picture is on, the remote's keys, what is drawn."""
import configparser
import json
import os
import struct
import threading
import unittest

import common

try:
    T = common.load("tvscreen")
    T.log.disabled = True
    from PIL import Image
except ImportError:
    T = None

LISTS = [{"id": "p1", "name": "Discover Weekly", "art": "http://x/1"},
         {"id": "p2", "name": "daylist • jazz monday", "art": ""}]
RADIOS = [{"id": "fip", "name": "FIP", "now": {"title": "S", "artist": "A", "art": ""}},
          {"id": "rp", "name": "Radio Paradise"}]
WANTED = ["spotify:Discover Weekly", "spotify:daylist", "radio:gone", "radio:fip", "radio:rp"]


class FakeRemote:
    def __init__(self):
        self.addr, self.queue, self.sent = (0x1000, 4), [], []

    def address(self):
        return self.addr

    def events(self, wait):
        q, self.queue = self.queue, []
        return q

    def ask_power(self):
        self.sent.append("power?")

    def ask_source(self):
        self.sent.append("source?")

    def menu(self):
        self.sent.append("menu")


class FakeOut:
    def __init__(self):
        self.on, self.plugged, self.pictures, self.strips = False, True, 0, 0

    def connected(self):
        return self.plugged

    def start(self):
        self.on = True
        return 640, 360

    def stop(self):
        self.on = False

    def show(self, img):
        self.pictures += 1

    def part(self, x, y, img):
        self.strips += 1


@unittest.skipUnless(T, "needs python3-pil")
class AppTest(unittest.TestCase):
    def setUp(self):
        self.clock = common.Clock(T.time)
        T.time = T.NP.time = self.clock
        self.addCleanup(self.unclock)
        conf = configparser.ConfigParser()
        conf.read(common.path("tvscreen", "tvscreen.conf"))
        self.model = T.NP.Model("http://127.0.0.1:9")
        self.fav = T.Favourites(WANTED, self.model.api)
        self.fav.items = self.fav.match(LISTS, RADIOS)
        self.fav.load = lambda: None
        self.out, self.r = FakeOut(), FakeRemote()
        self.app = T.App(conf, self.model, self.fav, self.out, T.Tv(self.r))
        self.app.thumb = lambda url: None
        self.posts = []
        self.app.post = lambda path, body, name: self.posts.append((path, body))
        self.status({"state": "STOPPED"})

    def unclock(self):
        T.time = T.NP.time = self.clock.real

    def status(self, st):
        self.model.status, self.model.fetched = st, self.clock.t

    def song(self, state="PLAYING"):
        self.status({"state": state, "time": "0:00:10", "duration": "0:03:00",
                     "track": {"title": "Song", "artist": "X", "rate": 44100, "bits": 16},
                     "queue": {"length": 3}, "output": {"source": "upnp"}})

    def run_for(self, s, *events):
        self.r.queue += events
        for _ in range(int(s / 0.5) or 1):
            self.app.step(0)
            self.clock.t += 0.5

    # -- the picture on and off

    def test_on_when_chosen_off_when_not(self):
        self.run_for(1, ("chosen", ""))
        self.assertTrue(self.out.on)
        self.run_for(1, ("other", ""))
        self.assertFalse(self.out.on)
        self.run_for(1, ("chosen", ""))
        self.run_for(1, ("standby", ""))
        self.assertFalse(self.out.on)
        self.assertEqual(self.posts, [])            # the music isn't touched

    def test_a_tv_that_is_on_another_input_stays_there(self):
        self.run_for(2, ("power", "on"))
        self.assertIn("source?", self.r.sent)
        self.run_for(20, ("other", ""))
        self.assertFalse(self.out.on)

    def test_box_restarted_while_the_tv_shows_it(self):
        """Nobody else claims the picture: it's ours."""
        self.run_for(1, ("power", "on"))
        self.assertFalse(self.out.on)
        self.run_for(6)
        self.assertTrue(self.out.on)

    def test_tv_in_standby_is_asked_and_left_alone(self):
        self.run_for(60, ("power", "standby"))
        self.assertFalse(self.out.on)
        self.assertTrue(set(self.r.sent) == {"power?"} and 2 <= len(self.r.sent) <= 5)
        self.run_for(1, ("power", "on"))
        self.run_for(6)
        self.assertTrue(self.out.on)

    def test_without_cec_connected_is_enough(self):
        self.app.tv = T.Tv(None)
        self.app.step(0)
        self.assertTrue(self.out.on)
        self.out.plugged = False
        self.clock.t += 5
        self.app.step(0)
        self.assertFalse(self.out.on)

    def test_blank_when_idle_until_a_key_or_music(self):
        self.run_for(590, ("chosen", ""))
        self.assertTrue(self.out.on)
        self.run_for(15)
        self.assertFalse(self.out.on)
        self.run_for(1, ("key", "ok"))
        self.assertTrue(self.out.on and self.app.up)
        self.run_for(620)
        self.assertFalse(self.out.on)
        self.song()
        self.run_for(1)
        self.assertTrue(self.out.on)

    # -- keys

    def test_choose_a_favourite(self):
        self.assertEqual([t["name"] for t in self.fav.items],
                         ["Discover Weekly", "Daylist • jazz monday", "FIP", "Radio Paradise"])
        self.run_for(1, ("chosen", ""), ("key", "right"))
        self.assertEqual((self.app.up, self.app.chosen), (True, 0))     # only brings them up
        self.run_for(1, ("key", "right"), ("key", "ok"))
        self.assertEqual(self.posts, [("/api/play", {"spotify": "p2"})])
        self.assertFalse(self.app.up)
        self.run_for(1, ("key", "ok"), ("key", "left"), ("key", "left"), ("key", "ok"))
        self.assertEqual(self.posts[1:], [("/api/play", {"radio": "rp"})])

    def test_opens_on_the_station_that_plays_and_goes_away(self):
        self.status({"state": "PLAYING", "radio": {"id": "fip", "name": "FIP"},
                     "output": {"source": "upnp"}})
        self.run_for(1, ("chosen", ""), ("key", "ok"))
        self.assertEqual(self.app.chosen, 2)
        self.run_for(12)
        self.assertFalse(self.app.up)
        self.run_for(1, ("key", "ok"), ("key", "back"))
        self.assertEqual((self.app.up, self.posts), (False, []))

    def test_ok_pressed_again_starts_it_once(self):
        ok = ("key", "ok")
        self.run_for(0, ("chosen", ""), ok, ok, ok, ok)
        self.run_for(0, ok)                     # came while the answer was drawn
        self.assertEqual(len(self.posts), 1)
        self.assertFalse(self.app.up)
        self.run_for(1)
        self.run_for(0, ok)
        self.assertTrue(self.app.up)

    def test_asks_for_the_keys_with_every_picture(self):
        self.r.queue = [("chosen", "")]
        self.app.step(0)
        self.assertEqual(self.r.sent.count("menu"), 1)
        self.app.step(0)
        self.assertEqual(self.r.sent.count("menu"), 1)

    def test_no_favourites(self):
        self.fav.items = []
        self.run_for(1, ("chosen", ""), ("key", "ok"), ("key", "right"), ("key", "ok"))
        self.assertEqual(self.posts, [])

    def test_transport_keys(self):
        self.song()
        self.run_for(1, ("chosen", ""), ("key", "play"), ("key", "pause"), ("key", "next"),
                     ("key", "previous"), ("key", "playpause"), ("key", "0x09"))
        self.assertEqual([b["action"] for _, b in self.posts], ["pause", "next", "prev", "pause"])
        self.posts.clear()
        self.song("PAUSED_PLAYBACK")
        self.run_for(1, ("key", "pause"), ("key", "playpause"), ("key", "play"))
        self.assertEqual([b["action"] for _, b in self.posts], ["resume", "resume"])

    # -- drawing

    def test_only_the_bar_moves(self):
        self.app.shift_every = 0
        self.song()
        self.run_for(10, ("chosen", ""))
        self.assertEqual(self.out.pictures, 1)
        self.assertGreaterEqual(self.out.strips, 8)

    def test_moving_draws_two_tiles_exactly(self):
        """The parts give the same picture as drawing it all again."""
        self.app.sized(960, 540)
        self.app.shift_every = 0
        self.app.key("ok")
        shown, _ = self.app.render(self.clock.t)
        self.app.key("right")
        whole, parts = self.app.render(self.clock.t)
        self.assertEqual((whole, len(parts)), (None, 2))
        for x, y, part in parts:
            shown.paste(part, (x, y))
        self.app.last = None
        again, _ = self.app.render(self.clock.t)
        self.assertEqual(shown.tobytes(), again.tobytes())

    def test_both_conversions_agree(self):
        img = Image.effect_noise((64, 64), 80).convert("RGB")
        a = T.pack(img)
        real, Image.Image.convert = Image.Image.convert, self.no_convert
        try:
            b = T.pack(img)
        finally:
            Image.Image.convert = real
        self.assertEqual(a, b)

    @staticmethod
    def no_convert(*a, **k):
        raise ValueError("conversion not supported")

    def test_every_source_can_be_drawn(self):
        page = T.Page(960, 540)
        long = "Très long " * 40
        air = {"title": long, "artist": long, "album": long, "playing": False, "remote": True,
               "position": 5, "duration": 100, "art": "/api/airplay/art?v=1"}
        for st in ({"state": "STOPPED"}, {"output": {"source": "h1"}},
                   {"output": {"source": "airplay"}, "airplay": air},
                   {"output": {"source": "spotify"}, "spotify": {"status": "playing"}},
                   {"state": "PLAYING", "radio": {"id": "fip", "name": "FIP"},
                    "output": {"source": "upnp"}}):
            self.status(st)
            v = T.now_view(self.model)
            for tiles in (None, [], self.fav.items):
                img = page.draw(v, Image.new("RGB", (40, 40), (200, 10, 10)), tiles, 1, [None] * 6,
                                (18, 8), "note")
                self.assertEqual(img.size, (960, 540))
        self.status({"output": {"source": "airplay"}, "airplay": air})
        v = T.now_view(self.model)
        self.assertEqual((v["title"], v["art"]), (long, self.model.api + air["art"]))

    def test_an_evening_of_covers_takes_little_memory(self):
        page = T.Page(960, 540)
        big, small = page.px(800), page.px(244)
        img = Image.new("RGB", (960, 540))
        for i in range(30):
            page.picture(img, Image.new("RGB", (big, big), (i, 0, 0)), (0, 0, big), "radio")
            self.assertLessEqual(sum(k[1] ** 2 for k in page.pics), 6 * big ** 2)
        self.assertEqual(len(page.pics), 6)
        # the favourites stay beside the song: drawn again, nothing is made anew
        arts = [(Image.new("RGB", (small, small)), small) for _ in range(6)]
        arts.append((Image.new("RGB", (big, big)), page.px(500)))
        for n in range(2):
            was = dict(page.pics)
            for art, s in arts:
                page.picture(img, art, (0, 0, s), "radio")
        self.assertEqual({k: id(p) for k, p in page.pics.items()}, {k: id(p) for k, p in was.items()})

    def test_larger_cover_or_the_given_one(self):
        u = "https://i.scdn.co/image/ab67616d00001e02d2"
        self.app.sized(640, 360)
        asked = []

        class Art:
            def get(self, key, src):
                asked.append(key)
                return False if "b273" in key else "small"
        self.app.art = Art()
        self.assertEqual(self.app.cover(u), "small")
        self.assertEqual(asked, ["https://i.scdn.co/image/ab67616d0000b273d2", u])
        for same in ("http://127.0.0.1/api/cover?item=5", "https://www.radiofrance.fr/s3/a.jpg"):
            self.assertEqual(T.larger(same), same)

    def test_dither_keeps_the_mean(self):
        """A grey between two steps of RGB565 comes out right on average."""
        img = T.ImageChops.add(Image.new("RGB", (64, 64), (19, 18, 21)), T.dither(64, 64))
        data = struct.unpack("<4096H", T.pack(img))
        self.assertAlmostEqual(sum((p >> 11) * 8 for p in data) / 4096, 19, delta=0.6)
        self.assertAlmostEqual(sum((p >> 5 & 63) * 4 for p in data) / 4096, 18, delta=0.6)
        self.assertAlmostEqual(sum((p & 31) * 8 for p in data) / 4096, 21, delta=0.6)


@unittest.skipUnless(T, "needs python3-pil")
class RemoteTest(unittest.TestCase):
    def setUp(self):
        self.r = T.HDMI.Remote.__new__(T.HDMI.Remote)
        self.r.active, self.sent = False, []
        self.r.address = lambda: (0x1000, 4)
        self.r.send = lambda to, *d: self.sent.append((to, *d)) or True

    def ev(self, text):
        return self.r._event(bytes.fromhex(text.replace(":", "")))

    def test_never_wakes_the_tv(self):
        """Image View On, Text View On, or a claim nobody asked for."""
        for m in ("0f:85", "04:8f", "0f:36", "04:44:01", "0f:82:20:00", "0f:85", "04:90:01"):
            self.ev(m)
        self.assertEqual(self.sent, [(0, 0x90, 0)])

    def test_chosen_then_claims(self):
        self.assertEqual(self.ev("0f:86:10:00"), ("chosen", ""))
        self.assertEqual(self.sent, [(15, 0x82, 0x10, 0), (0, 0x8E, 0)])
        self.ev("0f:85")
        self.assertEqual(len(self.sent), 4)
        self.assertEqual(self.ev("0f:80:10:00:20:00"), ("other", ""))
        self.ev("0f:85")
        self.assertEqual(len(self.sent), 4)

    def test_says_that_a_menu_is_open(self):
        self.ev("04:8d:02")
        self.assertEqual(self.sent, [(0, 0x8E, 0)])

    def test_messages(self):
        for m, want in (("04:44:00", ("key", "ok")), ("04:44:0d", ("key", "back")),
                        ("04:44:7a", ("key", "0x7a")), ("04:90:00", ("power", "on")),
                        ("04:90:01", ("power", "standby")), ("54:90:01", None),
                        ("04", None), ("04:44", None), ("0f:36", ("standby", ""))):
            self.assertEqual(self.ev(m), want, m)


if __name__ == "__main__":
    unittest.main()
