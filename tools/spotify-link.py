#!/usr/bin/env python3
"""Link AudioOne to your Spotify account, so starred songs go to the
playlist "AudioOne ★" (audiolib's SpotifyLink).

    tools/spotify-link.py CLIENT_ID [--host 192.168.1.47]

One-time setup, at developer.spotify.com/dashboard (logged in with your
Premium account): Create app; Redirect URI  http://127.0.0.1:8888/callback ;
API: Web API. Copy its Client ID (not secret; no secret is used: PKCE).

This opens Spotify's login page in your browser. Spotify sends the browser
back to http://127.0.0.1:8888 (this PC: Spotify allows plain http only on a
loopback address), the code is exchanged here for a refresh token, and the
token goes over ssh to the board (~/soloist/data/webapi.json, mode 0600). It
is never printed. The authorization lasts 180 days: run this again then (the
status page says when).
"""
import base64
import hashlib
import http.server
import json
import secrets
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import webbrowser

PORT = 8888
REDIRECT = f"http://127.0.0.1:{PORT}/callback"
SCOPES = "playlist-modify-private playlist-modify-public playlist-read-private"


def main():
    args = sys.argv[1:]
    host = "192.168.1.47"
    if "--host" in args:
        i = args.index("--host")
        host = args[i + 1]
        del args[i:i + 2]
    if len(args) != 1:
        sys.exit(__doc__)
    client_id = args[0].strip()

    verifier = secrets.token_urlsafe(64)[:96]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    url = "https://accounts.spotify.com/authorize?" + urllib.parse.urlencode({
        "client_id": client_id, "response_type": "code", "redirect_uri": REDIRECT,
        "state": state, "scope": SCOPES, "code_challenge_method": "S256",
        "code_challenge": challenge})

    got = {}

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.path).query))
            if not self.path.startswith("/callback"):
                self.send_response(404)
                self.end_headers()
                return
            got.update(q)
            ok = q.get("state") == state and "code" in q
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(("<h2>AudioOne: %s</h2>You can close this tab." % (
                "linked to Spotify" if ok else "failed: " + q.get("error", "bad answer"))).encode())

    srv = http.server.HTTPServer(("127.0.0.1", PORT), H)
    print("Opening Spotify's login page. If no browser opens, visit:\n  " + url)
    webbrowser.open(url)
    while not got:
        srv.handle_request()
    if got.get("state") != state or "code" not in got:
        sys.exit("authorization failed: %s" % got.get("error", "state mismatch"))

    body = urllib.parse.urlencode({
        "grant_type": "authorization_code", "code": got["code"], "redirect_uri": REDIRECT,
        "client_id": client_id, "code_verifier": verifier}).encode()
    req = urllib.request.Request("https://accounts.spotify.com/api/token", data=body,
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=20) as r:
        t = json.loads(r.read())
    if "refresh_token" not in t:
        sys.exit("no refresh token in Spotify's answer")

    data = json.dumps({"client_id": client_id, "refresh_token": t["refresh_token"],
                       "scope": t.get("scope", ""), "linked_at": int(time.time())})
    # keep the playlist id if the board already knows it
    cmd = ("umask 077; f=~/soloist/data/webapi.json; mkdir -p ~/soloist/data; "
           "old=$(python3 -c \"import json,sys; print(json.load(open(sys.argv[1])).get('playlist_id') or '')\" $f 2>/dev/null); "
           "python3 -c \"import json,sys; d=json.load(sys.stdin); d.update({'playlist_id': sys.argv[1]} if sys.argv[1] else {}); "
           "open(sys.argv[2] + '.new', 'w').write(json.dumps(d))\" \"$old\" $f && mv $f.new $f && chmod 600 $f")
    r = subprocess.run(["ssh", f"petalinux@{host}", cmd], input=data, text=True)
    if r.returncode:
        sys.exit("could not write the token to the board")
    print(f"Linked. The board adds starred songs to \"AudioOne ★\" within a minute "
          f"(existing stars included): see http://{host}/status")


if __name__ == "__main__":
    main()
