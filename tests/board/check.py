#!/usr/bin/env python3
"""Check a running AudioOne from the PC (stdlib only; ffmpeg for FLAC).

    tests/board/check.py [--host IP] [GROUP...]      about 15 min
    tests/board/check.py --soak HOURS                overnight, see soak()

Groups (default: all but spotify):
  health    services, slots, clocks, temperature, screen, expiry dates
  trust     the monitor catches one altered sample; byte writes don't clear it
  perfect   bit-perfect UPnP playback per rate and depth, rate changes, DoP
  journeys  click to sound, screen, pause/resume, next, stop (audiolib)
  stress    impatient clicks; a new track right after a queue advance;
              another track chosen while one starts or is paused
  spotify   soloist-wirecheck; Spotify must be the active, paused device

Test tracks are quiet noise (-40 dBFS), served from this PC. The run refuses
to start while something plays, and stops at once if somebody takes over.
Results and, on a failure, the board's logs go to tests/board/results/.
Exit status: 0 all passed, 1 failures, 2 not run or interrupted.
"""
import argparse
import html
import http.server
import json
import os
import random
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import signals

M64 = signals.M64
AVT = "urn:schemas-upnp-org:service:AVTransport:1"
CLICK_TO_SOUND, SCREEN = 3.0, 2.0       # limits (s): agreed 2026-12-22, sound 1 -> 3 on 2026-12-23


class Fail(Exception):
    pass


class Skip(Exception):
    pass


class Interrupted(Exception):
    """Somebody uses the box: get out of the way."""


# ------------------------------------------------------- files we serve ---

