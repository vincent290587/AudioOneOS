#!/usr/bin/env python3
"""The music map with the real Spotify: staging, commits, what goes wrong.

    tests/board/map-check.py [--host IP] [--long N] [PART...]

It may do 15 searches on Spotify (--searches): the account has only so many a day.
Plays on the box and fills its account's queue, which only the Spotify app can
clear: the test skips what it added. Changes what the map remembers as heard;
keep ~/genre-map/*.json aside first. Never stars anything. Parts: see the end."""
import argparse, atexit, json, random, subprocess, sys, time, urllib.request

ap = argparse.ArgumentParser()
ap.add_argument("--host", default="192.168.1.33")
ap.add_argument("--towns", default=__file__.rsplit("/tests/", 1)[0] + "/experiments/genre-map/towns.json")
ap.add_argument("--long", type=int, default=85)
ap.add_argument("--seed", type=int, default=int(time.time()))
ap.add_argument("--port", type=int, default=8099, help="another service than the installed one")
ap.add_argument("--after", type=float, default=.9, help="seconds into the commit before something is killed")
ap.add_argument("--searches", type=int, default=15)
ap.add_argument("part", nargs="*")
A = ap.parse_args()
SSH = ["ssh", "-o", "BatchMode=yes", "-o", "HostKeyAlias=192.168.1.47", "-o", "ControlMaster=auto", "-o", "ControlPath=/tmp/map-check-%C", "-o", "ControlPersist=60", "petalinux@" + A.host]
T, rng = json.load(open(A.towns)), random.Random(A.seed)
faults, used = [], set()


def ssh(c): return subprocess.run(SSH + [c], capture_output=True, text=True, timeout=60).stdout


def ask(port, path, body=None):
    for n in range(8):
        try:
            r = urllib.request.Request(f"http://{A.host}:{port}{path}", None if body is None else json.dumps(body).encode(), {"Content-Type": "application/json"})
            with urllib.request.urlopen(r, timeout=15) as f: return json.load(f)
        except OSError:
            if n == 7: raise
            time.sleep(2)


state = lambda: ask(A.port, "/api/state")
lined = lambda s=None: [r["id"] for r in (s or state())["queue"]]
staged = lambda s=None: [r["id"] for r in (s or state())["route"]]
now = lambda: state()["playing"]
commit = lambda ids=None: ask(A.port, "/api/commit", {} if ids is None else {"ids": ids})
ctl = lambda *a: ssh("soloist-ctl " + " ".join(a))
plain = lambda x: "".join(c for c in x.lower() if c.isalnum())


def real():
    """Spotify's own queue, as its client tells it."""
    return [l.split("[queue]", 1)[1].strip() for l in ctl("queue", "250").splitlines() if "[queue]" in l]


def until(f, s=20, step=.4):
    t = time.time()
    while time.time() - t < s:
        if f(): return round(time.time() - t, 1)
        time.sleep(step)
    return None


def say(ok, text, more=""):
    print(time.strftime("%H:%M:%S"), "PASS " if ok else "FAULT", text, "" if ok and not more else more, flush=True)
    if not ok: faults.append(text)
    return ok


def pick(n, known=True, own=True):
    """Towns not used yet; known: Spotify's address is on the box."""
    main = {t["k"] for i, t in T.items() if i[0] == "s"}        # listed twice: the page only has the other
    l = [i for i, t in T.items() if not (i.startswith("m-") and t["k"] in main) and i not in used and (bool(t.get("uri")) == known) and i.startswith("m-" if own and known else "f-" if not known else "s")]
    s = state(); there = set(lined(s) + staged(s)); l = rng.sample([i for i in l if i not in there], n); used.update(l); return l


def stage(ids): s = state(); return ask(A.port, "/api/route", {"rev": s["rev"], "songs": [{"id": i} for i in staged(s) + ids]})
def clear(): ask(A.port, "/api/route", {"songs": []})
def settled(s=60): return until(lambda: not state()["busy"], s)


def agree(what, s=12):
    """What the map shows as queued is at the end of Spotify's queue, in order."""
    def f():
        s, q = state(), [plain(x) for x in real()]
        l = [plain(r["t"])[:10] for r in s["queue"]]
        if len(q) >= 60: l = l[:max(0, len(l) - (sum(1 for _ in l) - len(q)))] if len(l) > len(q) else l
        i = 0
        for x in q:
            if i < len(l) and l[i] in x: i += 1
        return i == len(l)
    t = until(f, s, 1)
    return say(t is not None, what + ": the map and Spotify's queue agree", "" if t is not None else f"map {[r['t'] for r in state()['queue']]} spotify {real()}")


