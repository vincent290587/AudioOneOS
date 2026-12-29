"""Whole evenings, simulated: a Spotify with its quirks, on the box or on a
laptop, and a listener who draws, clears, commits, skips and pauses at
random. Rules that must always hold:

  - nothing plays that wasn't committed, and nothing committed plays twice;
  - committed songs reach Spotify's queue in their order, none lost;
  - what the page shows as queued is what Spotify has, but for a moment;
  - all that also when the power goes in the middle of a commit;
  - an artist's song never comes twice in a row;
  - an artist of a voyage has a town while on the route, and after it only if
    listened to.

    python3 test_evenings.py [EVENINGS] [FIRST SEED]"""
import json, os, random, sys, tempfile, unittest, zlib
import route, songs as packs, voyage
from test_route import here
from test_voyage import crew

ARTISTS = 24


class Off(BaseException):
    """The power goes, or the service crashes."""


class World:
    """Spotify's client, on a clock of its own."""

    def __init__(self, g):
        self.g, self.t, self.q, self.meta, self.down, self.log = g, 0.0, [], {}, 0.0, []
        self.cur, self.pos, self.on, self.lag, self.n = None, 0.0, True, 0.0, 0
        self.active, self.asked = g.random() < .5, []     # asked: every song it took
        self.last, self.quiet = {}, 0.0     # quiet: no searches until then
        self.seen = {}      # when an added song shows in the queue
        self.begin(self.context())

    def context(self):
        self.n += 1; u = "ctx%d" % self.n; self.meta[u] = ("Context %d" % self.n, "Radio Host", self.g.uniform(20, 300)); return u

    def track(self, t, a):
        u = "u:%s:%s" % (a, t)
        if u not in self.meta: self.meta[u] = (t, a, self.g.choice([12, 45, 150, 240, 400]) + self.g.random())
        return u

    def begin(self, u):
        self.cur, self.pos, self.lag, self.short, self.playlist = u, 0.0, self.g.choice([0, 0, 1.5, 3.5]), self.t + self.g.choice([0, 2, 3]), self.g.random() < .9; self.log.append([u, self.t, 0.0, False])

    def tick(self, dt=1.0):
        self.t += dt
        if self.t < self.down + 3: self.log[-1][3] = True       # nobody could see it
        if self.on:
            self.lag -= dt
            if self.lag <= 0: self.pos += dt; self.log[-1][2] += dt
            if self.pos >= self.meta[self.cur][2]:
                self.ended = self.cur; self.begin(self.q.pop(0) if self.q else self.context()); self.again = self.cur == self.ended; return True

    # what route.py uses
    def now(self):
        if self.t < self.down: return self.last             # its last words
        t, a, d = self.meta[self.cur]
        if zlib.crc32(self.cur.encode()) % 11 == 0 and self.cur[0] == "u": t = t + " - 2011 Remaster"
        self.last = {"active": self.active, "status": "playing" if self.on and self.lag <= 0 else "buffering" if self.on else "paused", "uri": self.cur, "title": t, "artist": a, "position": self.pos, "duration": d}
        return dict(self.last)

    def queued(self):
        if self.t < self.down: return None
        l = [u for u in self.q if self.seen.get(u, 0) <= self.t]; n = 10 if self.t < self.short else 80       # ten just after a song change
        q = route.Seen("%s - %s" % self.meta[u][:2] for u in l[:n]); q.whole = len(l) < n and self.playlist; return q

    def ctl(self, *a):
        if self.t < self.down: return None
        if self.g.random() < .01: self.down = self.t + self.g.choice([2, 20, 90]); return None
        self.tick(.16); mute = self.g.random() < .01        # it did as told, but the answer is lost
        if a[0] == "add-to-queue": self.q.append(a[1]); self.asked.append(a[1]); self.seen[a[1]] = self.t + self.g.uniform(0, 5)
        elif a[0] == "activate": self.active = True
        elif a[0] == "next": self.begin(self.q.pop(0) if self.q else self.context()); self.on = True
        elif a[0] == "pause": self.on = False
        elif a == ("play",): self.on = True
        elif a[0] == "play": self.begin(a[1]); self.on = True; self.asked.append(a[1])
        if a[0] in ("add-to-queue", "play") and self.g.random() < .004: raise Off
        return None if mute else ""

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


class Voyages(voyage.Voyages):
    """With songs of this world."""
    def songs(self, k, g): return [{**s, "uri": self.world.track(s["t"], self.crew[k]["a"])} for s in super().songs(k, g)]


def distinct(d):
    """Names that don't begin alike: a song is known by how artist and title begin."""
    word = lambda n: "".join(chr(97 + zlib.crc32((n + str(k)).encode()) % 26) for k in range(9))
    return {"ways": d["ways"], "crew": {word(a["a"]): {**a, "a": word(a["a"]), "s": [["%s song %d" % (word(a["a"] + str(n)), n), *x[1:]] for n, x in enumerate(a["s"])]} for a in d["crew"].values()}}


CREW = distinct(crew())