class Files(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    files = {}          # path -> bytes, or {"gst": bytes, "other": bytes}

    def log_message(self, *a):
        pass

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        d = self.files.get(self.path)
        if isinstance(d, dict):
            # the player and the verifier get different files
            d = d["other" if "urllib" in self.headers.get("User-Agent", "") else "gst"]
        if d is None:
            self.send_error(404)
            return
        m = re.match(r"bytes=(\d+)-(\d*)$", self.headers.get("Range", ""))
        a, b = 0, len(d) - 1
        if m:
            a = int(m[1])
            b = min(b, int(m[2])) if m[2] else b
            if a > b:
                self.send_error(416)
                return
        self.send_response(206 if m else 200)
        if m:
            self.send_header("Content-Range", f"bytes {a}-{b}/{len(d)}")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Type", mime(self.path))
        self.send_header("Content-Length", str(b - a + 1))
        self.end_headers()
        if self.command == "GET":
            try:
                self.wfile.write(d[a:b + 1])
            except OSError:
                pass


def mime(path):
    return "audio/flac" if path.endswith(".flac") else "audio/wav"


class Sig:
    """A test track: its URL and what the wire must add up for it."""
    made = {}

    def __init__(self, name, samples, rate, bits, kind="flac", player_gets=None):
        self.name, self.rate, self.bits = name, rate, bits
        self.seconds = len(samples) / 2 / rate
        self.sum, self.n = signals.wire_hash(samples, bits)
        self.path = f"/{name}.{kind}"

        def enc(s):
            w = signals.wav(s, rate, bits)
            return signals.flac(w, bits) if kind == "flac" else w
        data = enc(samples)
        Files.files[self.path] = data if player_gets is None else \
            {"gst": enc(player_gets), "other": data}
        self.samples = samples


def tone(seed, seconds, rate, bits, kind="flac"):
    k = (seed, seconds, rate, bits, kind)
    if k not in Sig.made:
        # the length is part of the name: 2.5 s of tone 1 once replaced its 10 s
        Sig.made[k] = Sig(f"check-{rate}-{bits}-{seed}-{seconds * 1000:.0f}ms", signals.noise(*k[:4]), rate, bits, kind)
    return Sig.made[k]


# ---------------------------------------------------------------- board ---

# The box's address comes from DHCP; its key is filed under the first one it had.
SSH_OPTS = ["-o", "BatchMode=yes", "-o", "HostKeyAlias=192.168.1.47"]


class Board:
    def __init__(self, host):
        # by address: gmrender's libupnp drops requests whose Host header is a name
        self.host = host = socket.gethostbyname(host)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect((host, 9))
            self.me = s.getsockname()[0]
        self.http = http.server.ThreadingHTTPServer((self.me, 0), Files)
        self.http.handle_error = lambda *a: None    # the player hung up: normal
        self.http.daemon_threads = True
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.base = f"http://{self.me}:{self.http.server_port}"
        self.ours = set()           # URLs we (or audiolib for us) started
        self.plays, self.titles = 0, {}

    def ssh(self, cmd, timeout=60, check=True):
        r = subprocess.run(["ssh", *SSH_OPTS, "-o", "ConnectTimeout=8",
                            f"petalinux@{self.host}", cmd], capture_output=True,
                           text=True, timeout=timeout)
        if check and r.returncode:
            raise Fail(f"ssh: {cmd[:60]}: {r.stderr.strip()[-200:]}")
        return r.stdout

    def api(self, path, body=None, timeout=20):
        req = urllib.request.Request(
            f"http://{self.host}{path}", None if body is None else json.dumps(body).encode(),
            {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)

    def soap(self, action, *args, timeout=10):
        a = "".join(f"<{k}>{html.escape(str(v))}</{k}>" for k, v in (("InstanceID", 0),) + args)
        body = ('<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/'
                'envelope/" s:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body>'
                f'<u:{action} xmlns:u="{AVT}">{a}</u:{action}></s:Body></s:Envelope>')
        req = urllib.request.Request(
            f"http://{self.host}:49494/upnp/control/rendertransport1", body.encode(),
            {"Content-Type": 'text/xml; charset="utf-8"', "SOAPACTION": f'"{AVT}#{action}"'})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read().decode("utf-8", "replace")

    def field(self, action, name):
        m = re.search(rf"<{name}>(.*?)</{name}>", self.soap(action), re.S)
        return html.unescape(m[1]) if m else ""

    def state(self):
        return self.field("GetTransportInfo", "CurrentTransportState")

    def url(self, sig):
        return self.base + sig.path

    def set_uri(self, sig, which="Current", action="SetAVTransportURI"):
        u = self.url(sig)
        self.ours.add(u)
        # a new title each time, so an old verdict is never taken for this one
        self.plays += 1
        title = self.titles[sig.name] = f"{sig.name} #{self.plays}"
        t = int(sig.seconds)
        meta = ('<DIDL-Lite xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/" '
                'xmlns:dc="http://purl.org/dc/elements/1.1/" '
                'xmlns:upnp="urn:schemas-upnp-org:metadata-1-0/upnp/"><item id="1" parentID="0" '
                f'restricted="1"><dc:title>{title}</dc:title>'
                '<upnp:class>object.item.audioItem.musicTrack</upnp:class>'
                f'<res protocolInfo="http-get:*:{mime(sig.path)}:*" '
                f'duration="{t // 3600}:{t // 60 % 60:02}:{t % 60:02}">{u}</res></item></DIDL-Lite>')
        self.soap(action, (which + "URI", u), (which + "URIMetaData", meta))

    def play(self, sig):
        self.set_uri(sig)
        self.soap("Play", ("Speed", 1))

    def monitor(self):
        """spdifmon's status, one that is fresh."""
        m = self.api("/api/status").get("monitor") or {}
        if "acc" not in m:
            raise Fail(f"no S/PDIF monitor: {m.get('error', 'no status')}")
        return m

    def someone_else(self):
        """Who uses the box, or None. Paused counts: it is theirs."""
        hub = json.loads(self.ssh("cat /run/audiohub.json"))["current"]
        uri = self.field("GetMediaInfo", "CurrentURI")
        if hub not in (None, "upnp"):
            return hub
        if uri not in self.ours and self.state() in ("PLAYING", "PAUSED_PLAYBACK", "TRANSITIONING"):
            return "UPnP or radio: " + uri
        return None

    def guard(self):
        who = self.someone_else()
        if who:
            raise Interrupted(who)

    def rest(self, timeout=30):
        """Wait until the wire is silent: (sum, count) at rest."""
        last, end = None, time.monotonic() + timeout
        while time.monotonic() < end:
            m = self.monitor()
            cur = (int(m["acc"], 16), m["nz"], m["time"])
            if last and cur[2] > last[2]:
                if cur[:2] == last[:2]:
                    return cur[:2]
                last = cur
            elif not last:
                last = cur
            time.sleep(0.5)
        raise Fail(f"the wire is not silent after {timeout} s")

    def wait(self, what, test, timeout, every=0.3):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            r = test()
            if r:
                return r
            time.sleep(every)
        raise Fail(f"{what}: not within {timeout:g} s")

    def stop(self):
        try:
            self.soap("Stop")
        except OSError:
            pass

    def output_moves(self):
        """hw_ptr of the S/PDIF output advances."""
        out = self.ssh("f=/proc/asound/xlnxspdifsndcar/pcm0p/sub0/status; cat $f; sleep 0.4; cat $f")
        p = [int(x) for x in re.findall(r"hw_ptr\s*:\s*(\d+)", out)]
        return len(p) == 2 and p[1] != p[0]


def delta(a, b):
    return (b[0] - a[0]) & M64, b[1] - a[1]


# --------------------------------------------------------------- health ---

def health_system(b):
    s = b.api("/api/system")
    bad = [k for k, up in s["services"].items() if not up]
    if bad:
        raise Fail("not running: " + ", ".join(bad))
    if s["recovery"] or s["health"] != "good":
        raise Fail(f"slot {s['slot']}: health {s['health']}, recovery {s['recovery']}")
    if s["temp_c"] and s["temp_c"] > 80:
        raise Fail(f"{s['temp_c']} C")
    if s["data"]["free"] < 1 << 30:
        raise Fail("under 1 GB free on /data")
    if s["mem"]["available"] < 200 << 20:
        raise Fail("under 200 MB of memory available")
    ver = next((x["version"] for x in s["slots"] if x["bootname"] == s["slot"]), "?")
    return f"slot {s['slot']}, {ver}, {s['temp_c']} C, up {s['uptime'] // 3600} h"


def health_slots(b):
    s = b.api("/api/system")["slots"]
    bad = [x["bootname"] for x in s if x["boot_status"] != "good"]
    if len(s) != 2 or bad:
        raise Fail(f"slots not good: {bad or s}")
    return "A and B are good"


def health_clocks(b):
    c = b.monitor().get("clocks") or {}
    ppm = {k: c.get(k, {}).get("ppm") for k in ("cr45", "cr49")}
    if None in ppm.values() or max(map(abs, ppm.values())) > 60:
        raise Fail(f"oscillators off or missing: {ppm}")
    return f"CR45 {ppm['cr45']:+} ppm, CR49 {ppm['cr49']:+} ppm"


def health_screen(b):
    if not b.api("/api/system")["display"]:
        raise Fail("no framebuffer")
    log = b.ssh("sudo -n dmesg | grep -iE 'spi.*(time|fail)|fb.*(fail|error)' | tail -3", check=False)
    if log.strip():
        raise Fail("panel errors: " + log.strip())
    t = json.loads(b.ssh("cat /run/nowplaying.json; echo; "))["t"]
    age = float(b.ssh("date +%s")) - t
    if age > 15:
        raise Fail(f"nowplaying's view is {age:.0f} s old")
    return "panel up, view fresh"


def health_kernel(b):
    log = b.ssh("sudo -n dmesg | grep -E 'Oops|BUG:|Call trace|hung_task|I/O error|EXT4-fs error' "
                "| grep -vE 'I/O error,? (on )?dev sr[0-9]' | tail -5", check=False).strip()
    if log:
        raise Fail(log)
    return "no kernel errors"


def health_caretaker(b):
    """It runs, everything it looks after answers, and it had nothing to
    repair since this check began."""
    c = b.api("/api/system").get("caretaker")
    if not c or c["age"] > 30:
        raise Fail("the caretaker isn't running")
    bad = [f"{n}: {s['why']}" for n, s in c["services"].items() if s["why"] or not s["ok"]]
    if bad or c["attention"]:
        raise Fail("; ".join(bad + c["attention"]))
    n = {k: c["totals"]["count"].get(k, 0) for k in ("restart", "reboot", "unexpected restarts")}
    first, b.care = getattr(b, "care", n), n
    more = {k: n[k] - first.get(k, 0) for k in n if n[k] > first.get(k, 0)}
    if more:
        raise Fail(f"it had to act: {more}")
    return f"{len(c['services'])} services answer, nothing repaired"


def health_expiry(b):
    s = b.api("/api/system")
    days = {}
    for name, d in (("Soloist", s.get("spotify")), ("Spotify link", s.get("spotify_playlist"))):
        if d and d.get("expires"):
            days[name] = int((d["expires"] - time.time()) // 86400)
    soon = {k: v for k, v in days.items() if v < 21}
    if soon:
        raise Fail("expires soon: " + ", ".join(f"{k} in {v} days" for k, v in soon.items()))
    return ", ".join(f"{k}: {v} days left" for k, v in days.items()) or "nothing installed"


# ------------------------------------------------- playing and checking ---

def play_exact(b, sigs, want=None):
    """Play sigs gaplessly from silence; the wire must carry exactly them.
    want: a signal to compare with instead (the negative control)."""
    b.guard()
    b.stop()
    base = b.rest()
    b.play(sigs[0])
    rates = []
    for i, s in enumerate(sigs):
        if i + 1 < len(sigs):
            b.wait("start", lambda: b.state() == "PLAYING", 10)
            b.set_uri(sigs[i + 1], "Next", "SetNextAVTransportURI")

        def seen():
            m = b.monitor()
            return m if (m.get("nominal") == s.rate and m.get("locked")
                         and m["nz"] > base[1]) else None
        t = sum(x.seconds for x in sigs[:i]) if i else 0
        rates.append(b.wait(f"{s.rate} Hz on the wire", seen, t + 20))
        if i + 1 < len(sigs):
            u = b.url(sigs[i + 1])
            b.wait("next track", lambda: b.field("GetMediaInfo", "CurrentURI") == u
                   or b.field("GetPositionInfo", "TrackURI") == u, s.seconds + 20)
    b.wait("end of playback", lambda: b.state() == "STOPPED", sigs[-1].seconds + 25)
    got = delta(base, b.rest())
    ref = want or sigs
    exp = (sum(s.sum for s in ref) & M64, sum(s.n for s in ref))
    if got != exp:
        raise Fail(f"MISMATCH: {got[1] - exp[1]:+d} non-zero samples, sum {got[0]:016x} "
                   f"instead of {exp[0]:016x}")
    for m, s in zip(rates, sigs):
        if m.get("announced_ok") is False:
            raise Fail(f"channel status announces {m['announced']} at {s.rate} Hz")
    return rates


def verdict(b, title, timeout=40):
    """spdifmon's own verdict on a track."""
    def look():
        m = b.monitor()
        for k in ("last", "track"):
            v = m.get(k) or {}
            if v.get("title") == title and v.get("state") in (
                    "verified", "mismatch", "incomplete", "n/a"):
                return v
    return b.wait(f"a verdict on {title}", look, timeout, 0.7)


def exact(*spec, kind="flac"):
    def run(b):
        sigs = [tone(i + 1, 10, r, bits, kind) for i, (r, bits) in enumerate(spec)]
        play_exact(b, sigs)
        if len(sigs) == 1:
            v = verdict(b, b.titles[sigs[0].name])
            if v["state"] != "verified":
                raise Fail(f"the wire is right, but spdifmon says {v['state']}: {v.get('reason')}")
        return f"{sum(s.n for s in sigs)} samples, first to last"
    return run


def gapless_soak(b, rounds=9):
    """Short gapless pairs of varying length: the end of a track used to be
    cut now and then, by where the last ALSA period fell."""
    rates = ((44100, 16), (96000, 24), (192000, 24))
    for n in range(rounds):
        a, z = ((0, 1), (1, 2), (2, 1))[n % 3]
        play_exact(b, [tone(40 + (n + i) % 5, 2.5 + (n + i) % 5 * .013, *rates[k])
                       for i, k in enumerate((a, z))])
    return f"{rounds} rate changes, nothing lost"


def gapless_chain(b):
    """Many rate changes in one go: a clock a little off at each one used to
    add up, until the end of a track was cut (and, one time in 50, the clock
    jumped and the start of the next track was dropped)."""
    rates = ((44100, 16), (96000, 24), (192000, 24))
    play_exact(b, [tone(40 + i % 5, 1.8 + i % 5 * .013, *rates[k])
                   for i, k in enumerate((2, 1, 2, 1, 0, 1) * 4)])
    return "24 tracks, 23 rate changes, nothing lost"


def perfect_dop(b):
    s = Sig("check-dop64", signals.dop(8), 176400, 24, "wav")
    m = play_exact(b, [s])[0]
    if not m["dop"]:
        raise Fail("the DoP markers were not seen on the wire")
    return "DSD64 markers and data intact"


def perfect_resume(b):
    """The channel status must survive a restart without a close (kernel 0009)."""
    s = tone(5, 10, 96000, 24)
    b.guard()
    b.play(s)
    b.wait("sound", lambda: b.monitor().get("nominal") == s.rate, 10)
    for _ in range(2):
        b.soap("Pause")
        time.sleep(0.5)
        b.soap("Play", ("Speed", 1))
        time.sleep(2.5)
        m = b.monitor()
        if not m.get("announced_ok") or (m.get("announced") or {}).get("bits") != 24:
            raise Fail(f"after a resume the channel status is {m.get('channel_status')}")
    b.stop()
    return "rate and word length still announced"


# ---------------------------------------------------------------- trust ---

def trust_altered(b):
    """The player gets a file one LSB off in one sample, spdifmon the
    original: both our comparison and spdifmon must notice."""
    good = signals.noise(77, 10, 44100, 24)
    s = Sig("check-altered", good, 44100, 24, player_gets=signals.alter(good))
    try:
        play_exact(b, [s])
    except Fail as e:
        if "MISMATCH" not in str(e):
            raise
        if "+0 non-zero" not in str(e):
            raise Fail(f"more than the one sample differs: {e}")
    else:
        raise Fail("one altered sample went unnoticed")
    v = verdict(b, b.titles[s.name])
    if v["state"] != "mismatch":
        raise Fail(f"spdifmon says {v['state']} for an altered track")
    return "1 LSB in 1 of 882000 samples is caught, twice"


def trust_bytes(b):
    """A byte store to CTRL must not clear the counters (audio_fpga 2543bae)."""
    before = b.rest()
    if not before[1]:
        raise Skip("nothing counted yet")
    for _ in range(20):
        b.ssh("sudo -n devmem 0x43C90009 8 0; sudo -n devmem 0x43C9000A 8 0")
    if b.rest()[1] < before[1]:
        raise Fail("byte writes clear spdif_mon: the bundle has an FPGA image older than 2543bae")
    return "40 byte writes ignored"


# ------------------------------------------------------------- journeys ---

# On the board: POST the click, then watch the output's hw_ptr every 10 ms and
# nowplaying's view. Prints the seconds to sound (plus the 200 ms preroll)
# and to the new title.
CLICK = r'''
import json,sys,time,urllib.request
body,title=json.loads(sys.argv[1]),sys.argv[2]
P="/proc/asound/xlnxspdifsndcar/pcm0p/sub0/"
def rd(p):
    try: return open(p).read()
    except OSError: return ""
def owner():
    s=rd(P+"status")
    if "RUNNING" not in s: return None
    d=dict(l.split(":",1) for l in s.splitlines() if ":" in l)
    d={k.strip():v.strip() for k,v in d.items()}
    return d.get("trigger_time"),int(d.get("hw_ptr",0))
old=owner(); t0=time.monotonic()
r=urllib.request.Request("http://127.0.0.1/api/play",json.dumps(body).encode(),{"Content-Type":"application/json"})
import threading
threading.Thread(target=lambda:urllib.request.urlopen(r,timeout=30).read(),daemon=True).start()
snd=scr=None
while time.monotonic()-t0<12 and (snd is None or scr is None):
    o=owner()
    if snd is None and o and o[1]>0 and (old is None or o[0]!=old[0]): snd=time.monotonic()-t0+0.2
    if scr is None:
        try:
            if json.loads(rd("/run/nowplaying.json")).get("title")==title: scr=time.monotonic()-t0
        except ValueError: pass
    time.sleep(0.01)
print(json.dumps([snd,scr]))
'''


def click(b, container, it):
    import shlex
    out = b.ssh(f"python3 -c {shlex.quote(CLICK)} "
                f"{shlex.quote(json.dumps({'container': container, 'item': it['id']}))} "
                f"{shlex.quote(it['title'])}")
    b.ours.add(b.field("GetMediaInfo", "CurrentURI"))
    return json.loads(out)


_albums = []


def album(b, n=3):
    """A random album of the library with at least n lossless tracks."""
    if not _albums:
        _albums.extend(c["id"] for c in b.api("/api/browse?id=1$7")["containers"])
    for a in random.sample(_albums, len(_albums)):
        items = [i for i in b.api("/api/browse?id=" + urllib.parse.quote(a))["items"]
                 if "flac" in i["mime"]]
        if len(items) >= n:
            return a, items
        _albums.remove(a)       # mostly MP3: don't ask again
    raise Skip("no album with enough FLAC tracks found")


def journey_click(b):
    sound, screen = [], []
    for _ in range(5):
        b.guard()
        a, items = album(b)
        s, v = click(b, a, random.choice(items))
        if s is None or v is None:
            raise Fail(f"no {'sound' if s is None else 'new title'} within 12 s of a click")
        sound.append(s)
        screen.append(v)
        time.sleep(3)
    msg = f"sound {max(sound):.2f} s, screen {max(screen):.2f} s (worst of 5)"
    if max(sound) > CLICK_TO_SOUND or max(screen) > SCREEN:
        raise Fail(f"{msg}; limits {CLICK_TO_SOUND:g} / {SCREEN:g} s")
    return msg


def journey_controls(b):
    b.guard()
    a, items = album(b)
    click(b, a, items[0])
    b.wait("queue", lambda: b.api("/api/status")["queue"]["length"] >= len(items), 15)
    b.api("/api/control", {"action": "pause"})
    b.wait("pause", lambda: b.state() == "PAUSED_PLAYBACK", 3)
    time.sleep(1)
    if b.output_moves():
        raise Fail("paused, but the output still runs")
    b.api("/api/control", {"action": "resume"})
    b.wait("resume", lambda: b.output_moves(), 4)
    b.api("/api/control", {"action": "next"})
    b.wait("next track", lambda: b.api("/api/status")["queue"]["pos"] == 1, 4)
    b.ours.add(b.field("GetMediaInfo", "CurrentURI"))
    b.wait("sound after next", lambda: b.output_moves(), 5)
    b.api("/api/control", {"action": "stop"})
    b.wait("stop", lambda: b.state() == "STOPPED", 4)
    b.rest(15)
    return "pause, resume, next and stop do what they say"


# --------------------------------------------------------------- stress ---

def alive(b, what):
    try:
        st = b.state()
    except OSError as e:
        raise Fail(f"gmrender doesn't answer after {what}: {e}")
    if st == "PLAYING":
        b.wait(f"moving output after {what}", b.output_moves, 6)


def stress_clicks(rounds):
    def run(b):
        """Overlapping plays: gmrender hung here before kernel patch 0008."""
        sigs = [tone(i, 10, r, bits) for i, (r, bits) in
                enumerate(((44100, 16), (96000, 24), (48000, 24)), 1)]
        for n in range(rounds):
            if n % 10 == 0:
                b.guard()
            errs = []

            def go(s, d):
                time.sleep(d)
                try:
                    b.play(s)
                except OSError as e:
                    errs.append(repr(e))
            th = [threading.Thread(target=go, args=(random.choice(sigs), random.uniform(0, .4)))
                  for _ in range(random.randint(2, 4))]
            [t.start() for t in th]
            [t.join() for t in th]
            # a refused play ("busy") is an answer; no answer is the hang
            errs = [e for e in errs if "HTTPError" not in e]
            if errs:
                raise Fail(f"burst {n + 1}: {errs[0]}")
            time.sleep(random.uniform(.3, 2))
            alive(b, f"burst {n + 1}")
        b.stop()
        play_exact(b, [sigs[0]])
        return f"{rounds} bursts, then a bit-perfect track"
    return run


def stress_race(b):
    """X ends, X+1 starts, a second later the listener plays Y: Y must come
    out whole, after silence, and what was heard of X+1 is its beginning."""
    x, x1, y = tone(1, 10, 44100, 16), tone(2, 10, 44100, 16), tone(3, 10, 44100, 16)
    for d in (0.5, 1.0, 1.0, 1.3):
        b.guard()
        b.stop()
        base = b.rest()
        b.play(x)
        b.wait("start", lambda: b.state() == "PLAYING", 10)
        b.wait("the end of X", lambda: b.state() == "STOPPED", 25, 0.05)
        b.play(x1)
        time.sleep(d)
        b.play(y)
        v = verdict(b, b.titles[y.name])
        b.wait("end", lambda: b.state() == "STOPPED", 25)
        got = delta(base, b.rest())
        k = got[1] - x.n - y.n
        part = signals.wire_hash(x1.samples[:k], 16) if 0 <= k <= x1.n else None
        if part is None or (got[0] - x.sum - y.sum) & M64 != part[0]:
            raise Fail(f"{d} s: the wire is not X + the start of X+1 + Y ({k:+d} samples)")
        if v["state"] != "verified":
            raise Fail(f"{d} s: Y {v['state']} ({v.get('reason')}): spliced?")
    return "4 races clean"


def stress_album(b):
    """Track after track, as in an album: each starts, and starts once (the
    output opened twice let the first milliseconds out twice, or stopped)."""
    sigs = [tone(i, 2.5, 44100, 16) for i in (1, 2, 3, 4)]
    trace = "| sudo -n tee /sys/module/snd_soc_xlnx_spdif/parameters/trace"
    # the S/PDIF driver's trace: one "startup" line per open, [0] = playback
    opened = "cat /var/log/messages.0 /var/log/messages 2>/dev/null | grep -c 'spdif startup: .*[[]0]' || true"
    b.guard()
    b.stop()
    base = b.rest()
    b.ssh("echo Y " + trace)
    try:
        before = int(b.ssh(opened))
        for i in range(12):
            b.play(sigs[i % 4])
            t = time.monotonic()
            b.wait("the end of the track", lambda: b.state() == "STOPPED", 20, 0.05)
            if time.monotonic() - t < 2:
                raise Fail(f"track {i + 1} did not play")
        got = delta(base, b.rest())
        n = int(b.ssh(opened)) - before
    finally:
        b.ssh("echo N " + trace)
    exp = 3 * sum(s.sum for s in sigs) & M64, 3 * sum(s.n for s in sigs)
    if got != exp:
        raise Fail(f"the wire is not the 12 tracks ({got[1] - exp[1]:+d} samples)")
    if n != 12:         # fewer: the trace isn't seen, so this proves nothing
        raise Fail(f"12 tracks opened the output {n} times")
    return "12 tracks, each started once"


def stress_choice(b):
    """The listener changes their mind: the track shown must be the one that
    plays, also when the first was paused or still starting."""
    x, y = tone(1, 10, 44100, 16), tone(2, 10, 96000, 24)
    bad = []
    for d in (0.0, 0.02, 0.05, 0.15, None):
        b.guard()
        b.stop()
        b.rest()
        b.play(x)
        if d is None:
            b.wait("start", b.output_moves, 10)
            b.soap("Pause")
            b.wait("pause", lambda: b.state() == "PAUSED_PLAYBACK", 5)
            time.sleep(1)
        else:
            time.sleep(d)
        b.play(y)
        v = verdict(b, b.titles[y.name])
        if v["state"] != "verified":
            bad.append(f"{'paused' if d is None else f'{d} s'}: {v['state']}")
    if bad:
        raise Fail("another track than the one shown? " + ", ".join(bad))
    return "5 second choices, each played whole"


def spotify(b):
    s = b.api("/api/system").get("spotify") or {}
    if not s.get("active") or s.get("status") != "paused":
        raise Skip("select AudioOne in the Spotify app and pause, then run this again")
    try:
        out = b.ssh("soloist-wirecheck 20", 120, check=False)
    finally:
        b.ssh("soloist-ctl pause", check=False)
    if "BIT-PERFECT" not in out:
        raise Fail(out.strip()[-300:])
    return "20 s bit-perfect"


GROUPS = {
    "health": [("services and slot", health_system), ("A/B slots", health_slots),
               ("clocks", health_clocks), ("screen", health_screen),
               ("kernel log", health_kernel), ("caretaker", health_caretaker),
               ("expiry dates", health_expiry)],
    "trust": [("altered sample is caught", trust_altered), ("byte writes", trust_bytes)],
    "perfect": [(f"{r / 1000:g} kHz / {n}-bit", exact((r, n)))
                for r, n in ((44100, 16), (44100, 24), (48000, 16), (48000, 24), (88200, 24),
                             (96000, 24), (176400, 24), (192000, 24))] +
               [("WAV 44.1 / 16", exact((44100, 16), kind="wav")),
                ("gapless 44.1/16 -> 96/24", exact((44100, 16), (96000, 24))),
                ("gapless 96/24 -> 192/24", exact((96000, 24), (192000, 24))),
                ("gapless, 9 short pairs", gapless_soak),
                ("gapless, a chain of 24", gapless_chain),
                ("DoP", perfect_dop), ("channel status after a pause", perfect_resume)],
    "journeys": [("click to sound and screen", journey_click), ("controls", journey_controls)],
    "stress": [("impatient clicks", stress_clicks(15)), ("end-of-track race", stress_race),
               ("second choice", stress_choice),
               ("track after track", stress_album)],
    "spotify": [("Spotify on the wire", spotify)],
}


# ------------------------------------------------------------------ run ---

class Run:
    def __init__(self, b):
        self.b = b
        self.dir = os.path.join(HERE, "results", time.strftime("%Y%m%d-%H%M%S"))
        os.makedirs(self.dir)
        self.rows = []

    def one(self, group, name, fn):
        t = time.time()
        try:
            state, text = "PASS", fn(self.b)
        except Skip as e:
            state, text = "SKIP", str(e)
        except Interrupted:
            raise
        except (Fail, OSError, subprocess.SubprocessError, KeyError, ValueError) as e:
            state, text = "FAIL", str(e) if isinstance(e, Fail) else repr(e)
            self.evidence(f"{len(self.rows):03d}-{group}")
        line = f"{state}  {group}: {name}: {text} ({time.time() - t:.0f} s)"
        print(time.strftime("%T"), line, flush=True)
        with open(os.path.join(self.dir, "summary.txt"), "a") as f:
            f.write(time.strftime("%F %T ") + line + "\n")
        self.rows.append(state)

    def evidence(self, tag):
        """What the board knew when it failed, with the wire captures."""
        for name, cmd in (
                ("log", "tail -400 /var/log/messages; sudo -n dmesg | tail -100"),
                ("state", "cat /run/audiohub.json /run/spdifmon.json; "
                          "cat /proc/asound/xlnxspdifsndcar/pcm0p/sub0/*; ps w")):
            try:
                out = self.b.ssh(cmd, check=False)
            except (OSError, subprocess.SubprocessError) as e:
                out = repr(e)
            with open(os.path.join(self.dir, f"{tag}-{name}.txt"), "w") as f:
                f.write(out)
        subprocess.run(["scp", "-qr", *SSH_OPTS,
                        f"petalinux@{self.b.host}:/run/spdifmon/captures",
                        os.path.join(self.dir, tag + "-captures")], capture_output=True)

    def done(self):
        n = {s: self.rows.count(s) for s in ("PASS", "FAIL", "SKIP")}
        print(f"\n{n['PASS']} passed, {n['FAIL']} failed, {n['SKIP']} skipped: {self.dir}")
        return 1 if n["FAIL"] else 0


def soak(run, hours):
    """Overnight: 150 click bursts, then random album tracks (each waits for
    spdifmon's verdict), with a race and a health check every hour."""
    end = time.time() + hours * 3600
    for name, fn in GROUPS["health"]:
        run.one("health", name, fn)
    run.one("stress", "impatient clicks", stress_clicks(150))

    def library(b):
        b.guard()
        # another album than the last: that one may just be moving on to the
        # very track we choose, and then there is no start to time
        for _ in range(5):
            a, items = album(b)
            if a != getattr(b, "last_album", None):
                break
        b.last_album = a
        short = [i for i in items if i["duration"][:4] in ("0:01", "0:02", "0:03", "0:04")]
        it = random.choice(short or items)
        snd, scr = click(b, a, it)
        h, m, s = (int(x) for x in it["duration"].split(":"))
        v = verdict(b, it["title"], h * 3600 + m * 60 + s + 60)
        # audiolib moves on to the album's next track a moment after the
        # verdict: that one is ours too, not somebody using the box
        end = time.monotonic() + 6
        while time.monotonic() < end:
            u = b.field("GetMediaInfo", "CurrentURI")
            if u and u not in b.ours:
                b.ours.add(u)
                break
            time.sleep(0.3)
        if v["state"] == "n/a":
            raise Skip(f"{it['title']}: {v.get('reason')}")
        if v["state"] != "verified":
            raise Fail(f"{it['id']} {it['title']}: {v['state']} ({v.get('reason')})")
        if snd is None or snd > CLICK_TO_SOUND or scr is None or scr > SCREEN:
            raise Fail(f"{it['title']}: bit-perfect, but slow: sound {snd}, screen {scr} s")
        return f"{it['title']}: sound {snd:.2f} s, screen {scr:.2f} s"
    hourly = 0
    while time.time() < end:
        if time.time() >= hourly:
            hourly = time.time() + 3600
            # the album is still playing: a UPnP Stop alone looks like the end
            # of the track to audiolib, which then plays the next one
            run.b.guard()
            run.b.api("/api/control", {"action": "stop"})
            run.one("stress", "end-of-track race", stress_race)
            run.one("stress", "second choice", stress_choice)
            run.one("stress", "track after track", stress_album)
            run.one("perfect", "gapless, a chain of 24", gapless_chain)
            for name, fn in GROUPS["health"][:1] + GROUPS["health"][4:6]:
                run.one("health", name, fn)
        run.one("soak", "library track", library)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("group", nargs="*", help=" ".join(GROUPS))
    p.add_argument("--host", default="audioone.local")
    p.add_argument("--soak", type=float, metavar="HOURS")
    a = p.parse_args()
    if set(a.group) - set(GROUPS):
        p.error("groups: " + " ".join(GROUPS))
    b = Board(a.host)
    silent = a.group == ["health"]
    try:
        who = None if silent else b.someone_else()
    except (OSError, Fail, subprocess.SubprocessError) as e:
        print("FAIL  the board or gmrender doesn't answer:", e)
        return 1
    if who:
        print(f"Not run: the box is in use ({who}). Stop playback first.")
        return 2
    run = Run(b)
    rc = 0
    try:
        if a.soak:
            soak(run, a.soak)
        else:
            for g in a.group or [g for g in GROUPS if g != "spotify"]:
                for name, fn in GROUPS[g]:
                    run.one(g, name, fn)
    except (Interrupted, KeyboardInterrupt) as e:
        print(f"Interrupted: {e or 'Ctrl-C'}; leaving the box alone.")
        rc = 2
    finally:
        if not silent and rc == 0:
            try:
                if not b.someone_else():
                    b.api("/api/control", {"action": "stop"})
            except (OSError, Fail, subprocess.SubprocessError):
                pass
    return run.done() or rc


if __name__ == "__main__":
    sys.exit(main())
