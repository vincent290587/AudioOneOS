#!/usr/bin/env python3
"""Is the radio the same with Keep as without it?

    tests/board/keep-soak.py [--host IP] [--block MINUTES] [--rounds N] [STATION...]

Plays each station in blocks, Keep off and on in turn (the order changes every
round). While it is on every song is kept, the most work there is; what this
kept is deleted, at the end of the block or, for a song still being finished
then, at the end of the test. Counts what the monitor on the S/PDIF
wire saw, stops and reconnections of the player, processor and memory. Stops
at once if somebody else takes over. One JSON line per block in results/."""
import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request

ap = argparse.ArgumentParser()
ap.add_argument("--host", default="192.168.1.33")
ap.add_argument("--block", type=float, default=30)
ap.add_argument("--rounds", type=int, default=2)
ap.add_argument("station", nargs="*", default=["rp", "fip"])
A = ap.parse_args()
SSH = ["ssh", "-o", "BatchMode=yes", "-o", "HostKeyAlias=192.168.1.47", "petalinux@" + A.host]
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results", time.strftime("keep-soak-%Y%m%d-%H%M.jsonl"))
SEEN = ("breaks", "gaps", "clicks", "parity", "locks")


def api(path, body=None):
    for n in range(4):
        try:
            r = urllib.request.Request(f"http://{A.host}{path}", None if body is None else json.dumps(body).encode())
            with urllib.request.urlopen(r, timeout=15) as f:
                return json.load(f)
        except OSError:
            if n == 3:
                raise
            time.sleep(3)


def ssh(cmd):
    return subprocess.run(SSH + [cmd], capture_output=True, text=True, timeout=60).stdout


def machine():
    """Processor time so far (box, player, radiokeep), memory, log lines."""
    o = ssh("head -1 /proc/stat; for f in gmediarender radiokeep; do P=$(pidof $f || cat /run/$f.pid); cat /proc/$P/stat || echo; done;"
            " grep MemAvailable /proc/meminfo; grep -h VmRSS /proc/$(cat /run/radiokeep.pid)/status;"
            " grep -c 'reconnecting' /var/log/messages; grep -cE 'xrun|underrun' /var/log/messages").splitlines()
    c = [int(x) for x in o[0].split()[1:9]]
    ticks = lambda l: sum(map(int, l.rsplit(")", 1)[1].split()[11:13])) if ")" in l else 0
    return {"busy": sum(c) - c[3] - c[4], "all": sum(c), "player": ticks(o[1]), "keep": ticks(o[2]),
            "free_mb": int(o[3].split()[1]) >> 10, "keep_mb": int(o[4].split()[1]) >> 10, "again": int(o[5]), "xruns": int(o[6])}


class Taken(Exception):
    pass


def seen(sid):
    s = api("/api/status")
    if s["output"].get("source") not in ("upnp", None) or s.get("radio", {}).get("id") != sid:
        raise Taken(f"something else plays: {s['output'].get('source')}, {s.get('radio', {}).get('id')}")
    return s["state"], {k: s["monitor"]["integrity"][k] for k in SEEN}


ASKED = set()


def clean(before):
    """Songs of this test that were finished after their block."""
    time.sleep(100)
    for k in api("/api/kept")["items"]:
        if k["id"] not in before and k["title"] in ASKED:
            api("/api/unkeep", {"id": k["id"]})


def block(sid, on):
    ssh("rm -f /data/radiokeep/off" if on else "touch /data/radiokeep/off")
    before = {i["id"] for i in api("/api/kept")["items"]}
    api("/api/control", {"action": "stop"})
    time.sleep(75 if not on else 5)         # radiokeep forgets the station
    api("/api/play", {"radio": sid})
    time.sleep(30)
    m, (_, i) = machine(), seen(sid)
    end, low, stops, most, asked = time.time() + 60 * A.block, 9999, 0, 0, set()
    t = time.time()
    while time.time() < end:
        time.sleep(min(20, max(0, end - time.time())))
        state, _ = seen(sid)
        stops += state != "PLAYING"
        if on:
            for x in api("/api/keep")["songs"]:
                if not x["state"] and x["title"] not in asked:
                    asked.add(x["title"])
                    ASKED.add(x["title"])
                    try:
                        api("/api/keep", {"title": x["title"], "artist": x["artist"]})
                    except OSError:
                        pass            # too late for it
        n = machine()
        low, most = min(low, n["free_mb"]), max(most, n["keep_mb"])
    n, (_, j) = machine(), seen(sid)
    mine = [k for k in api("/api/kept")["items"] if k["id"] not in before and k["title"] in asked]
    r = {"station": sid, "keep": on, "minutes": round((time.time() - t) / 60, 1), **{k: j[k] - i[k] for k in SEEN},
         "not_playing": stops, "reconnected": n["again"] - m["again"], "xruns": n["xruns"] - m["xruns"],
         "box_busy_%": round(100 * (n["busy"] - m["busy"]) / (n["all"] - m["all"]), 1),
         "player_%": round(200 * (n["player"] - m["player"]) / (n["all"] - m["all"]), 1),
         "keep_%": round(200 * (n["keep"] - m["keep"]) / (n["all"] - m["all"]), 1),
         "least_free_mb": low, "keep_mb": most, "kept": len(mine), "with_holes": sum(bool(k["missing"]) for k in mine)}
    for k in mine:
        api("/api/unkeep", {"id": k["id"]})
    print(json.dumps(r), flush=True)
    with open(OUT, "a") as f:
        print(json.dumps(r), file=f)


if api("/api/status")["state"] in ("PLAYING", "TRANSITIONING") or api("/api/status")["output"].get("source"):
    sys.exit("the box is in use")
code = 0
START = {i["id"] for i in api("/api/kept")["items"]}
try:
    for n in range(A.rounds):
        for sid in A.station:
            for on in (False, True) if n % 2 == 0 else (True, False):
                block(sid, on)
    api("/api/control", {"action": "stop"})
except Taken as e:
    print("stopped:", e)
    code = 2
finally:
    ssh("rm -f /data/radiokeep/off")
    clean(START)
sys.exit(code)
