"""Boundary race: play a short track X; send play(Y) at X's natural end
+/- 1.5 s (when audiolib advances its queue itself); log Y's verdict."""
import json, random, sys, time, urllib.request
B = "http://192.168.1.47"
MIN = float(sys.argv[1]) if len(sys.argv) > 1 else 60
def get(p):
    with urllib.request.urlopen(B + p, timeout=30) as r: return json.load(r)
def post(p, b):
    q = urllib.request.Request(B + p, json.dumps(b).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(q, timeout=120) as r: return json.load(r)
def log(*a): print(time.strftime("%H:%M:%S"), *a, flush=True)
def secs(s):
    try:
        h, m, x = s.split(":"); return int(h) * 3600 + int(m) * 60 + float(x)
    except Exception: return None
short = json.load(open("short_alb.json"))
xs = [i for i in short if secs(i["duration"]) <= 100]
res = {}; n = 0
end = time.time() + MIN * 60
while time.time() < end:
    x = random.choice(xs)
    post("/api/play", {"container": x["album_id"], "item": x["id"]})
    dur = secs(x["duration"])
    # wait until 6 s before the end, then time the position closely
    while True:
        time.sleep(0.5)
        st = get("/api/status")
        pos = secs(st.get("time") or "")
        if (st.get("track") or {}).get("title") == x["title"] and abs((secs(st.get("duration") or "") or 0) - dur) <= 1.5 and pos is not None and pos > dur - 6:
            break
    off = random.uniform(0.0, 1.5)
    t_end = time.monotonic() + (dur - pos)
    time.sleep(max(0, t_end + off - time.monotonic()))
    y = random.choice(short)
    m0 = get("/api/status")["monitor"]; last0 = json.dumps(m0.get("last"), sort_keys=True)
    t0 = time.time()
    try:
        post("/api/play", {"container": y["album_id"], "item": y["id"]})
    except OSError as e:
        log("PLAY FAILED", e); res["failed"] = res.get("failed", 0) + 1; time.sleep(10); continue
    n += 1
    log(f"#{n} '{x['title']}' ({x['duration']}) end{off:+.2f}s -> play '{y['title']}' ({y['rate']} {y['duration']})")
    seen = False
    while True:
        time.sleep(2)
        try: st = get("/api/status")
        except OSError as e: log("status error", e); continue
        last = st["monitor"].get("last") or {}
        now_t = (st.get("track") or {}).get("title")
        seen = seen or now_t == y["title"]
        if last.get("title") == y["title"] and json.dumps(last, sort_keys=True) != last0: break
        if not seen and time.time() - t0 > 20:
            last = {"state": "not playing Y", "now": now_t}; break
        if time.time() - t0 > 400: last = {"state": "timeout"}; break
    s = last.get("state"); res[s] = res.get(s, 0) + 1
    log(f"   -> {s} {last.get('reason') or ''} {json.dumps(last) if s != 'verified' else ''}")
    if s == "mismatch":
        log("STOP on mismatch for analysis"); break
log("END", n, "boundary plays", res)
