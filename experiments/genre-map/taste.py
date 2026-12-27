#!/usr/bin/env python3
"""Whom the listeners of your artists also love: taste.json (out of git).

    python3 taste.py       goes on where it stopped; about 20 minutes at first

ListenBrainz is asked once for each artist of your liked songs. An artist
near many of them is near your taste: the settlers and the festival training
on the box go by that."""
import json, math, os, sys, threading, urllib.parse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, "box"); sys.dont_write_bytecode = True
from collect_lib import get, LB
from songs import key
KIN = "https://labs.api.listenbrainz.org/similar-artists/json?"
HOW = "session_based_days_7500_session_300_contribution_5_threshold_10_limit_100_filter_True_skip_30"


def kin(mbid):
    """[[artist's id, name]], the closest first; None: no answer."""
    r = get(KIN + urllib.parse.urlencode({"artist_mbids": mbid, "algorithm": HOW}), tries=3)
    return None if r is None else [[x["artist_mbid"], x["name"]] for x in json.loads(r)]


if __name__ == "__main__":
    likes = Counter(key(s["a"][0]) for s in json.load(open("liked.json"))); ids = {}
    for s in json.load(open("songs.json")): ids[key(s["a"])] = s["aid"]
    for a, v in json.load(open("mine_tags.json")).items():
        if v["mbid"]: ids[key(a)] = v["mbid"]
    have = json.load(open("kin.json")) if os.path.exists("kin.json") else {}
    todo = [k for k, _ in likes.most_common() if k in ids and k not in have]; lock = threading.Lock(); done = 0
    print(len(likes), "artists,", len(todo), "to ask about", flush=True)

    def one(k):
        global done
        r = kin(ids[k])
        with lock:
            if r is not None: have[k] = r
            done += 1
            if done % 40 == 0 or done == len(todo):
                json.dump(have, open("kin.json.new", "w"), ensure_ascii=False); os.replace("kin.json.new", "kin.json"); print(done, flush=True)
    with ThreadPoolExecutor(3) as ex: list(ex.map(one, todo))
    near, name, why = defaultdict(float), {}, defaultdict(list)
    for g, l in have.items():
        if g not in likes: continue
        for n, (i, a) in enumerate(l):
            k = key(a); w = (1 + math.log(likes[g])) * (1 - n / 140); near[k] += w; name[k] = (i, a); why[k].append((w, g))
    # not merely famous: what your artists share beyond what everybody hears
    l = sorted(near, key=lambda k: -near[k]); users = {}
    for i in range(0, len(l), 400):
        for p in json.loads(get(LB + "/popularity/artist", {"artist_mbids": [name[k][0] for k in l[i:i + 400]]}) or b"[]"): users[p["artist_mbid"]] = p.get("total_user_count") or 0
    out = {k: {"a": name[k][1], "mb": name[k][0], "near": round(near[k], 2), "users": users.get(name[k][0], 0), "why": [g for _, g in sorted(why[k], reverse=True)[:3]]} for k in l}
    json.dump(out, open("near.json", "w"), ensure_ascii=False)
    # for the box: how near and how famous, and what a tag says about the map's genres
    import mine
    say, _ = mine.learn(); broad = {"pop": .6, "indie rock": .62, "alternative rock": .72, "ambient": .8, "folk": .85}; tags = {}
    for t in {*say, *mine.ALIAS, *mine.TAGS}:
        w = {t: 2} if t in mine.TAGS else mine.ALIAS.get(t) or say.get(t, {}); w = {g: round(v * broad.get(g, 1), 2) for g, v in w.items() if v * broad.get(g, 1) > .1}
        if w: tags[t] = w
    json.dump({"near": {k: [v["near"], v["users"]] for k, v in out.items() if v["near"] > .8}, "tags": tags, "kin": {a: {b: round(v, 3) for b, v in l.items() if v > .05} for a, l in json.load(open("similar.json")).items()}}, open("taste.json", "w"), ensure_ascii=False)
    print(len(out), "artists near yours,", len(tags), "tags,", os.path.getsize("taste.json") // 1000, "KB")
