import os, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, trackhash as T
M = (1 << 64) - 1
def rawhash(path):
    s = np.fromfile(path, dtype="<i4").astype(np.int64)
    w = s & 0xFFFFFF; ch = np.arange(len(w)) & 1; nz = w != 0
    hv = T.fmix32((w[nz] | (ch[nz] << 24)).astype(np.uint32)).astype(np.uint64)
    return int(nz.sum()), int(np.sum(hv, dtype=np.uint64))
ny, hy = rawhash("y10.raw")
def run(d):
    n = "sw_%d" % int(d * 1000)
    out = subprocess.run(["ssh", "petalinux@192.168.1.47", f"/tmp/aplaytest10.sh {d} {n}"],
                         capture_output=True, text=True, stdin=subprocess.DEVNULL).stdout
    tt = {l.split()[0]: float(l.split()[1]) for l in out.splitlines() if l[:2] in ("x1", "y ", "en")}
    subprocess.run(["scp", "-q", f"petalinux@192.168.1.47:/tmp/samp-{n}.txt", "."])
    subprocess.run(["ssh", "petalinux@192.168.1.47", f"rm -f /tmp/samp-{n}.txt"], stdin=subprocess.DEVNULL)
    S = []
    for l in open(f"samp-{n}.txt"):
        p = l.split()
        if len(p) == 4 and p[1] == p[3]: S.append((float(p[0]), int(p[1], 16), int(p[2], 16)))
    sil = [a for a, b in zip(S, S[1:]) if a[2] == b[2] and b[0] - a[0] < 1]
    starts = {(a[1], a[2]) for a in sil if tt["x1"] - 1 <= a[0] <= tt["end"] - 9}
    ends = {(a[1], a[2]) for a in sil if a[0] >= tt["end"] - 0.5}
    ok = any((e[1] - s[1]) == ny and ((e[0] - s[0]) & M) == hy for s in starts for e in ends)
    first = min((a for a in sil if a[0] >= tt["x1"] - 1), key=lambda a: a[0])
    extra = (max(e[1] for e in ends) - first[2] - ny) if ends else None
    return ok, extra
res = []
for d in [round(x, 2) for x in np.arange(float(sys.argv[1]), float(sys.argv[2]) + 1e-9, float(sys.argv[3]))]:
    ok, extra = run(d)
    res.append((d, ok))
    print(f"delay {d:4.2f} s: {'clean' if ok else 'SPLICED'}   X1 non-zero samples on the wire: {extra}", flush=True)
