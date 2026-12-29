"""Busy sites are left alone, by the PC's collectors and by the box. Against a
made-up site here; the waiting is only written down."""
import json, os, sys, threading, unittest, unittest.mock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(1, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import collect_lib as c, living


class Site(BaseHTTPRequestHandler):
    def do_GET(self):
        s = self.server; s.asked += 1; s.now += 1; s.most = max(s.most, s.now); code, kind, body, more = s.say(s.asked); s.now -= 1
        if code == 0: self.close_connection = True; return          # the connection is cut
        self.send_response(code); self.send_header("Content-Type", kind); [self.send_header(*x) for x in more]; self.end_headers(); self.wfile.write(body)
    def log_message(self, *a): pass


FINE, PAGE, FULL = (200, "application/json", b"[1]", ()), (200, "text/html; charset=utf-8", b"<html>Verifying your browser", ()), (503, "application/json", b"{}", ())
SHED = (503, "application/json", b"{}", (("X-RateLimit-Who", "global"),))


class Calm(unittest.TestCase):
    def setUp(self):
        self.s = ThreadingHTTPServer(("127.0.0.1", 0), Site); self.s.asked = self.s.now = self.s.most = 0; self.u = "http://127.0.0.1:%d/brainz.org/x" % self.s.server_port
        threading.Thread(target=self.s.serve_forever, daemon=True).start(); self.addCleanup(self.s.server_close); self.addCleanup(self.s.shutdown)
        self.t, self.slept = 1000.0, []; c._sites.clear(); c._last[0] = living.Web.last = -9.0
        def sleep(s): self.t += s; self.slept.append(round(s, 1))
        for m in (c.time, living.time):
            for n, f in (("sleep", sleep), ("monotonic", lambda: self.t)):
                p = unittest.mock.patch.object(m, n, f); p.start(); self.addCleanup(p.stop)
        p = unittest.mock.patch("builtins.print"); p.start(); self.addCleanup(p.stop)

    def rests(self): return [s for s in self.slept if s >= 5]

    def test_busy_then_the_same_question_again(self):
        for bad in (PAGE, FULL, (429, "text/html", b"", ()), (0, "", b"", ())):
            c._sites.clear(); self.slept.clear(); self.s.asked = 0; self.s.say = lambda n: bad if n <= 3 else FINE; self.assertEqual(c.fetch(self.u), b"[1]"); self.assertEqual((self.s.asked, self.rests()), (4, [5, 10, 30]))

    def test_it_says_how_long(self):
        self.s.say = lambda n: (429, "text/html", b"", (("Retry-After", "700"),)) if n == 1 else FINE; c.fetch(self.u); self.assertEqual(self.rests(), [700])

    def test_one_that_slips_through_doesnt_end_the_patience(self):
        self.s.say = lambda n: FINE if n % 3 == 0 else PAGE
        for _ in range(3): c.fetch(self.u)
        self.assertEqual(self.rests(), c.PAUSES[:6]); self.s.say = lambda n: FINE; [c.fetch(self.u) for _ in range(30)]; self.slept.clear(); self.s.asked = 0; self.s.say = lambda n: PAGE if n == 1 else FINE; c.fetch(self.u); self.assertEqual(self.rests(), [5])

    def test_enough_for_today(self):
        self.s.say = lambda n: PAGE; self.assertRaises(c.Later, c.fetch, self.u); n = self.s.asked; self.assertEqual(n, len(c.PAUSES) + 1); self.assertIsNone(c.get(self.u)); self.assertRaises(c.Later, c.fetch, self.u); self.assertEqual(self.s.asked, n)

    def test_turned_away_by_chance_is_no_reason_to_rest(self):
        self.s.say = lambda n: SHED if n <= 3 else FINE; self.assertEqual(c.fetch(self.u), b"[1]"); self.assertEqual(c._sites["127.0.0.1"]["busy"], 0)

    def test_not_there_or_not_allowed(self):
        self.s.say = lambda n: (404, "text/html", b"", ()); self.assertIsNone(c.fetch(self.u)); self.s.say = lambda n: (401, "application/json", b"", ()); self.assertRaises(c.urllib.error.HTTPError, c.fetch, self.u); self.assertEqual(self.s.asked, 2)

    def test_threads_ask_one_at_a_time_and_slowly(self):
        self.s.say = lambda n: FINE; l = [threading.Thread(target=lambda: [c.fetch(self.u) for _ in range(4)]) for _ in range(3)]; [x.start() for x in l]; [x.join() for x in l]
        self.assertEqual((self.s.asked, self.s.most), (12, 1)); self.assertGreaterEqual(self.t - 1000, 11 * 1.1 - .01)

    def test_the_box_leaves_them_alone(self):
        w = living.Web(); self.s.say = lambda n: PAGE; self.assertRaises(ValueError, w.ask, self.u); [self.assertRaises(OSError, w.ask, self.u) for _ in range(5)]; self.assertEqual(self.s.asked, 1)
        self.t += 1801; self.assertRaises(ValueError, w.ask, self.u); self.t += 1801; self.assertRaises(OSError, w.ask, self.u); self.assertEqual(self.s.asked, 2); self.t += 1801; self.s.say = lambda n: FINE; self.assertEqual(w.ask(self.u), [1]); self.assertEqual(w.busy, 0)

    def test_the_box_and_a_moments_busyness(self):
        w = living.Web(); self.s.say = lambda n: FULL if n < 3 else FINE; self.assertEqual(w.ask(self.u), [1]); self.assertEqual(w.rest, 0)


if __name__ == "__main__": unittest.main()
