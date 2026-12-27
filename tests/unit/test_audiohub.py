"""audiohub: which source gets the output."""
import configparser
import os
import subprocess
import tempfile
import unittest

import common

H = common.load("audiohub")
H.log.disabled = True


class HubTest(unittest.TestCase):
    def setUp(self):
        conf = configparser.ConfigParser()
        conf.read(common.path("audiohub", "audiohub.conf"))
        for s in conf.sections():       # no real sockets on the PC
            conf.remove_option(s, "metadata_port")
        H.Gpio = lambda: type("G", (), {"output": lambda *a: None, "input": lambda *a: None})()
        self.hub = H.Hub(conf)
        self.src = {s.name: s for s in self.hub.sources}

    def on(self, name, t, rate=44100):
        self.hub.now = t
        self.src[name].set_active(True, rate)

    def picked(self):
        s = self.hub.pick()
        return s and s.name

    def test_every_configured_source_exists(self):
        self.assertEqual(list(self.src), ["spdif", "h1", "bt", "airplay", "spotify", "upnp"])

    def test_only_airplays_loopback_is_not_steered(self):
        """Steered, AirPlay drops samples; Spotify was exact for hours with it."""
        self.assertEqual({n: s.sync or self.hub.sync for n, s in self.src.items() if s.type == "loopback"},
                         {"airplay": "0", "spotify": "5"})

    def test_nothing_playing(self):
        self.assertIsNone(self.picked())

    def test_the_newest_source_wins(self):
        self.on("spdif", 1)
        self.on("upnp", 2)
        self.assertEqual(self.picked(), "upnp")
        self.on("airplay", 3)
        self.assertEqual(self.picked(), "airplay")

    def test_priority_breaks_a_tie(self):
        self.on("upnp", 1)
        self.on("airplay", 1)
        self.assertEqual(self.picked(), "airplay")

    def test_falls_back_after_the_allowed_misses(self):
        self.on("upnp", 1)
        self.on("airplay", 2)
        for _ in range(self.hub.misses - 1):
            self.src["airplay"].set_active(False)
        self.assertEqual(self.picked(), "airplay")
        self.src["airplay"].set_active(False)
        self.assertEqual(self.picked(), "upnp")

    def test_h1_is_hidden_behind_its_spdif_carrier(self):
        self.on("h1", 1)
        self.assertEqual(self.picked(), "h1")
        self.src["spdif"].carrier = True
        self.assertIsNone(self.picked())
        self.assertTrue(self.hub.idle_bypass())

    def test_a_paused_spotify_does_not_take_over_from_a_paused_track(self):
        """Spotify keeps its line running for 2 minutes after a pause."""
        sp, up = self.src["spotify"], self.src["upnp"]
        f = tempfile.NamedTemporaryFile("w+")
        self.addCleanup(f.close)
        sp.playing_file = f.name
        sp.card = lambda: 0
        self.addCleanup(setattr, H, "substream_state", H.substream_state)
        H.substream_state = lambda *a: ("RUNNING", 0, 44100)

        def says(playing):
            f.seek(0)
            f.truncate()
            f.write('{"playing": %s}' % playing)
            f.flush()
        says("true")
        self.hub.now = 1
        sp.check(True)
        self.on("upnp", 2)              # a track takes over: Spotify is paused
        says("false")
        for _ in range(self.hub.misses):
            sp.check(False)
        for _ in range(self.hub.misses):
            up.set_active(False)        # the track is paused
        self.assertIsNone(self.picked())
        self.on("upnp", 10)
        says("true")                    # play in the Spotify app
        self.hub.now = 11
        sp.check(False)
        self.assertEqual(self.picked(), "spotify")
        says("false")                   # paused while it has the output
        for _ in range(9):
            sp.check(True)
        self.assertTrue(sp.active)

    def test_rates(self):
        self.assertEqual(H.snap_rate(191000), 192000)
        self.assertIsNone(H.snap_rate(60000))


class Lm75Test(unittest.TestCase):
    """audiohub.init has the kernel look for the sensor once the PL is there."""

    def wake(self, device=True, driver=False):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(d + "/bus/i2c/drivers/lm75")
            if device:
                os.makedirs(d + "/bus/i2c/devices/0-0049" + ("/driver" if driver else ""))
            with open(common.path("audiohub", "audiohub.init")) as f:
                text = f.read()
            body = text[text.index("wake_lm75() {"):text.index('case "$1" in')]
            subprocess.run(["sh", "-c", body + "wake_lm75"], env={**os.environ, "SYS": d}, check=True)
            try:
                with open(d + "/bus/i2c/drivers/lm75/bind") as f:
                    return f.read()
            except FileNotFoundError:
                return None

    def test_only_a_sensor_without_its_driver(self):
        self.assertEqual(self.wake(), "0-0049\n")
        self.assertIsNone(self.wake(driver=True))
        self.assertIsNone(self.wake(device=False))


if __name__ == "__main__":
    unittest.main()
