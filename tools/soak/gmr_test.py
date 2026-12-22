"""The play-at-track-start race through the main gmrender, traced on the wire.

usage: gmr_test.py X1_OID Y_OID DELAY X1.raw Y.raw [TRACE_S]
Starts `spdifmon --trace` on the board, plays X1 via UPnP, sends Y after
DELAY s, stops after the trace, then checks the wire: after the last quiet
record before Y, do the non-zero samples on the wire start with exactly Y's
first samples? If not, how many extra samples precede Y and which X1 samples
they are. X1.raw / Y.raw: raw S24_LE stereo of (a prefix of) the tracks.
"""
import os, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from dlna import url_of
from trace_an_lib import rawtrack, load_trace, timeline

BOARD = "petalinux@192.168.1.47"
CTL = f"http://192.168.1.47:{os.environ.get('GMR_PORT', '49494')}/upnp/control/rendertransport1"
AVT = "urn:schemas-upnp-org:service:AVTransport:1"


def soap(action, args):
    import html, urllib.request
    a = "".join(f"<{k}>{html.escape(str(v))}</{k}>" for k, v in [("InstanceID", 0)] + args)
    body = (f'<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
            f's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body>'
            f'<u:{action} xmlns:u="{AVT}">{a}</u:{action}></s:Body></s:Envelope>')
    r = urllib.request.Request(CTL, body.encode(), {"Content-Type": 'text/xml; charset="utf-8"',
                                                    "SOAPACTION": f'"{AVT}#{action}"'})
    return urllib.request.urlopen(r, timeout=10).read().decode()


def play(url):
    soap("SetAVTransportURI", [("CurrentURI", url), ("CurrentURIMetaData", "")])
    soap("Play", [("Speed", 1)])
if __name__ == "__main__":
    x1, y, delay = sys.argv[1], sys.argv[2], float(sys.argv[3])
    X1, Y = rawtrack(sys.argv[4]), rawtrack(sys.argv[5])
    TS = int(sys.argv[6]) if len(sys.argv) > 6 else 12

    ux1, uy = url_of(x1), url_of(y)
    tr = subprocess.Popen(["ssh", BOARD, f"sudo -n spdifmon --trace {TS}"],
                          stdout=subprocess.PIPE, text=True)
    time.sleep(1.8)
    play(ux1)
    time.sleep(delay)
    play(uy)
    out = tr.communicate()[0].split()
    soap("Stop", [])
    path = out[0]
    local = "/tmp/claude-1000/s/392626628097/scratchpad/" + os.path.basename(path)
    subprocess.run(["scp", "-q", f"{BOARD}:{path}", local], check=True)
    r = load_trace(local)
    print(os.path.basename(local))
    print("\n".join(timeline(r, {"X1": X1, "Y": Y})))
