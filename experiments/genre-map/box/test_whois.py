"""Who is meant, of several with the same name."""
import json, os, sys, unittest
sys.path.insert(1, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import whois


class Who(unittest.TestCase):
    def test_names(self):
        l = [json.dumps(x).encode() for x in ({"id": "1", "name": "The Torus", "aliases": []}, {"id": "2", "name": "X", "aliases": [{"name": "Torus"}, {"name": "x"}]}, {"id": "3", "name": "Other"})]
        self.assertEqual([x[:3] for x in whois.of(l, {"torus": "Torus", "x": "X"})], [("torus", "1", 1), ("torus", "2", 0), ("x", "2", 1)])

    def test_choice(self):
        f = lambda *l: [(k, m, first, "", "") for k, m, first in l]; c = whois.choose
        self.assertEqual(c(f(("a", "1", 1)), {}), {"a": "1"}); self.assertEqual(c(f(("a", "1", 0)), {}), {"a": "1"})
        self.assertEqual(c(f(("a", "1", 1), ("a", "2", 0)), {"2": 9999}), {"a": "1"})               # the first name counts
        self.assertEqual(c(f(("a", "1", 1), ("a", "2", 1)), {"1": 50, "2": 500}), {"a": "2"}); self.assertEqual(c(f(("a", "1", 1), ("a", "2", 1)), {"1": 51, "2": 500}), {})
        self.assertEqual(c(f(("a", "1", 1), ("a", "2", 1)), {}), {}); self.assertEqual(c(f(("a", "1", 1), ("a", "2", 1)), {"1": 9}), {}); self.assertEqual(c(f(("a", "1", 0), ("a", "2", 0)), {"1": 10}), {"a": "1"})

        self.assertEqual(c(f(("marathon", "us", 1), ("marathon", "nl", 1), ("kat", "pl", 1)), {"us": 999}), {"marathon": whois.HAND["marathon"]})      # looked at by hand


if __name__ == "__main__": unittest.main()
