import re, sys, urllib.request, html
CTL = "http://192.168.1.1:8200/ctl/ContentDir"
def url_of(oid):
    body = ('<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
            's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body>'
            '<u:Browse xmlns:u="urn:schemas-upnp-org:service:ContentDirectory:1">'
            f'<ObjectID>{html.escape(oid)}</ObjectID><BrowseFlag>BrowseMetadata</BrowseFlag><Filter>*</Filter>'
            '<StartingIndex>0</StartingIndex><RequestedCount>1</RequestedCount><SortCriteria></SortCriteria>'
            '</u:Browse></s:Body></s:Envelope>')
    req = urllib.request.Request(CTL, body.encode(), {"Content-Type": 'text/xml; charset="utf-8"',
          "SOAPACTION": '"urn:schemas-upnp-org:service:ContentDirectory:1#Browse"'})
    x = urllib.request.urlopen(req, timeout=20).read().decode()
    x = html.unescape(x)
    m = re.search(r"<res[^>]*>(http[^<]+)</res>", x)
    return m.group(1) if m else None
if __name__ == "__main__":
    print(url_of(sys.argv[1]))
