"""Voyages: from one country to another, with artists you don't know.

The box charts the course through countries that touch, a little winding, and
takes a crew from crew.json (made on the PC by crew.py): artists who aren't on the
map, aren't liked and were never heard here. Those who belong to two countries
carry the crossing from one to the next.

An artist of a voyage has a town as long as they are on the route. Listened to,
they stay; skipped or taken off, they go."""
import heapq, json, logging, math, random, threading
import songs

STOPS = {45: 10, 90: 20, 180: 40}       # minutes -> songs
BANDS = ["known", "between", "deep"]
SKIP = 30                               # heard for less (s) is skipped
log = logging.getLogger("route")


class Voyages:
    def __init__(self, pick, crew=None, file=None, taste=None, rng=None):
        self.pick, self.file, self.taste, self.rng = pick, file, taste, rng or random.Random()
        self.lock, self.towns, self.ways, self.crew = threading.RLock(), {}, {}, {}
        try:
            if crew:
                with open(crew) as f:
                    d = json.load(f)
                self.ways, self.crew = d["ways"], d["crew"]
        except (OSError, ValueError, KeyError, TypeError) as e:
            log.warning("%s: %s", crew, e)
        self.at = {}                    # country -> those who belong there
        for k, a in self.crew.items():
            for g in a["g"]:
                self.at.setdefault(g, []).append(k)
        try:
            if file:
                with open(file) as f:
                    l = {str(i): {**t, "x": float(t["x"]), "y": float(t["y"]), "k": str(t["k"]), "a": str(t["a"]), "g": str(t["g"])} for i, t in json.load(f).items()}
                home = {t["k"] for i, t in pick.towns.items() if not i.startswith("f-")}
                for i, t in l.items():  # on the map since: a new map has them
                    if t["k"] not in home:
                        self.towns[i] = t
                        pick.settle(i, t)
        except FileNotFoundError:
            pass
        except (OSError, ValueError, AttributeError, KeyError, TypeError) as e:
            log.warning("%s can't be read: %s", file, e)

    def save(self):
        if self.file:
            songs.write(self.file, json.dumps(self.towns, ensure_ascii=False))

    # -- the course --

    def way(self, a, b, avoid=(), wild=.5):
        """Countries that touch, from a to b: rather those that are related,
        and by chance not always the same."""
        cost, heap, seen = {}, [(0.0, a, [a])], set()
        while heap:
            c, g, p = heapq.heappop(heap)
            if g == b:
                return p
            if g in seen:
                continue
            seen.add(g)
            for h, like in self.ways.get(g, {}).items():
                if h not in seen and (h not in avoid or h == b):
                    e = cost.setdefault(tuple(sorted((g, h))), (1 - .22 * math.log(max(like, .003))) * (1 + self.rng.random() * wild))
                    heapq.heappush(heap, (c + e, h, p + [h]))
        return None

    def heard(self):
        """country -> the share of its artists heard here"""
        n = {}
        with self.pick.lock:
            for t in self.pick.towns.values():
                if t.get("g") in self.ways and not t.get("gone"):
                    x = n.setdefault(t["g"], [0, 0])
                    x[0] += bool(self.pick.mem.get(t["k"], {}).get("at"))
                    x[1] += 1
        return {g: n[g][0] / n[g][1] if g in n else 0 for g in self.ways}

    def course(self, a, b, stops):
        """The way from a to b with a detour through a country rarely visited,
        if the songs are enough for that."""
        most = max(2, round(stops * .45))       # countries
        p = self.way(a, b) if a != b else None
        if p and (len(p) >= most or len(p) < 2):
            return self.way(a, b, wild=0) if len(p) > most else p
        heard, l = self.heard(), []
        for v in self.ways:
            if v in (a, b) or p and v in p:
                continue
            there = self.way(a, v, avoid=(b,))
            back = there and self.way(v, b, avoid=there[:-1] if a != b else there[1:-1])
            if back:
                q = there + back[1:]
                extra = len(q) - (len(p) if p else 3)
                if len(q) <= most + (a == b) and extra <= 2:
                    l.append(((1.05 - heard[v]) ** 3 / (1 + .6 * max(0, extra)), q))
        return self.any(l) or p or [a]

    def unknown(self, a, stops):
        """A destination you hardly know, not next door."""
        far, edge = {a: 0}, [a]
        for g in edge:
            for h in self.ways.get(g, {}):
                if h not in far:
                    far[h] = far[g] + 1
                    edge.append(h)
        heard, most = self.heard(), max(2, round(stops * .45) - 1)
        return self.any([((1.05 - heard[g]) ** 4, g) for g, d in far.items() if 2 <= d <= most]) or a

    def any(self, l):
        """One of [(weight, thing)], the heavier the likelier."""
        x = self.rng.random() * sum(w for w, _ in l)
        for w, t in l:
            x -= w
            if x <= 0:
                return t
        return l[-1][1] if l else None

    # -- the crew --

    def free(self, k):
        """Unknown here: no town on the map, not liked, never heard."""
        if self.pick.mem.get(k, {}).get("at") or k in self.pick.stars:
            return False
        return all(i in self.towns and self.towns[i].get("gone") for i in self.pick.by.get(k, []))

    def take(self, g, to, band, used):
        """Somebody of the country g; with to, who belongs to both."""
        l = [k for k in self.at.get(g, []) if k not in used and (not to or to in self.crew[k]["g"])]
        near = BANDS.index(band)
        for b in sorted(BANDS, key=lambda b: abs(BANDS.index(b) - near)):     # nobody left: the nearest in fame
            c = [k for k in l if self.crew[k]["b"] == b and self.free(k)]
            if c:
                k = self.any([(self.worth(k, g, to), k) for k in c])
                used.add(k)
                return k
        return None

    def worth(self, k, g, to):
        w = self.crew[k]["g"]
        sure = (min(w[g], w[to]) if to else w[g] ** 2 / sum(w.values())) ** 1.5
        near = (self.taste.near.get(k, (0, 0))[0] / self.taste.most) ** .5 if self.taste else 0
        return sure * (1 + .3 * near)           # your taste only tips the scales

    def home(self, g, n):
        """Discoveries on the map in the country g that were never heard here."""
        l = [i for i, t in self.pick.towns.items() if t.get("g") == g and i not in self.pick.new and not t.get("own") and not self.pick.liked(t) and not self.pick.mem.get(t["k"], {}).get("at")]
        l = list({self.pick.towns[i]["k"]: i for i in l}.values())
        return self.rng.sample(l, min(n, len(l)))

    def stop(self, k, g, to=None):
        if k in self.pick.towns:
            t = self.pick.towns[k]
            return {"id": k, "a": t["a"], "g": g, "to": to, "t": t["t"], "img": t["img"]}
        a = self.crew[k]
        s = self.songs(k, g)[0]
        return {"id": "v-" + k, "a": a["a"], "g": g, "to": to, "t": s["t"], "img": s["img"]}

    def songs(self, k, g):
        """Their songs, those of that country first."""
        l = [{"t": t, "uri": "spotify:track:" + u, "img": "https://coverartarchive.org/release/%s-250.jpg" % c if c else "", "g": x} for t, u, c, x in self.crew[k]["s"]]
        return [{x: s[x] for x in ("t", "uri", "img")} for s in sorted(l, key=lambda s: s["g"] != g)]

    def chart(self, a, b, minutes, band):
        """A voyage: {"path": countries, "stops": artists}. b None: the box
        chooses where to."""
        if a not in self.ways or b is not None and b not in self.ways or minutes not in STOPS or band not in BANDS:
            return None
        n = STOPS[minutes]
        path = self.course(a, b or self.unknown(a, n), n)
        with self.pick.lock:
            n, used, bridges = max(n, len(path)), set(), []
            for g, h in list(zip(path, path[1:]))[:max(0, n - len(path))]:
                bridges.append(self.take(g, h, band, used))
            left = n - sum(k is not None for k in bridges)
            many = [left // len(path)] * len(path)
            for j in ([0, len(path) - 1] + list(range(1, len(path) - 1)))[:left % len(path)]:
                many[j] += 1            # the ends first
            out = []
            core = [[k for k in (self.take(g, None, band, used) for _ in range(m)) if k] for g, m in zip(path, many)]
            for j, g in enumerate(path):    # nobody new left: from the map, but never heard
                if not core[j] and many[j]:
                    core[j] = self.home(g, min(2, many[j]))
            for _ in range(left - sum(map(len, core))):     # a country ran out: the others have more
                for j in sorted(range(len(path)), key=lambda j: len(core[j])):
                    k = self.take(path[j], None, band, used)
                    if k:
                        core[j].append(k)
                        break
            for j, g in enumerate(path):
                near = lambda k, j: self.crew[k]["g"].get(path[j], 0) if k in self.crew and 0 <= j < len(path) else 0
                lean = lambda k: near(k, j + 1) - near(k, j - 1)
                out += [self.stop(k, g) for k in sorted(core[j], key=lean)]    # who leans back first, who leans on last
                if j < len(bridges) and bridges[j]:
                    out.append(self.stop(bridges[j], g, path[j + 1]))
        return {"path": path, "stops": out}

    def others(self, slots, band, without):
        """Others for some places of a course: [(country, on the way to)].
        None for a place nobody is left for."""
        if band not in BANDS:
            return None
        with self.pick.lock:
            used, out = {str(i)[2:] for i in without}, []
            for g, to in slots:
                to = to if to in self.ways else None
                k = self.take(g, to, band, used) if g in self.ways else None
                out.append(self.stop(k, g, to) if k else None)
        return out

    # -- their towns --

    def land(self, i, wish):
        """An artist of a voyage is put on the route: give them a town where
        the page drew them. wish: {"g", "x", "y"}. True if there is one."""
        with self.lock:
            t = self.towns.get(i)
            if not t:
                k, g = i[2:], wish.get("g")
                try:
                    x, y = float(wish["x"]), float(wish["y"])
                except (KeyError, TypeError, ValueError):
                    return False
                if not i.startswith("v-") or k not in self.crew or g not in self.crew[k]["g"] or not (math.isfinite(x) and math.isfinite(y)) or self.pick.by.get(k):
                    return False
                l = self.songs(k, g)
                t = {"k": k, "a": self.crew[k]["a"], "g": g, "mb": self.crew[k]["mb"], **l[0], "liked": [], "more": l[1:], "voyage": True, "x": round(x, 1), "y": round(y, 1)}
            elif not t.get("gone"):
                return True
            self.towns[i] = t = {x: v for x, v in t.items() if x != "gone"}
            self.pick.settle(i, t)
            self.save()
            return True

    def listened(self, i, seconds, length):
        """How long a town's song was listened to before the next one came."""
        with self.lock:
            t = self.towns.get(i)
            if t and not t.get("stay") and (seconds >= SKIP or length and seconds > length * .6):
                t["stay"] = True
                self.save()

    def tidy(self, on):
        """Who isn't on the route any more and wasn't listened to has no town.
        on: the ids still on it, or playing."""
        with self.lock:
            l = [(i, t) for i, t in self.towns.items() if not t.get("gone") and not t.get("stay") and i not in on and t["k"] not in self.pick.stars]
            for i, t in l:
                self.towns[i] = t = {**t, "gone": True}
                self.pick.settle(i, t)
            if l:
                self.save()
