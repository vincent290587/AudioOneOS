import json, os, time, urllib.request, urllib.error
UA = {"User-Agent": "genre-map-prototype/0.2", "Content-Type": "application/json"}
LB = "https://api.listenbrainz.org/1"
BANDS = [("known", 0, 15), ("between", 15, 45), ("deep", 45, 90)]  # 0 is the most listened to
TAGS = ["classical","soundtrack","ambient","downtempo","folk","chanson","bossa nova","jazz","trip hop","dub","reggae","blues","soul","funk",
 "afrobeat","disco","hip hop","classic rock","progressive rock","punk","metal","pop","synth-pop","city pop","house","electro","techno","drum and bass",
 "alternative rock","indie rock","indie pop","indie folk","indietronica","dream pop","shoegaze","post-rock","art rock","britpop","madchester",
 "grunge","noise rock","stoner rock","emo","post-punk","new wave","gothic rock","industrial","psychedelic rock","garage rock"]
# countries added since (country.py), and the one being added
if os.path.exists("layout.json"): TAGS += [g for g in json.load(open("layout.json"))["g"] if g not in TAGS]
if os.environ.get("NEW_GENRE") and os.environ["NEW_GENRE"] not in TAGS: TAGS.append(os.environ["NEW_GENRE"])
def get(url, body=None, tries=6):
    for i in range(tries):
        try:
            r = urllib.request.Request(url, headers=UA, data=None if body is None else json.dumps(body).encode())
            with urllib.request.urlopen(r, timeout=30) as f: return f.read()
        except urllib.error.HTTPError as e:
            if e.code == 404: return None
            time.sleep(float(e.headers.get("X-RateLimit-Reset-In") or 2) + .5)
        except OSError: time.sleep(2)
    return None
