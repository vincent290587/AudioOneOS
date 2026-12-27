#!/usr/bin/env python3
"""How well do the announced song times fit what is heard?

    /usr/bin/python3 -I measure.py FOLDER        (made by record.py; needs numpy, ffmpeg)

The clock of a moment in the stream is the time at which it reached us.
Prints for each station the common delay of the sound behind the announcement
and, per song change, how far the heard change is from that."""
import json
import subprocess
import sys

import numpy as np

SR, HOP = 16000, 1600          # features every 0.1 s


def features(path):
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"], stdout=subprocess.PIPE, check=True)
    x = np.frombuffer(p.stdout, np.int16).astype(np.float32) / 32768
    n = len(x) // HOP
    x = x[:n * HOP].reshape(n, HOP)
    level = 10 * np.log10((x ** 2).mean(1) + 1e-10)
    spec = np.abs(np.fft.rfft(x * np.hanning(HOP), axis=1)) ** 2
    edges = np.unique(np.geomspace(5, HOP // 2, 25).astype(int))
    bands = np.stack([spec[:, a:b].sum(1) for a, b in zip(edges, edges[1:])], 1)
    return level, 10 * np.log10(bands + 1e-6)


def novelty(bands, w=60):
    """How different the 6 s after a moment sound from the 6 s before."""
    c = np.vstack([np.zeros(bands.shape[1]), np.cumsum(bands, 0)])
    out = np.zeros(len(bands))
    i = np.arange(w, len(bands) - w)
    out[i] = np.abs((c[i + w] - c[i]) - (c[i] - c[i - w])).mean(1) / w
    return out


def edge(path, seconds):
    """Clock of audio second 0, had the whole recording come live (the stations
    send some seconds in advance when one connects)."""
    return float([l for l in open(path) if l[0] != "#"][-1].split()[0]) - seconds


def changes(path):
    """[(announced start, title)], each as the station gave it last: FIP moves a
    start by up to 12 s until the song is on. Radio Paradise counts down to the
    next one, which is sharper than when we happened to look."""
    out, end = {}, None
    for r in map(json.loads, open(path)):
        d = r.get("d") or {}
        for s in d.get("steps", {}).values():
            if s.get("embedType") == "song":
                out[s["title"]] = s["start"]
        if d.get("time") is not None:
            if end and d.get("title"):
                out[d["title"]] = end
            end = r["t"] + d["time"]
    return sorted((v, k) for k, v in out.items())


def main(folder):
    for sid in ("fipjazz", "fip", "rp"):
        level, bands = features(f"{folder}/{sid}.raw")
        nov, n = novelty(bands), len(level)
        smooth = np.convolve(level, np.ones(3) / 3, "same")
        zero = edge(f"{folder}/{sid}.arrive", n / 10)
        songs = [(a - zero, name) for a, name in changes(f"{folder}/{sid}.meta") if 60 < a - zero < n / 10 - 60]
        delays = np.arange(-30, 30, 0.1)
        score = [np.mean([nov[int((a + d) * 10) - 10:int((a + d) * 10) + 11].max() for a, _ in songs]) for d in delays]
        d = delays[int(np.argmax(score))]
        print(f"\n== {sid}: {len(songs)} changes, sound {d:+.1f} s after the announcement")
        for a, name in songs:
            c = int((a + d) * 10)
            lo, hi = max(0, c - 100), min(n, c + 101)
            peaks = sorted(((nov[i], i) for i in range(lo, hi) if nov[i] == nov[max(0, i - 30):i + 31].max()), reverse=True)[:2]
            q = lo + int(smooth[lo:hi].argmin())
            print(f"  {a + d:7.1f}  quietest {(q - c) / 10:+5.1f} ({level[q]:4.0f} dB)  sound changes " + ", ".join(f"{(i - c) / 10:+.1f} ({v:.0f})" for v, i in peaks) + f"  {name[:45]}")


main(sys.argv[1])
