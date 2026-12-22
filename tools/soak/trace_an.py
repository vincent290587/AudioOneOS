"""Analyse a spdifmon --trace file from restart_test.sh.

usage: trace_an.py TRACE.bin X1.raw Y.raw
Prints the wire as segments (sound / silence / line rest), whether Y can be
separated (a silent record before it from which exactly Y follows), and what
non-zero samples come between the last silence and Y.
"""
import os, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import trackhash as T

M = (1 << 64) - 1


def rawtrack(path):
    s = np.fromfile(path, dtype="<i4").astype(np.int64)
    w = s & 0xFFFFFF
    ch = np.arange(len(w)) & 1
    nz = w != 0
    hv = T.fmix32((w[nz] | (ch[nz] << 24)).astype(np.uint32)).astype(np.uint64)
    cs = np.concatenate([np.zeros(1, np.uint64), np.cumsum(hv, dtype=np.uint64)])
    return {"n": int(nz.sum()), "h": int(cs[-1]), "cs": cs}


def run_hash(t, a, b):
    return int((t["cs"][b] - t["cs"][a]) & np.uint64(M))


rec = np.fromfile(sys.argv[1], dtype="<u8").reshape(-1, 4)
x1, y = rawtrack(sys.argv[2]), rawtrack(sys.argv[3])
t = (rec[:, 0] - rec[0, 0]) / 1e9
acc, nz, fr = rec[:, 1], rec[:, 2].astype(np.int64), rec[:, 3].astype(np.int64)
print(f"{len(rec)} records over {t[-1]:.2f} s ({len(rec)/t[-1]:.0f}/s)")
clr = t[1:][np.diff(fr) < 0]
if len(clr):
    # spdifmon's byte-wise register writes can hit CTRL's clear bit
    print(f"WARNING: monitor counters cleared at {', '.join(f'{c:.4f}' for c in clr)} s: rerun")

# segments: sound (nz grows), silence (nz flat, frames grow), rest (both flat)
kind = np.where(np.diff(nz) > 0, "sound", np.where(np.diff(fr) > 0, "silence", "rest"))
segs, start = [], 0
for i in range(1, len(kind) + 1):
    if i == len(kind) or kind[i] != kind[start]:
        segs.append((kind[start], start, i))
        start = i
print("segments (>= 2 ms):")
for k, a, b in segs:
    if t[b] - t[a] >= 0.002:
        print(f"  {t[a]:8.4f} - {t[b]:8.4f} s  {k:7s} {int(nz[b] - nz[a]):8d} non-zero")

# can Y be separated? a record in silence/rest followed (later) by exactly Y
quiet = np.nonzero(kind != "sound")[0]
ok = None
want = {}
for i in quiet:
    want.setdefault((int(nz[i]) + y["n"], (int(acc[i]) + y["h"]) & M), i)
for j in range(len(rec)):
    i = want.get((int(nz[j]), int(acc[j])))
    if i is not None and j > i:
        ok = (i, j)
        break
if ok:
    print(f"Y SEPARATED: from {t[ok[0]]:.4f} s to {t[ok[1]]:.4f} s exactly Y")
else:
    print("Y NOT separated (spliced)")
    # Y ends at the last sound record; find where Y starts by count
    j = max(i for i in range(len(rec)) if kind[min(i, len(kind) - 1)] == "sound") + 1
    n_end, a_end = int(nz[j]), int(acc[j])
    n_y0 = n_end - y["n"]
    i0 = int(np.searchsorted(nz, n_y0))
    print(f"  Y would start at count {n_y0} (~{t[i0]:.4f} s)")
    q = [i for i in quiet if nz[i] <= n_y0]
    if q:
        i = q[-1]
        k = n_y0 - int(nz[i])
        extra = (a_end - int(acc[i]) - y["h"]) & M
        print(f"  last quiet record before it: {t[i]:.4f} s; {k} extra non-zero samples before Y")
        cs = x1["cs"]
        d = (cs[k:] - cs[:-k]) if k else None
        hit = np.nonzero(d == np.uint64(extra))[0] if k else []
        if len(hit):
            print(f"  = X1 samples {hit[0]}..{hit[0] + k} "
                  f"({hit[0] / 88200:.3f}-{(hit[0] + k) / 88200:.3f} s into X1)")
        else:
            print("  not a run of X1")
