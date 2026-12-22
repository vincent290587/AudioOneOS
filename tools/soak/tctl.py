import os, html, re, sys, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dlna import url_of
PORT = sys.argv[1]; CTL = f"http://192.168.1.47:{PORT}/upnp/control/rendertransport1"
AVT = "urn:schemas-upnp-org:service:AVTransport:1"
def soap(action, args):
    a = "".join(f"<{k}>{html.escape(str(v))}</{k}>" for k, v in [("InstanceID", 0)] + args)
    body = (f'<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
            f's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body>'
            f'<u:{action} xmlns:u="{AVT}">{a}</u:{action}></s:Body></s:Envelope>')
    r = urllib.request.Request(CTL, body.encode(), {"Content-Type": 'text/xml; charset="utf-8"', "SOAPACTION": f'"{AVT}#{action}"'})
    return urllib.request.urlopen(r, timeout=10).read().decode()
if sys.argv[2] == "play":
    soap("SetAVTransportURI", [("CurrentURI", url_of(sys.argv[3])), ("CurrentURIMetaData", "")]); soap("Play", [("Speed", 1)])
else:
    soap("Stop", [])
