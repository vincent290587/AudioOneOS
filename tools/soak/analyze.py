"""Explain a mismatch from sampled spdif_mon counters.

usage: analyze.py SAMPLES Y_OID T_START T_END [OTHER_OID ...]
  SAMPLES   lines "t acc nz acc2" (board, UTC epoch); acc == acc2 marks a clean read
  Y_OID     the track judged a mismatch (DLNA object id)
  T_START   epoch when Y started (the board's 'audiolib: play' line)
  T_END     epoch when Y ended
  OTHER_OID neighbours that might leak in (the queue's next track, ...)
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import trackhash as T
from dlna import url_of

M64 = (1 << 64) - 1
path, yoid, ts, te = sys.argv[1], sys.argv[2], float(sys.argv[3]), float(sys.argv[4])
others = sys.argv[5:]

S = []
for line in open(path):
    p = line.split()
    if len(p) == 4 and p[1] == p[3]:
        S.append((float(p[0]), int(p[1], 16), int(p[2], 16)))
# silent states: two clean consecutive reads with the same count
sil = [(a, b) for a, b in zip(S, S[1:]) if a[2] == b[2] and b[0] - a[0] < 1.0]


def states(t0, t1):
    seen = {}
    for a, b in sil:
        if t0 <= a[0] <= t1:
            seen.setdefault((a[1], a[2]), (a[0], b[0]))
    return seen


y = T.load(url_of(yoid))
print(f"Y: n={y['n']} h=0x{y['h']:016x} ({y['bits']}/{y['rate']}, {y['frames']} frames)")
st, en = states(ts - 6, ts + 6), states(te - 3, te + 15)
print(f"silent states near the start: {len(st)}, near the end: {len(en)}")
for (a0, n0), (t0, _) in sorted(st.items(), key=lambda x: x[1]):
    for (a1, n1), (t1, _) in sorted(en.items(), key=lambda x: x[1]):
        dn, da = n1 - n0, (a1 - a0) & M64
        k = dn - y["n"]
        tag = "MATCH" if (k == 0 and da == y["h"]) else ""
        print(f"start {t0:.2f} -> end {t1:.2f}: dN-n = {k:+d}  dA {'==' if da == y['h'] else '!='} h  {tag}")
        if tag or abs(k) > 5_000_000:
            continue
        ex = []
        if k < 0:      # samples missing
            m = -k
            if (da + T.run_hash(y, 0, m)) & M64 == y["h"]:
                ex.append(f"lost the FIRST {m} non-zero samples ({m/2/y['rate']*1000:.1f} ms)")
            if (da + T.run_hash(y, y['n'] - m, y['n'])) & M64 == y["h"]:
                ex.append(f"lost the LAST {m} non-zero samples")
        if k > 0:      # extra samples
            extra = (da - y["h"]) & M64
            if T.run_hash(y, 0, k) == extra:
                ex.append(f"the first {k} samples of Y played twice")
            if T.run_hash(y, y['n'] - k, y['n']) == extra:
                ex.append(f"the last {k} samples of Y played twice")
            for o in others:
                ot = T.load(url_of(o))
                if k <= ot["n"]:
                    if T.run_hash(ot, 0, k) == extra:
                        ex.append(f"the FIRST {k} samples of {o} ({k/2/ot['rate']*1000:.1f} ms) leaked in")
                    if T.run_hash(ot, ot["n"] - k, ot["n"]) == extra:
                        ex.append(f"the LAST {k} samples of {o} leaked in")
        print("    ", "; ".join(ex) if ex else "no simple explanation")
