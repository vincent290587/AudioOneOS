"""Whole evenings, simulated: a Spotify with its quirks and a listener who
draws, clears, skips and pauses at random. Rules that must always hold:

  - a song at its natural end is followed by the route's next one;
  - the route plays in its order;
  - a song taken off the route is never heard for more than a few seconds;
  - an artist's song never comes twice in a row.

    python3 test_evenings.py [EVENINGS] [FIRST SEED]"""
import random, sys, unittest, zlib
import route, songs as packs

ARTISTS = 24


class World:
    """Spotify's client, on a clock of its own."""

    def __init__(self, g):
        self.g, self.t, self.q, self.meta, self.down, self.log = g, 0.0, [], {}, 0.0, []
        self.cur, self.pos, self.on, self.lag, self.n = None, 0.0, True, 0.0, 0
        self.last, self.quiet = {}, 0.0     # quiet: no searches until then
        self.begin(self.context())

    def context(self):
        self.n += 1; u = "ctx%d" % self.n; self.meta[u] = ("Context %d" % self.n, "Radio Host", self.g.uniform(20, 300)); return u

    def track(self, t, a):
        u = "u:%s:%s" % (a, t)
        if u not in self.meta: self.meta[u] = (t, a, self.g.choice([12, 45, 150, 240, 400]) + self.g.random())
        return u

    def begin(self, u):
        self.cur, self.pos, self.lag = u, 0.0, self.g.choice([0, 0, 1.5, 3.5]); self.log.append([u, self.t, 0.0, False])

    def tick(self, dt=1.0):
        self.t += dt
        if self.t < self.down + 3: self.log[-1][3] = True       # nobody could see it
        if self.on:
            self.lag -= dt
            if self.lag <= 0: self.pos += dt; self.log[-1][2] += dt
            if self.pos >= self.meta[self.cur][2]:
                self.ended = self.cur; self.begin(self.q.pop(0) if self.q else self.context()); return True

    # what route.py uses
    def now(self):
        if self.t < self.down: return self.last             # its last words
        t, a, d = self.meta[self.cur]
        if zlib.crc32(self.cur.encode()) % 11 == 0 and self.cur[0] == "u": t = t + " - 2011 Remaster"
        self.last = {"active": True, "status": "playing" if self.on and self.lag <= 0 else "buffering" if self.on else "paused", "uri": self.cur, "title": t, "artist": a, "position": self.pos, "duration": d}
        return dict(self.last)

    def queued(self): return None if self.t < self.down else ["%s - %s" % self.meta[u][:2] for u in self.q]

    def ctl(self, *a):
        if self.t < self.down: return None
        if a[0] == "add-to-queue": self.q.append(a[1])
        elif a[0] == "next": self.begin(self.q.pop(0) if self.q else self.context()); self.on = True
        elif a[0] == "pause": self.on = False
        elif a == ("play",): self.on = True
        elif a[0] == "play": self.begin(a[1]); self.on = True
        return ""

    def search(self):
        if self.t < self.quiet: raise AssertionError("searched though told to wait")
        if self.g.random() < .004: self.quiet = self.t + self.g.choice([60, 3600, 9000]); raise route.Busy("quota")

    def find(self, s, artist):
        self.search()
        if self.g.random() < .05: raise OSError("away")
        return None if zlib.crc32(s["t"].encode()) % 9 == 0 else self.track(s["t"], artist)

    def songs_of(self, t):
        self.search()
        if self.g.random() < .05: raise OSError("away")
        return [{"t": "%s extra %d" % (t["a"], n), "uri": self.track("%s extra %d" % (t["a"], n), t["a"]), "img": ""} for n in range(4)]


