"""Map a loopback capture (S32_LE stereo 44.1k) onto source tracks."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, trackhash as T
from dlna import url_of
raw, oids = sys.argv[1], sys.argv[2:]
s = np.fromfile(raw, dtype=np.int32).astype(np.int64) >> 8
w = s & 0xFFFFFF
ch = np.arange(len(w)) & 1
nzi = np.nonzero(w)[0]                         # sample indices of non-zero samples
hv = T.fmix32((w[nzi] | (ch[nzi] << 24)).astype(np.uint32)).astype(np.uint64)
fr = nzi // 2
print(f"capture: {len(w)//2} frames ({len(w)/2/44100:.2f} s), {len(nzi)} non-zero samples")
# silences > 20 ms
g = np.diff(fr); idx = np.nonzero(g > 882)[0]
print("silences >20 ms (start s, length ms):", [(round(fr[i]/44100, 3), round(g[i]/44.1, 1)) for i in idx])
tracks = {o: T.load(url_of(o)) for o in oids}
for o, t in tracks.items():
    th = t["hv"]
    # find where the track's first 32 hashes occur, and its last 32
    key = th[:32]
    cand = np.nonzero(hv[:len(hv) - 32] == key[0])[0]
    starts = [c for c in cand if np.array_equal(hv[c:c + 32], key)]
    for c in starts:
        n = min(len(th), len(hv) - c)
        eq = hv[c:c + n] == th[:n]
        run = int(np.argmin(eq)) if not eq.all() else n
        print(f"{o}: starts at {fr[c]/44100:.3f} s; matches {run} of its {t['n']} samples"
              f" ({run/2/44100:.3f} s), ends at {fr[c+run-1]/44100:.3f} s")
        if run < t["n"] and c + run < len(hv):
            # where does the rest of the track resume?
            rest = th[run:run + 32]
            c2 = [k for k in np.nonzero(hv == rest[0])[0] if np.array_equal(hv[k:k+32], rest)]
            print(f"     rest of it from sample {run}: found at", [round(fr[k]/44100, 3) for k in c2])
    if not starts:
        print(f"{o}: its start is not in the capture")