def up():
    try: urllib.request.urlopen(f"http://{A.host}:{A.port}/api/state", timeout=5).close(); return True
    except OSError: return False


def counted(titles, q):
    """How often each song is in Spotify's queue; one Spotify doesn't accept
    counts if the map gave it another, or shows it grey."""
    s = state(); other = {r["id"] for r in s["route"] + s["queue"] if r["t"] != titles.get(r["id"])}
    return {t: sum(plain(t)[:10] in x for x in q) or int(i in other) for i, t in titles.items()}


def wire(): return {k: v for k, v in ask(80, "/api/status")["monitor"]["integrity"].items() if k in ("breaks", "gaps", "clicks", "parity")}
def skip_to(i, most=100):
    for _ in range(most):
        if now().get("id") == i: return True
        n = now().get("uri"); ctl("next"); until(lambda: now().get("uri") != n, 10, .3)
    return now().get("id") == i


def restart_keeps():
    a = pick(3); stage(a); until(lambda: all(r["state"] != "new" for r in state()["route"])); s = state(); ssh("touch ~/genre-map/site/towns.json"); time.sleep(6)
    n = state(); say(staged(n) == staged(s) and lined(n) == lined(s) and [r["t"] for r in n["route"]] == [r["t"] for r in s["route"]], "a new map: staged and queued songs stay"); clear()


def starts_here():
    """Paused on another device: the box takes over; pressed at once."""
    before, q = lined(), real(); a = pick(3); t = time.time(); stage(a); r = commit(a)
    say(r["busy"], "pressed right after drawing: accepted", f"{time.time() - t:.1f} s"); s = settled(); say(s is not None and lined()[-3:] == a and not set(a) & set(staged()), "three songs queued", f"after {time.time() - t:.1f} s")
    say(until(lambda: now()["active"] and now()["status"] == "playing") is not None, "the box plays"); agree("after the commit"); say(len(real()) == len(q) + 3 - (not q and not before), "what was queued before is still there", f"{len(q)} before, {len(real())} now")
    global MINE; MINE = a


def follows():
    a = MINE; say(skip_to(a[0]), "skipping: the map follows", now()["title"] or ""); say(lined() == a[1:], "the line gets shorter", str(lined()))
    w = wire(); d = now()["duration"]; ctl("seek", str(int(d * 1000 - 9000))); t = until(lambda: now().get("id") == a[1], 30); say(t is not None, "a song's natural end: the next of the route", f"{t} s"); time.sleep(3); x = wire(); say(x["parity"] == w["parity"], "no errors on the wire", f"{w} -> {x}"); agree("after a natural end")


def tail():
    k, u = pick(2), pick(3, known=False); a = [k[0], u[0], u[1], k[1], u[2]]; old = lined(); t = time.time(); stage(a); commit(a); s = settled(90); got = lined()[len(old):]; miss = [r["id"] for r in state()["route"] if r["state"] == "missing"]
    say(s is not None and lined()[:len(old)] == old and got == [i for i in a if i not in miss], "unknown island songs go in the order of the route, at the tail", f"after {time.time() - t:.1f} s; not on Spotify: {len(miss)}"); agree("tail"); clear()


def at_the_end_of_a_song():
    ctl("play"); a = pick(2); stage(a); until(lambda: all(r["state"] == "found" for r in state()["route"])); first = lined()[:1]; d = now()["duration"]; ctl("seek", str(int(d * 1000 - 2500))); commit(a); settled(); time.sleep(6)
    say(now().get("id") in first + a[:1], "committed while a song ends", now()["title"]); agree("then")


def twice():
    a = pick(3); stage(a); n = len(real()); body = json.dumps({"ids": a})
    ps = [subprocess.Popen(["curl", "-s", "-o", "/dev/null", "-XPOST", "-H", "Content-Type: application/json", "-d", body, f"http://{A.host}:{A.port}/api/commit"]) for _ in range(5)]
    [p.wait() for p in ps]; settled(); stage(a); time.sleep(7); say(len(real()) == n + 3 and not set(a) & set(staged()), "pressed five times at once: added once", f"{n} -> {len(real())}")


