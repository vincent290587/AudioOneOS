#!/usr/bin/env python3
"""The liked songs of the listener's Spotify account, for the map: liked.json
(stays out of git).

    python3 liked.py start CLIENT_ID     prints Spotify's login page
    python3 liked.py finish 'ADDRESS'    the address the browser ended on

Read-only (user-library-read), and used once: no token is kept. The box's
own link to Spotify isn't touched. The address may be pasted back from any
computer: it is of no use without the key that `start` keeps here."""
import base64, hashlib, json, os, secrets, sys, time, urllib.error, urllib.parse, urllib.request
REDIRECT, KEY = "http://127.0.0.1:8888/callback", os.path.expanduser("~/.cache/genre-map-login.json")

def start(client):
    v, state = secrets.token_urlsafe(64)[:96], secrets.token_urlsafe(16)
    os.makedirs(os.path.dirname(KEY), exist_ok=True)
    with os.fdopen(os.open(KEY, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump({"client": client, "verifier": v, "state": state}, f)
    ch = base64.urlsafe_b64encode(hashlib.sha256(v.encode()).digest()).rstrip(b"=").decode()
    print("https://accounts.spotify.com/authorize?" + urllib.parse.urlencode({
        "client_id": client, "response_type": "code", "redirect_uri": REDIRECT, "state": state,
        "scope": "user-library-read", "code_challenge_method": "S256", "code_challenge": ch}))

def ask(req):
    for _ in range(6):
        try:
            with urllib.request.urlopen(req, timeout=20) as r: return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code != 429: sys.exit(f"Spotify said {e.code}: {e.read().decode('utf-8', 'replace')[:300]}")
            time.sleep(int(e.headers.get("Retry-After") or 3) + 1)
    sys.exit("Spotify is too busy")

def finish(address):
    k = json.load(open(KEY)); q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(address.strip()).query))
    if q.get("state") != k["state"] or not q.get("code"): sys.exit("not the address of this login: " + q.get("error", "run start again"))
    t = ask(urllib.request.Request("https://accounts.spotify.com/api/token", data=urllib.parse.urlencode({
        "grant_type": "authorization_code", "code": q["code"], "redirect_uri": REDIRECT,
        "client_id": k["client"], "code_verifier": k["verifier"]}).encode()))["access_token"]
    os.remove(KEY); out, off = [], 0
    while True:
        r = ask(urllib.request.Request(f"https://api.spotify.com/v1/me/tracks?limit=50&offset={off}", headers={"Authorization": "Bearer " + t}))
        for i in r["items"]:
            s = i.get("track") or i.get("item")
            if s and s.get("artists"):
                im = (s.get("album") or {}).get("images") or []
                out.append({"uri": s["uri"], "t": s["name"], "a": [a["name"] for a in s["artists"]], "al": s["album"]["name"],
                            "y": s["album"].get("release_date", "")[:4], "img": im[min(1, len(im) - 1)]["url"] if im else "", "at": i.get("added_at")})
        off += 50
        if not r.get("next"): break
    with os.fdopen(os.open("liked.json", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f: json.dump(out, f, ensure_ascii=False, indent=0)
    print(len(out), "liked songs,", len({s["a"][0] for s in out}), "artists")

if len(sys.argv) == 3 and sys.argv[1] in ("start", "finish"): (start if sys.argv[1] == "start" else finish)(sys.argv[2])
else: sys.exit(__doc__)
