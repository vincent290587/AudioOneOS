import json, sys, time, urllib.request
B = "http://192.168.1.47"
def get(p):
    with urllib.request.urlopen(B + p, timeout=30) as r: return json.load(r)
def post(p, b):
    q = urllib.request.Request(B + p, json.dumps(b).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(q, timeout=60) as r: return json.load(r)
def log(*a): print(time.strftime("%H:%M:%S"), *a, flush=True)
KEYS = ("breaks", "gaps", "clicks", "locks", "parity")
for album, title in [("1$7$67", "Little blue mailbox"), ("1$7$58", "Disk1")]:
    items = get("/api/browse?id=" + urllib.request.quote(album))["items"]
    it = next(i for i in items if i["title"] == title)
    m0 = get("/api/status")["monitor"]
    i0 = m0.get("integrity", {})
    last0 = json.dumps(m0.get("last"), sort_keys=True)
    post("/api/play", {"container": album, "item": it["id"]})
    log("PLAY", title, it.get("duration"), it.get("rate"), it.get("mime"))
    while True:
        time.sleep(3)
        st = get("/api/status")
        last = st["monitor"].get("last") or {}
        if last.get("title") == title and json.dumps(last, sort_keys=True) != last0:
            break
    i1 = st["monitor"].get("integrity", {})
    log("VERDICT", last.get("state"), last.get("reason") or "", json.dumps(last.get("source")),
        "integrity delta", {k: i1.get(k, 0) - i0.get(k, 0) for k in KEYS})
    time.sleep(5)
