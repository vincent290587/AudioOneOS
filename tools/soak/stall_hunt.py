"""Hunt the S/PDIF output stall: rapid track changes through the main
gmrender until it stops answering or its hardware pointer stops.

usage: stall_hunt.py ITEMS.json [N] [burst]
ITEMS.json: a list of {"id": ...} (e.g. audiolib's album listings). Each
round plays a random item via UPnP, waits 0.3-3 s, and checks that gmrender
answers and that the S/PDIF PCM's hw_ptr moves. On a stall: runs
/tmp/dump.sh on the board (formatter / TX registers, ALSA status, driver
log) and stops.
"""
import json, os, random, re, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dlna import url_of
from gmr_test import soap, play, BOARD

ids = [x["id"] for x in json.load(open(sys.argv[1]))]
n = int(sys.argv[2]) if len(sys.argv) > 2 else 200
burst = len(sys.argv) > 3 and sys.argv[3] == "burst"   # overlapping requests
STATUS = "/proc/asound/xlnxspdifsndcar/pcm0p/sub0/status"


def board(cmd, timeout=20):
    return subprocess.run(["ssh", BOARD, cmd], capture_output=True, text=True,
                          timeout=timeout).stdout


def hw_ptrs():
    out = board(f"cat {STATUS}; sleep 0.5; cat {STATUS}")
    return [int(x) for x in re.findall(r"hw_ptr\s*:\s*(\d+)", out)], out


def stalled(why):
    print(time.strftime("%T"), "STALL:", why, flush=True)
    print(board("/tmp/dump.sh", 60), flush=True)
    sys.exit(1)


for i in range(n):
    oid = random.choice(ids)
    try:
        u = url_of(oid)
    except Exception as e:                       # media server hiccup
        print("url_of", oid, e)
        continue
    t0 = time.time()
    if burst:
        # 2-4 overlapping SetAVTransportURI+Play, same or other tracks,
        # like impatient clicks or two controllers
        import threading
        us = [u] + [random.choice([u, url_of(random.choice(ids))])
                    for _ in range(random.randint(1, 3))]
        errs = []

        def go(x, dl):
            time.sleep(dl)
            try:
                play(x)
            except Exception as e:
                errs.append(repr(e))
        th = [threading.Thread(target=go, args=(x, random.uniform(0, 0.4))) for x in us]
        [t.start() for t in th]
        [t.join() for t in th]
        if errs:
            stalled(f"burst of {len(us)}: {errs}")
    else:
        try:
            play(u)
        except Exception as e:
            stalled(f"play {oid}: {e!r}")
    d = random.uniform(0.3, 3.0)
    time.sleep(d)
    try:
        st = re.search(r"<CurrentTransportState>(\w+)<", soap("GetTransportInfo", [])).group(1)
    except Exception as e:
        stalled(f"GetTransportInfo after {oid}: {e!r}")
    ptr, raw = hw_ptrs()
    moving = len(ptr) == 2 and ptr[1] > ptr[0]
    print(f"{time.strftime('%T')} #{i} {oid} wait {d:.1f}s {st} hw_ptr {ptr}", flush=True)
    if st == "PLAYING" and not moving:
        # could be the gap between streams: look again
        time.sleep(2)
        ptr2, raw = hw_ptrs()
        if not (len(ptr2) == 2 and ptr2[1] > ptr2[0]):
            stalled(f"hw_ptr not moving while PLAYING ({ptr} then {ptr2})\n{raw}")
