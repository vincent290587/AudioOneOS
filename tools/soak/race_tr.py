"""Reproduce the play-at-track-start race on a test gmrender (port 49500,
loopback hw:Loopback,0,7 S32LE/44.1k) and capture its output.

usage: race.py X_OID X1_OID Y_OID DELAY OUT_NAME
"""
import os, html, re, subprocess, sys, time, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dlna import url_of

BOARD = "petalinux@192.168.1.47"
CTL = "http://192.168.1.47:49500/upnp/control/rendertransport1"
AVT = "urn:schemas-upnp-org:service:AVTransport:1"
x, x1, y, delay, name = sys.argv[1], sys.argv[2], sys.argv[3], float(sys.argv[4]), sys.argv[5]


def soap(action, args):
    a = "".join(f"<{k}>{html.escape(str(v))}</{k}>" for k, v in [("InstanceID", 0)] + args)
    body = (f'<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
            f's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body>'
            f'<u:{action} xmlns:u="{AVT}">{a}</u:{action}></s:Body></s:Envelope>')
    r = urllib.request.Request(CTL, body.encode(), {"Content-Type": 'text/xml; charset="utf-8"',
                                                    "SOAPACTION": f'"{AVT}#{action}"'})
    return urllib.request.urlopen(r, timeout=10).read().decode()


def state():
    m = re.search(r"<CurrentTransportState>(\w+)<", soap("GetTransportInfo", []))
    return m.group(1) if m else None


def play(url):
    soap("SetAVTransportURI", [("CurrentURI", url), ("CurrentURIMetaData", "")])
    soap("Play", [("Speed", 1)])


def log(*a):
    print("%.3f %.3f" % (time.time() - T0, time.time()), *a, flush=True)


ux, ux1, uy = url_of(x), url_of(x1), url_of(y)
rec = subprocess.Popen(["ssh", BOARD, "/tmp/sampler.sh > /tmp/samp-" + name + ".txt & exec /tmp/pcmstat.sh 200 > /tmp/pcm-" + name + ".txt"])
time.sleep(1.5)
T0 = time.time()
log("REC started; play X", ux)
play(ux)
time.sleep(3)
while state() == "PLAYING":
    time.sleep(0.05)
log("X stopped ->", "play X1", ux1)
play(ux1)
time.sleep(delay)
log(f"after {delay}s: play Y", uy)
play(uy)
time.sleep(3)
while state() == "PLAYING":
    time.sleep(0.2)
log("Y stopped")
time.sleep(2)
subprocess.run(["ssh", BOARD, "pkill -f '[s]ampler.sh'; pkill -f '[p]cmstat.sh'"])
rec.wait()
log("REC stopped")
