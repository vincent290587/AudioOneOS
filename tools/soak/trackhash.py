"""spdifmon's hash on the PC, with prefix sums.

Each non-zero sample s of channel c (as the 24-bit S/PDIF word w = s << (24 -
bits)) adds fmix32(w | c << 24) to a 64-bit sum. load(url) returns the
per-nonzero-sample hash values (in wire order: L, R, L, R ...) and their
cumulative sums, so the hash of any run of non-zero samples is a difference.
"""
import json, subprocess
import numpy as np

M64 = (1 << 64) - 1


def fmix32(h):
    h = h.astype(np.uint32)
    h ^= h >> np.uint32(16)
    h = (h * np.uint32(0x85EBCA6B)).astype(np.uint32)
    h ^= h >> np.uint32(13)
    h = (h * np.uint32(0xC2B2AE35)).astype(np.uint32)
    h ^= h >> np.uint32(16)
    return h


def probe_bits(url):
    out = subprocess.run(["ffprobe", "-v", "quiet", "-print_format", "json", "-show_streams", url],
                         capture_output=True, text=True, check=True).stdout
    st = json.loads(out)["streams"][0]
    b = int(st.get("bits_per_raw_sample") or 0) or (24 if "s32" in st.get("sample_fmt", "") else 16)
    return b, int(st["sample_rate"])


def load(url):
    bits, rate = probe_bits(url)
    fmt = "s16le" if bits == 16 else "s32le"
    raw = subprocess.run(["ffmpeg", "-v", "quiet", "-i", url, "-f", fmt, "-acodec",
                          "pcm_" + fmt, "-"], capture_output=True, check=True).stdout
    s = np.frombuffer(raw, dtype=np.int16 if bits == 16 else np.int32).astype(np.int64)
    if bits == 24:
        s >>= 8                     # s32le carries the 24-bit sample in the top bits
    w = (s << (24 - bits)) & 0xFFFFFF
    ch = np.arange(len(w)) & 1
    nz = w != 0
    hv = fmix32((w[nz] | (ch[nz] << 24)).astype(np.uint32)).astype(np.uint64)
    cs = np.concatenate([np.zeros(1, np.uint64), np.cumsum(hv, dtype=np.uint64)])   # wraps mod 2^64
    return {"bits": bits, "rate": rate, "n": int(nz.sum()), "h": int(cs[-1]),
            "hv": hv, "cs": cs, "frames": len(w) // 2}


def run_hash(t, a, b):
    """Hash of non-zero samples a..b-1 (indices into the non-zero list)."""
    return int((t["cs"][b] - t["cs"][a]) & np.uint64(M64))
