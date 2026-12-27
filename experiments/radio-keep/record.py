#!/usr/bin/env python3
"""Records stations and what they say is on, to measure how the two fit.

    python3 record.py FOLDER MINUTES

FOLDER/ID.raw     the stream as it came
FOLDER/ID.arrive  "time bytes" once a second
FOLDER/ID.meta    a JSON line for every look at the station's song data that
                  differs from the one before: t (our clock), d"""
import json
import os
import sys
import threading
import time
import urllib.request

UA = {"User-Agent": "AudioOne/1.0"}
FIP = "https://api.radiofrance.fr/livemeta/pull/%d"
RP = "https://api.radioparadise.com/api/now_playing?chan=%d"
STATIONS = {
    "fipjazz": ("https://icecast.radiofrance.fr/fipjazz-hifi.aac?id=radiofrance", FIP % 65),
    "fip": ("https://icecast.radiofrance.fr/fip-hifi.aac?id=radiofrance", FIP % 7),
    "rp": ("https://stream.radioparadise.com/flac", RP % 0),
}


def get(url, timeout=20):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout)


def stream(folder, sid, url, end):
    n = 0
    with open(f"{folder}/{sid}.raw", "wb") as raw, open(f"{folder}/{sid}.arrive", "w") as arrive:
        while time.time() < end:
            try:
                with get(url) as r:
                    print(f"# connected {time.time():.2f} {n}", file=arrive, flush=True)
                    last = 0
                    while time.time() < end:
                        b = r.read1(65536)
                        if not b:
                            break
                        raw.write(b)
                        n += len(b)
                        if time.time() - last >= 1:
                            last = time.time()
                            print(f"{last:.2f} {n}", file=arrive, flush=True)
            except OSError as e:
                print(f"# {time.time():.2f} {e}", file=arrive, flush=True)
                time.sleep(3)


def meta(folder, sid, url, end):
    old = None
    with open(f"{folder}/{sid}.meta", "w") as f:
        while time.time() < end:
            try:
                t = time.time()
                with get(url) as r:
                    d = json.load(r)
                # "time" of Radio Paradise counts down: kept, but no change by itself
                key = json.dumps({k: v for k, v in d.items() if k != "time"}, sort_keys=True)
                if key != old:
                    old = key
                    print(json.dumps({"t": round(t, 2), "d": d}, ensure_ascii=False), file=f, flush=True)
            except (OSError, ValueError) as e:
                print(json.dumps({"t": round(time.time(), 2), "error": str(e)}), file=f, flush=True)
            time.sleep(5)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    folder, end = sys.argv[1], time.time() + 60 * float(sys.argv[2])
    os.makedirs(folder, exist_ok=True)
    ts = [threading.Thread(target=f, args=(folder, sid, url, end)) for sid, (s, m) in STATIONS.items() for f, url in ((stream, s), (meta, m))]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    print("done")
