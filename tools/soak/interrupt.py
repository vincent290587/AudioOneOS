"""Interrupt test: while a track plays, after a random 3-20 s, start a random
short FLAC/WAV track (interrupting); let it play to the end (the queue rolls
on), and log its bit-perfect verdict. Repeat."""
import json, random, sys, time, urllib.request
B = "http://192.168.1.47"
MIN = float(sys.argv[1]) if len(sys.argv) > 1 else 100
def get(p):
    with urllib.request.urlopen(B + p, timeout=30) as r: return json.load(r)
def post(p, b):
    q = urllib.request.Request(B + p, json.dumps(b).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(q, timeout=120) as r: return json.load(r)
def log(*a): print(time.strftime("%H:%M:%S"), *a, flush=True)
short = [i for i in json.load(open("short.json")) if i.get("mime") in ("audio/x-flac", "audio/x-wav")]
KEYS = ("breaks", "gaps", "clicks", "locks", "parity")
res = {}
end = time.time() + MIN * 60
n = 0
while time.time() < end:
    st = get("/api/status")
    if st.get("state") != "PLAYING":
        # get something playing to interrupt
        x = random.choice(short)
        post("/api/play", {"container": "1$4", "item": x["id"]})
        time.sleep(3)
    w = random.uniform(3, 20)
    time.sleep(w)
    prev = (get("/api/status").get("track") or {}).get("title")
    y = random.choice(short)
    m0 = get("/api/status")["monitor"]
    last0 = json.dumps(m0.get("last"), sort_keys=True)
    t0 = time.time()
    try:
        post("/api/play", {"container": "1$4", "item": y["id"]})
    except OSError as e:
        log("PLAY FAILED", y["title"], e); res["failed"] = res.get("failed", 0) + 1
        time.sleep(10); continue
    n += 1
    log(f"#{n} interrupt '{prev}' after {w:.1f}s with '{y['title']}' ({y['rate']} {y['mime']} {y['duration']})")
    while True:
        time.sleep(2)
        try:
            st = get("/api/status")
        except OSError as e:
            log("status error", e); continue
        last = st["monitor"].get("last") or {}
        if last.get("title") == y["title"] and json.dumps(last, sort_keys=True) != last0:
            break
        if time.time() - t0 > 400:
            last = {"state": "timeout"}; break
    s = last.get("state")
    res[s] = res.get(s, 0) + 1
    log(f"   -> {s} {last.get('reason') or ''} {json.dumps(last) if s != 'verified' else ''}")
log("END", n, "interrupts", res)
