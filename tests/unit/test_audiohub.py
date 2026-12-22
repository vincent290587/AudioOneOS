"""audiohub: which source gets the output."""
import configparser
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

    def test_rates(self):
        self.assertEqual(H.snap_rate(191000), 192000)
        self.assertIsNone(H.snap_rate(60000))


if __name__ == "__main__":
    unittest.main()
