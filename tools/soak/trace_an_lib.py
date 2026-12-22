"""Helpers for spdifmon --trace files (records <QQQQ: mono_ns, hash, non-zero, frames)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import trackhash as T

M = (1 << 64) - 1


def rawtrack(path):
    """Prefix sums of the wire hash over the non-zero samples of a raw S24_LE file."""
    s = np.fromfile(path, dtype="<i4").astype(np.int64)
    w = s & 0xFFFFFF
    ch = np.arange(len(w)) & 1
    nz = w != 0
    hv = T.fmix32((w[nz] | (ch[nz] << 24)).astype(np.uint32)).astype(np.uint64)
    cs = np.concatenate([np.zeros(1, np.uint64), np.cumsum(hv, dtype=np.uint64)])
    return {"n": int(nz.sum()), "h": int(cs[-1]), "cs": cs}


def load_trace(path):
    rec = np.fromfile(path, dtype="<u8").reshape(-1, 4)
    t = (rec[:, 0] - rec[0, 0]) / 1e9
    return {"t": t, "acc": rec[:, 1], "nz": rec[:, 2].astype(np.int64),
            "fr": rec[:, 3].astype(np.int64)}


def find_prefix(r, Y, X=None):
    """After the last quiet stretch (>= 20 ms without non-zero samples)
    before the end, check the wire against Y's first samples."""
    t, acc, nz, fr = r["t"], r["acc"], r["nz"], r["fr"]
    if (np.diff(fr) < 0).any():
        return "monitor counters cleared during the trace: rerun"
    # quiet stretches: runs of records with nz unchanged spanning >= 20 ms
    grow = np.diff(nz) > 0
    edges, i, n = [], 0, len(grow)
    while i < n:
        if not grow[i]:
            j = i
            while j < n and not grow[j]:
                j += 1
            if t[j] - t[i] >= 0.02:
                edges.append((i, j))
            i = j
        else:
            i += 1
    if len(edges) < 2:
        return f"quiet stretches {[(round(t[a],3), round(t[b],3)) for a, b in edges]}: can't tell"
    # Y starts after the last quiet stretch that has sound after it
    q = [e for e in edges if nz[-1] > nz[e[1]]]
    a, b = q[-1]
    base_n, base_h = int(nz[b]), int(acc[b])
    k = int(nz[-1]) - base_n
    h = (int(acc[-1]) - base_h) & M
    gap = t[b] - t[a]
    if k <= Y["n"] and h == int(Y["cs"][k]):
        return f"CLEAN: quiet {t[a]:.3f}-{t[b]:.3f} s, then {k} samples = Y's first {k}"
    # spliced: find e extra samples so that wire = extra + Y[:k-e]
    msg = f"SPLICED: quiet {t[a]:.3f}-{t[b]:.3f} s ({gap*1000:.0f} ms), wire after it != Y prefix"
    # the record where Y begins: scan records after b for one where the
    # remainder matches a Y prefix
    for j in range(b, len(nz)):
        kk = int(nz[-1]) - int(nz[j])
        if kk <= Y["n"] and ((int(acc[-1]) - int(acc[j])) & M) == int(Y["cs"][kk]):
            e = int(nz[j]) - base_n
            msg += f"; Y starts at ~{t[j]:.4f} s after {e} extra non-zero samples ({e/88200*1000:.0f} ms)"
            if X is not None and e:
                eh = (int(acc[j]) - base_h) & M
                cs = X["cs"]
                d = (cs[e:] - cs[:-e])
                hit = np.nonzero(d == np.uint64(eh))[0]
                if len(hit):
                    msg += f" = X1 samples {hit[0]}..{hit[0]+e} ({hit[0]/88200:.3f}-{(hit[0]+e)/88200:.3f} s into X1)"
                else:
                    msg += " (approx; record boundary, not an exact X1 run)"
            break
    return msg


def locate(track, k, h):
    """Offset o (in non-zero samples) where track has a run of k samples
    hashing to h, or None."""
    if k <= 0 or k > track["n"]:
        return None
    cs = track["cs"]
    hit = np.nonzero((cs[k:] - cs[:-k]) == np.uint64(h))[0]
    return int(hit[0]) if len(hit) else None


def pieces(r, quiet_s=0.005):
    """Split the trace into exact runs of wire samples: bounded by monitor
    clears (a run before a clear ends at the last record before it; one
    after starts at the clear, counts 0) and by quiet stretches. Yields
    (t_start, t_end, k, h, quiet_before_s)."""
    t, acc, nz, fr = r["t"], r["acc"], r["nz"], r["fr"]
    n = len(t)
    out = []
    i = 0
    base_n, base_h, t0, qb = int(nz[0]), int(acc[0]), t[0], 0.0
    last_grow = 0
    while i < n - 1:
        j = i + 1
        if fr[j] < fr[i]:                       # cleared between i and j
            if int(nz[i]) > base_n:
                out.append((t0, t[i], int(nz[i]) - base_n, (int(acc[i]) - base_h) & M, qb))
            base_n, base_h, t0, qb = 0, 0, t[i], 0.0
            if int(nz[j]) == 0:
                base_n, base_h = 0, 0
            last_grow = j
        elif nz[j] == nz[i]:
            # quiet: find its end
            k = j
            while k < n - 1 and nz[k + 1] == nz[k] and fr[k + 1] >= fr[k]:
                k += 1
            if t[k] - t[i] >= quiet_s:
                if int(nz[i]) > base_n:
                    out.append((t0, t[i], int(nz[i]) - base_n, (int(acc[i]) - base_h) & M, qb))
                base_n, base_h, t0, qb = int(nz[k]), int(acc[k]), t[k], t[k] - t[i]
            j = k
        i = j
    if int(nz[-1]) > base_n:
        out.append((t0, t[-1], int(nz[-1]) - base_n, (int(acc[-1]) - base_h) & M, qb))
    return out


def timeline(r, tracks):
    """tracks: dict name -> rawtrack. Lines: time, length, where it is."""
    lines = []
    for a, b, k, h, qb in pieces(r):
        where = "?"
        for name, tr in tracks.items():
            o = locate(tr, k, h)
            if o is not None:
                where = f"{name} @{o/88200:.3f}-{(o+k)/88200:.3f} s"
                break
        q = f"[quiet {qb*1000:.0f} ms] " if qb else ""
        lines.append(f"  {q}{a:7.3f}-{b:7.3f} s  {k:7d} nz  {where}")
    return lines
