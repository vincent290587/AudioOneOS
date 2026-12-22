#!/usr/bin/env python3
"""Random-album soak on AudioOne: random album + random track, let the queue
play that track and the next (natural transition), then jump elsewhere.
Logs every play action and every change in the spdifmon integrity counters."""
import json, random, sys, time, urllib.request

B = "http://192.168.1.47"
HOURS = float(sys.argv[1]) if len(sys.argv) > 1 else 2.0
LOG = sys.argv[2] if len(sys.argv) > 2 else "soak.log"
KEYS = ("breaks", "gaps", "clicks", "locks", "parity")


def get(path):
    with urllib.request.urlopen(B + path, timeout=30) as r:
        return json.load(r)


def post(path, body):
    req = urllib.request.Request(B + path, json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


logf = open(LOG, "a", buffering=1)


def log(*a):
    line = time.strftime("%H:%M:%S ") + " ".join(str(x) for x in a)
    print(line, flush=True)
    logf.write(line + "\n")


def albums():
    out, start = [], 0
    while True:
        d = get(f"/api/browse?id=1$7&start={start}")
        out += [c["id"] for c in d["containers"]]
        start += len(d["containers"]) + len(d["items"])
        if not d["containers"] or start >= d["total"]:
            return out


def tracks(aid):
    return [i for i in get(f"/api/browse?id={urllib.request.quote(aid)}")["items"]]


def integ(st):
    return (st.get("monitor") or {}).get("integrity") or {}


albs = albums()
log(f"start: {len(albs)} albums, {HOURS} h")
st = get("/api/status")
base = {k: integ(st).get(k, 0) for k in KEYS}
prev = dict(base)
log("baseline", base)
end = time.time() + HOURS * 3600
plays = changes = 0
cur, changes_since_pick = None, 99
tclicks, verdicts = 0, {}
last_seen = (((st.get('monitor') or {}).get('last') or {}).get('title'), ((st.get('monitor') or {}).get('last') or {}).get('state'), ((st.get('monitor') or {}).get('last') or {}).get('reason'))
while time.time() < end:
    if changes_since_pick >= 2 or (st.get("state") == "STOPPED" and plays):
        for _ in range(10):
            a = random.choice(albs)
            try:
                t = tracks(a)
            except OSError as e:
                log("browse error", e); t = []
            if t:
                break
        i = random.randrange(len(t))
        try:
            post("/api/play", {"container": a, "item": t[i]["id"]})
        except OSError as e:
            log("PLAY FAILED", a, t[i]["id"], e)
            fails = globals().get("fails", 0) + 1
            globals()["fails"] = fails
            time.sleep(10)
            continue
        plays += 1
        changes_since_pick = 0
        log(f"PLAY #{plays} album {a} track {i + 1}/{len(t)}: {t[i].get('title')}")
        time.sleep(3)
    try:
        st = get("/api/status")
    except OSError as e:
        log("status error", e)
        time.sleep(5)
        continue
    tr = st.get("track") or {}
    out = (st.get("output") or {}).get("tx") or {}
    key = (tr.get("title"), tr.get("artist"))
    if key != cur and tr.get("title"):
        if cur is not None:
            changes_since_pick += 1
            changes += 1
        cur = key
        log(f"  now: {tr.get('artist')} - {tr.get('title')} "
            f"[{tr.get('rate')}/{tr.get('bits')} -> tx {out.get('rate')} {out.get('format')}]")
    ig = integ(st)
    d = {k: ig.get(k, 0) - prev.get(k, 0) for k in KEYS if ig.get(k, 0) != prev.get(k, 0)}
    if d:
        prev = {k: ig.get(k, 0) for k in KEYS}
        tclicks += d.pop("clicks", 0)
        if d:   # breaks, gaps, locks, parity: log each time
            log("  INTEGRITY", d, "recent:", json.dumps([e for e in (ig.get("recent") or [])
                                                          if e.get("kind") != "clicks"][-3:]))
    last = (st.get("monitor") or {}).get("last") or {}
    lk = (last.get("title"), last.get("state"), last.get("reason"))
    if last and lk != last_seen:
        last_seen = lk
        verdicts[last.get("state")] = verdicts.get(last.get("state"), 0) + 1
        src = last.get("source") or {}
        log(f"  VERDICT {last.get('state')}: {last.get('title')} "
            f"({src.get('format')} {src.get('rate')}/{src.get('bits')}) {last.get('reason') or ''}"
            f" clicks during track {tclicks}")
        tclicks = 0
    time.sleep(2)

tot = {k: prev[k] - base[k] for k in KEYS}
log(f"END: {plays} picks, {globals().get('fails', 0)} failed plays, {changes} natural transitions, integrity delta {tot}, verdicts {verdicts}")