def station():
    q = lined(); ask(A.port, "/api/radio", {"id": "fip"}); t = until(lambda: now().get("radio") == "fip" and now()["station"] and (ask(80, "/api/status").get("radio") or {}).get("id") == "fip", 25); say(t is not None, "a station plays", f"after {t} s"); time.sleep(8); s = state(); say(not s["going"] and lined(s) == q, "Spotify waits, the queue stays")
    a = pick(1); stage(a); commit(a); settled(); t = until(lambda: now()["status"] == "playing" and not now().get("radio"), 20); say(t is not None, "the button goes back to Spotify", f"after {t} s"); time.sleep(8); say(not now().get("radio") and lined()[-1] == a[0], "and it stays there"); agree("after the station")


def paused():
    ctl("pause"); t = until(lambda: not state()["going"]); say(t is not None, "paused is seen", f"after {t} s"); p = now(); q = lined(); commit([]); t = until(lambda: state()["going"]); say(t is not None and now()["uri"] == p["uri"] and lined() == q, "the button goes on where it was", f"after {t} s")


def killed():
    """The service dies in the middle of a commit."""
    a = pick(10); stage(a); until(lambda: all(r["state"] == "found" for r in state()["route"])); titles = {r["id"]: r["t"] for r in state()["route"]}; commit(a); time.sleep(A.after); ssh(f"pkill -9 -f 'route.py .* {A.port}'"); time.sleep(3)
    t = until(up, 200, 2); say(t is not None, "the caretaker starts it again", f"after {t} s"); time.sleep(5); s = state(); commit(staged(s)); settled(); time.sleep(8); q = [plain(x) for x in real()]; n = counted({i: titles[i] for i in a}, q)
    say(all(v == 1 for v in n.values()), "died during a commit: nothing lost, nothing twice", str({k: v for k, v in n.items() if v != 1})); agree("afterwards")


def client_away():
    """Spotify's client dies in the middle of a commit."""
    a = pick(8); stage(a); until(lambda: all(r["state"] == "found" for r in state()["route"])); titles = {r["id"]: r["t"] for r in state()["route"]}; commit(a); time.sleep(.7); ssh("pkill -9 -f 'soloist -n AudioOne'"); settled(90); s = state(); print("   ", len(staged(s)), "left in staging,", s["note"])
    t = until(lambda: "queue" in ssh("soloist-ctl queue 5 2>&1; soloist-ctl now 2>&1; echo $?") and state()["playing"].get("title"), 60); time.sleep(8); say(set(staged()) | set(lined()) >= set(a) - {now().get("id")}, "Spotify's client died during a commit: every song is somewhere", f"client back after {t} s, {len(staged())} staged, {len(lined())} queued")
    commit(staged()); settled(); time.sleep(8); q = [plain(x) for x in real()]; n = counted({i: titles[i] for i in a}, q); say(all(v <= 1 for v in n.values()), "nothing twice", str(n)); agree("afterwards")


def long_queue():
    a = pick(min(A.long, 150)); t = time.time(); stage(a); commit(a); s = settled(180); grey = {r["id"] for r in state()["route"]}; say(s is not None and len(grey) < 6 and [i for i in lined() if i in a] == [i for i in a if i not in grey], f"{A.long} songs at once", f"{time.time() - t:.0f} s, {len(lined())} queued, {len(staged())} staged"); q = lined(); time.sleep(75); say(lined()[-20:] == q[-20:] and len(q) - len(lined()) < 3, "the far end stays, though Spotify doesn't show it", f"{len(q)} -> {len(lined())}, Spotify shows {len(real())}")


def away():
    """Skip all that is queued."""
    for _ in range(300):
        n = len(real())
        if not n: break
        ssh("for i in $(seq %d); do soloist-ctl next; sleep .4; done" % min(n, 40))
    t = until(lambda: not lined(), 90); say(not real() and t is not None, "everything skipped: the line is empty", f"{t} s")


print(ssh(f"audiolib searches allow {A.searches} 120"))      # for two hours at most, whatever happens to us
atexit.register(lambda: print("searches afterwards:", ssh("audiolib searches allow")))
PARTS = [restart_keeps, starts_here, follows, tail, at_the_end_of_a_song, twice, station, paused, killed, client_away, long_queue, away]
print("seed", A.seed)
for p in PARTS:
    if A.part and p.__name__ not in A.part: continue
    print("--", p.__name__, flush=True)
    try: p()
    except Exception as e: say(False, p.__name__, repr(e)[:300])
print(len(faults), "faults", faults)
sys.exit(bool(faults))
