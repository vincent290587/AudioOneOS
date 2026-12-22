"""The end-of-track race through the main gmrender, traced on the wire.

usage: gmr_eot.py X_OID X1_OID Y_OID DELAY X1.raw Y.raw [SEEK_BEFORE_END]
Plays X from SEEK_BEFORE_END (default 6) s before its end; when X stops on
its own, plays X1 (= audiolib's queue advance); after DELAY s plays Y.
spdifmon --trace records the wire from shortly before X's end; the timeline
shows where every run of wire samples comes from.
"""
import os, re, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dlna import url_of
from gmr_test import soap, play, BOARD
from trace_an_lib import rawtrack, load_trace, timeline

x, x1, y, delay = sys.argv[1], sys.argv[2], sys.argv[3], float(sys.argv[4])
X1, Y = rawtrack(sys.argv[5]), rawtrack(sys.argv[6])
before = float(sys.argv[7]) if len(sys.argv) > 7 else 6.0


def state():
    m = re.search(r"<CurrentTransportState>(\w+)<", soap("GetTransportInfo", []))
    return m.group(1)


def hms(s):
    return "%d:%02d:%02d" % (s // 3600, s // 60 % 60, s % 60)


ux, ux1, uy = url_of(x), url_of(x1), url_of(y)
play(ux)
dur = None
for _ in range(50):
    time.sleep(0.2)
    m = re.search(r"<TrackDuration>(\d+):(\d+):(\d+)", soap("GetPositionInfo", []))
    if m and state() == "PLAYING":
        dur = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
        if dur:
            break
soap("Seek", [("Unit", "REL_TIME"), ("Target", hms(max(0, dur - before)))])
tr = subprocess.Popen(["ssh", BOARD, "sudo -n spdifmon --trace 16"],
                      stdout=subprocess.PIPE, text=True)
t0 = time.time()
time.sleep(1)
while state() == "PLAYING":
    time.sleep(0.05)
te = time.time() - t0
play(ux1)
time.sleep(delay)
play(uy)
out = tr.communicate()[0].split()
soap("Stop", [])
local = "/tmp/claude-1000/s/392626628097/scratchpad/" + os.path.basename(out[0])
subprocess.run(["scp", "-q", f"{BOARD}:{out[0]}", local], check=True)
print(os.path.basename(local), f"X stopped ~{te:.1f} s after the trace was launched")
print("\n".join(timeline(load_trace(local), {"X1": X1, "Y": Y})))