def evening(seed, hours=6):
    g = random.Random(seed); w = World(g); T = {}
    for n in range(ARTISTS):
        a = "Artist %c" % (65 + n); like = [{"t": "Liked %d of %s" % (k, a), "uri": w.track("Liked %d of %s" % (k, a), a), "img": ""} for k in range(n % 4)]
        T["t%d" % n] = {"k": packs.key(a), "a": a, "t": "Map song of " + a, "uri": w.track("Map song of " + a, a) if n % 3 else "", "img": "", "liked": like}
    route.time = type("Tm", (), {"strftime": staticmethod(lambda *a: ""), "gmtime": staticmethod(lambda *a: 0), "sleep": staticmethod(lambda s: w.tick(s)), "monotonic": lambda *_: w.t, "time": lambda *_: w.t}); packs.time = route.time
    p = packs.Songs(w, T, rng=random.Random(seed + 1)); f = tempfile.mktemp(".json", dir="/dev/shm" if os.path.isdir("/dev/shm") else None); vf = tempfile.mktemp(".json", dir=os.path.dirname(f)); cf = vf + ".crew"
    with open(cf, "w") as h: json.dump(CREW, h)
    v = Voyages(p, cf, vf, None, random.Random(seed + 2)); v.world = w
    def anew():         # the service starts again
        q = here(route.Route(w, p, f)); q.voyages = v; return q
    r = anew(); wrong, ready, count, since = [], 0.0, 0, 0
    page = lambda: [{"id": s["id"], **({"g": v.towns[s["id"]]["g"], "x": 1, "y": 2} if s["id"] in v.towns else {})} for s in r.state()["route"]]
    voyage_ends = sorted(v.ways); count_v = [0]
    while w.t < hours * 3600:
        count += bool(w.tick())
        if getattr(w, "again", False): ready, w.again = w.t, False      # by hand, and then from the queue: a moment to notice
        if g.random() < .3: r.look()        # often still busy when the button is pressed
        r.once(); on = {s["id"] for s in r.queue + r.songs} | {r.playing.get("id")}
        for i, t in v.towns.items():
            if bool(t.get("gone")) == (i in on or bool(t.get("stay"))) and i not in {(r.last or [0])[0]}: wrong.append("%d s: town %s %s" % (w.t, i, t)); break
        x = g.random(); rev = r.state()["rev"]
        if x < .004:
            r.replace(page() + [{"id": i} for i in g.sample(sorted(T), g.randint(1, 7))], rev)
            if g.random() < .3:
                at = len(w.asked)
                try: r.commit()
                except Off: r, since = anew(), at
                ready = w.t
        elif r.unsure and x < .006: pass        # just after a crash it doesn't know yet what arrived
        elif x < .0048: r.replace([], rev)
        elif x < .006: l = page(); l and l.pop(g.randrange(len(l))); r.replace(l, rev)
        elif x < .009:                          # commit
            go = [s for s in r.songs if s["state"] != "missing"]; n, broken = len(w.asked), set(r.unsure)
            try: r.commit()
            except Off: r, since, ready = anew(), n, w.t; continue
            took = w.asked[n:]; ready = w.t; went = [s["uri"] for s in go if s["state"] == "queued" and not (s["id"] in broken and s["uri"] in w.asked[since:n])]     # not those from before a crash
            if took != went and w.t > w.down + 20: wrong.append("%d s: went %s, shown %s" % (w.t, took, went))
            if len(set(took)) < len(took): wrong.append("%d s: twice" % w.t)
            if any(s.get("go") for s in r.songs): wrong.append("%d s: left marked" % w.t)
            if r.busy: wrong.append("still busy")
        elif x < .0095: w.on = False
        elif x < .01: w.down = w.t + g.choice([5, 60, 200]); ready = w.down
        elif x < .0105: w.begin(w.q.pop(0) if w.q else w.context()); w.on = True; ready = w.t       # Next in Spotify's own app
        elif x < .0108: w.q.append(w.context())     # a song queued there
        elif x < .0110: w.q.clear(); ready = w.t    # cleared there
        elif x < .0111 and len(w.q) > 1: u = g.choice(w.q); w.asked.append(u); w.begin(u); w.on = w.log[-1][3] = True; ready = w.t      # one of them started by hand
        elif x < .0118 and len(r.songs) + len(r.queue) < 45:       # a voyage. Not beyond the 80 songs its client shows: DESIGN.md, known limits
            q = g.sample(voyage_ends, 2); c = v.chart(q[0], q[1], 45, "between"); count_v[0] += 1
            r.replace(page() + [{"id": s["id"], "g": s["g"], "x": 5, "y": 6} for s in c["stops"]], rev)
        elif x < .0119: w.active = not w.active     # over to another device
        if not w.on and g.random() < .02: w.on = True
        if w.t > max(ready, w.down) + (75 if w.playlist else 120):
            a, b = [s["uri"] for s in r.queue], [u for u in w.q if u[0] == "u"]
            if a != b: wrong.append("%d s: shows %s, Spotify has %s" % (w.t, a, b)); break
        if len(r.songs) > 200 or len(r.queue) > 200: wrong.append("grows"); break
    for x in (f, vf, cf):
        if os.path.exists(x): os.remove(x)
    w.voyages = count_v[0]; w.stayed = sum(bool(t.get("stay")) for t in v.towns.values())
    began = [u for u, *_ in w.log if u[0] == "u"]
    for u in set(began):
        if began.count(u) > w.asked.count(u): wrong.append("%s played %d times, asked for %d" % (u, began.count(u), w.asked.count(u)))
    # back too soon: the same song twice while the artist's pack had others
    heard = {}
    for u, at, sec, blind in w.log:
        if u[0] != "u": continue
        t, a, _ = w.meta[u]; l = heard.setdefault(a, [])
        if sec < 9 or blind:                    # skipped at once, or unseen: another song all the same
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
