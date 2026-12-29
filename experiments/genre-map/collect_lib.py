import http.client, json, os, threading, time, urllib.parse, urllib.request, urllib.error
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
# ListenBrainz and MusicBrainz want to know whom to write to; the others get the name only
UA = {"User-Agent": "genre-map/0.4 ( https://github.com/vincent290587/AudioOneOS )", "Content-Type": "application/json"}
ua = lambda url: UA if urllib.parse.urlsplit(url).hostname.endswith(("listenbrainz.org", "musicbrainz.org")) else {**UA, "User-Agent": "genre-map/0.4"}
LB = "https://api.listenbrainz.org/1"
BANDS = [("known", 0, 15), ("between", 15, 45), ("deep", 45, 90)]  # 0 is the most listened to
TAGS = ["classical","soundtrack","ambient","downtempo","folk","chanson","bossa nova","jazz","trip hop","dub","reggae","blues","soul","funk",
 "afrobeat","disco","hip hop","classic rock","progressive rock","punk","metal","pop","synth-pop","city pop","house","electro","techno","drum and bass",
 "alternative rock","indie rock","indie pop","indie folk","indietronica","dream pop","shoegaze","post-rock","art rock","britpop","madchester",
 "grunge","noise rock","stoner rock","emo","post-punk","new wave","gothic rock","industrial","psychedelic rock","garage rock"]
# countries added since (country.py), and the one being added
if os.path.exists("layout.json"): TAGS += [g for g in json.load(open("layout.json"))["g"] if g not in TAGS]
if os.environ.get("NEW_GENRE") and os.environ["NEW_GENRE"] not in TAGS: TAGS.append(os.environ["NEW_GENRE"])
class Later(Exception): """They stayed busy for longer than we wait."""
PAUSES = [5, 10, 30, 60, 120, 240, 480, 960, 1800, 1800, 1800]    # s, when they are busy (user); after these two hours it is enough for today
_one, _last, _sites = threading.RLock(), [-9.0], {}
def box_time():
    """The hours of the box's own questions (box/nightly.py): together we'd be too fast"""
    while 3 <= (t := time.localtime(time.time())).tm_hour < 5:
        print(time.strftime("%H:%M"), "the box asks now: waiting until 5", flush=True); time.sleep((5 - t.tm_hour) * 3600 - t.tm_min * 60 - t.tm_sec + 1)
def pace():
    """Their rule: never more than one call a second, all of ours together"""
    with _one: time.sleep(max(0, _last[0] + 1.1 - time.monotonic())); _last[0] = time.monotonic()
def fetch(url, body=None, headers={}, tries=None):
    """What a site says; None: it has nothing there (404). One request at a time.
    Busy (429, 5xx, no connection, a page for browsers instead of data) is no reason to
    insist: everything rests, longer each time, then goes on with the same question. Later
    if it lasts; what that site is asked after that fails at once."""
    site = urllib.parse.urlsplit(url).hostname
    with _one:
        n, shed, _s = 0, 0, _sites.setdefault(site, {"busy": 0, "fine": 0, "over": False})
        while True:
            if _s["over"]: raise Later(site + " is busy")
            if site.endswith("brainz.org"): box_time()
            pace(); wait = 0
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers={**ua(url), **headers}, data=None if body is None else json.dumps(body).encode()), timeout=40) as f:
                    b = f.read()
                    if "text/html" not in (f.headers.get("Content-Type") or ""):
                        if int(f.headers.get("X-RateLimit-Remaining") or 9) < 3: time.sleep(min(60, float(f.headers.get("X-RateLimit-Reset-In") or 2)) + .5)   # before they have to say no
                        _s["fine"] += 1
                        if _s["fine"] >= 30: _s["busy"] = 0     # really over, not just one that slipped through
                        return b
                    why = "a page for browsers"
            except urllib.error.HTTPError as e:
                if e.code == 404: return None
                if e.code != 429 and e.code < 500: raise
                if e.headers.get("X-RateLimit-Who") in ("global", "search-shed") and shed < 5:
                    shed += 1; time.sleep(5 * 2 ** shed); continue      # MusicBrainz is full and lets some in by chance: no reason to rest
                why = "HTTP %d" % e.code; t = e.headers.get("Retry-After") or e.headers.get("X-RateLimit-Reset-In") or ""; wait = float(t) if t.replace(".", "", 1).isdigit() else 0
            except (OSError, http.client.HTTPException) as e: why = type(e).__name__     # no connection, or a slow answer
            n += 1; _s["fine"] = 0
            if tries and n >= tries: return None            # nothing important
            if _s["busy"] >= len(PAUSES): _s["over"] = True; continue
            s = max(PAUSES[_s["busy"]], min(wait, 7200)); _s["busy"] += 1
            print(time.strftime("%H:%M"), site, "is busy (%s): resting %d s" % (why, s), flush=True); time.sleep(s)
def get(url, body=None, tries=None):
    """fetch, and None too if it can't be had"""
    try: return fetch(url, body, tries=tries)
    except (Later, urllib.error.HTTPError): return None
def radio(a):
    tag, (band, lo, hi) = a
    r = json.loads(get(LB + "/lb-radio/tags?" + urllib.parse.urlencode({"tag": tag, "pop_begin": lo, "pop_end": hi, "count": 100})) or b"[]")
    return tag, band, r
def metas(part): return json.loads(get(LB + "/metadata/recording/", {"recording_mbids": part, "inc": "artist release tag"}) or b"{}")
def ranks(m):
    """genre -> (level, rank) from the song's own, its album's and its artist's tags"""
    out = {}
    for lvl in ("recording", "release_group", "artist"):
        c = Counter()
        for t in (m.get("tag") or {}).get(lvl) or []: c[t["tag"].lower()] = max(c[t["tag"].lower()], t.get("count") or 0)
        for i, (t, n) in enumerate(c.most_common()):
            if n > 0: out.setdefault(t, []).append((lvl, i, n))
    return out
def gather(tags, known=()):
    """(songs, how many asked, how many answered): a hundred songs per genre and
    band of fame, by chance others each time. known: recordings to leave out"""
    with ThreadPoolExecutor(2) as ex: res = list(ex.map(radio, [(t, b) for t in tags for b in BANDS]))
    ids = sorted({x["recording_mbid"] for _, _, r in res for x in r} - set(known)); meta = {}
    with ThreadPoolExecutor(2) as ex:
        for m in ex.map(metas, [ids[i:i+250] for i in range(0, len(ids), 250)]): meta.update(m)
    pool = []
    for tag, band, r in res:
        for x in r:
            m = meta.get(x["recording_mbid"]); rel = (m or {}).get("release") or {}
            if m: pool.append({"g": tag, "b": band, "id": x["recording_mbid"], "t": m["recording"]["name"], "a": m["artist"]["name"], "aid": (m["artist"].get("artists") or [{}])[0].get("artist_mbid"), "al": rel.get("name", ""), "y": rel.get("year"), "c": rel.get("caa_id"), "r": rel.get("caa_release_mbid") or rel.get("mbid"), "tags": ranks(m)})
    return pool, len(ids), len(meta)