def evening(seed, hours=6):
    g = random.Random(seed); w = World(g); T = {}
    for n in range(ARTISTS):
        a = "Artist %c" % (65 + n); like = [{"t": "Liked %d of %s" % (k, a), "uri": w.track("Liked %d of %s" % (k, a), a), "img": ""} for k in range(n % 4)]
        T["t%d" % n] = {"k": packs.key(a), "a": a, "t": "Map song of " + a, "uri": w.track("Map song of " + a, a) if n % 3 else "", "img": "", "liked": like}
    route.time = type("Tm", (), {"strftime": staticmethod(lambda *a: ""), "gmtime": staticmethod(lambda *a: 0), "sleep": staticmethod(lambda s: None), "monotonic": lambda *_: w.t, "time": lambda *_: w.t}); packs.time = route.time
    p = packs.Songs(w, T, rng=random.Random(seed + 1)); r = route.Route(w, p); wrong, removed, plays, ready = [], {}, {}, 0.0
    page = lambda: [{"id": s["id"]} for s in r.state()["route"]]
    count = 0; expect = None; skipped = set()
    while w.t < hours * 3600:
        before = [s for s in r.songs if s["state"] in ("found", "handed")]; first = r.ready(); foreign = [u for u in w.q if u.startswith("ctx")]
        steady = w.t - ready > 40 and w.t > w.down + 40 and first and not foreign
        ended = w.tick()
        if ended:
            count += 1
            if steady and w.meta[w.ended][2] > 40 and w.cur != first["uri"] and first["uri"] and not r.dropped and w.cur not in {x["uri"] for x in r.dropped}:
                wrong.append("%d s: %s after %s, wanted %s" % (w.t, w.meta[w.cur][0], w.meta[w.ended][0], first["t"]))
        for _ in range(3): r.look()
        r.once()
        x = g.random(); rev = r.state()["rev"]
        if x < .004: l = page(); r.replace(l + [{"id": i} for i in g.sample(sorted(T), g.randint(1, 7))], rev); ready = w.t
        elif x < .0048: r.replace([], rev); ready = w.t
        elif x < .006: l = page(); l and l.pop(g.randrange(len(l))); r.replace(l, rev); ready = w.t
        elif x < .007: r.next(); ready = w.t
        elif x < .0075: w.ctl("pause"); ready = w.t
        elif x < .008: w.down = w.t + g.choice([5, 60, 200])
        elif x < .0085: w.ctl("next"); ready = w.t                # in Spotify's own app
        elif x < .0088: w.q.append(w.context()); ready = w.t       # a song queued there
        if not w.on and g.random() < .02: w.on = True; ready = w.t     # in Spotify's app: near a song's end there is no time to hand over
        on = {s["uri"] for s in r.songs}
        for d in r.dropped: removed.setdefault(d["uri"], w.t)
        for u in list(removed):
            if u in on: del removed[u]
        if w.cur in removed and w.log[-1][1] >= removed[w.cur] and w.log[-1][2] > 8 and w.t > w.down + 8 and (w.cur, w.log[-1][1]) not in skipped:
            skipped.add((w.cur, w.log[-1][1])); wrong.append("%d s: %s was taken off, yet plays" % (w.t, w.meta[w.cur][0]))
        if len(r.songs) > 200 or len(r.dropped) > 20: wrong.append("grows"); break
    # back too soon: the same song twice while the artist's pack had others
    heard = {}
    for u, at, sec, blind in w.log:
        if u[0] != "u": continue
        t, a, _ = w.meta[u]; l = heard.setdefault(a, [])
        if sec < 9 or blind:                # skipped at once, or unseen: another song all the same
            l.append(("", at, sec)); continue
        if l and l[-1][0] == t: wrong.append("%s twice in a row (%d s: %d s, %d s: %d s)" % (t, *l[-1][1:], at, sec))
        l.append((t, at, sec))
    return wrong, count, w


class Evenings(unittest.TestCase):
    def test_evenings(self):
        songs = 0
        for seed in range(EVENINGS):
            wrong, n, _ = evening(FIRST + seed); songs += n
            self.assertEqual(wrong, [], "evening %d" % (FIRST + seed))
        print(EVENINGS, "evenings,", songs, "songs")


EVENINGS, FIRST = 12, 1
if __name__ == "__main__":
    if len(sys.argv) > 1: EVENINGS = int(sys.argv[1])
    if len(sys.argv) > 2: FIRST = int(sys.argv[2])
    bad = n = 0
    for s in range(FIRST, FIRST + EVENINGS):
        wrong, c, _ = evening(s); n += c; bad += bool(wrong)
        if wrong: print("evening", s, ":", len(wrong), wrong[:3])
    print(EVENINGS, "evenings,", n, "songs,", bad, "with faults")
