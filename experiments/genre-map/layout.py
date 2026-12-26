#!/usr/bin/env python3
"""Step 2: places the genres on a honeycomb so that those sharing artists
touch (simulated annealing on swaps). layout.json"""
import json, math, random, sys
if len(sys.argv) != 3 or sys.argv[2] != "--anew":
    sys.exit("This moves every genre. layout.json was completed by hand (place, number, colour): python3 layout.py 60 --anew")
from multiprocessing import Pool
S = json.load(open("similar.json")); T = sorted(S); N = len(T); COL, ROW = 11, 6
ALT = {"alternative rock","indie rock","indie pop","indie folk","indietronica","dream pop","shoegaze","post-rock","math rock","britpop","madchester","grunge","noise rock","stoner rock","emo","post-punk","gothic rock"}
M = {t: max(S[t].values()) for t in T}
tie = [[0 if a == b else .5 * (S[a][b] / M[a] + S[b][a] / M[b]) for b in T] for a in T]
top = {t: sorted(S[t], key=lambda k: -S[t][k])[:3] for t in T}; alt = [t in ALT for t in T]
kin = [[0] * N for _ in T]      # the three closest, more for the user's favourite
for i, t in enumerate(T):
    for k, n in enumerate(top[t]): kin[i][T.index(n)] += (.55, .3, .15)[k] * (1.8 if t == "alternative rock" else 1)
def xy(c): r, q = divmod(c, COL); return q + .5 * (r & 1), r * .866
C = COL * ROW; D = [[math.dist(xy(a), xy(b)) for b in range(C)] for a in range(C)]
mid = ((COL - .5) / 2, (ROW - 1) * .866 / 2)
def pair(i, j, d):
    w = tie[i][j]
    if d < 1.01: g = .7 * w ** .8 + kin[i][j] + kin[j][i] - (.10 if w < .05 else 0)     # strangers shouldn't touch
    else: g = -.10 * w * (d - 1)
    if alt[i] and alt[j]: g += .16 if d < 1.01 else -.012 * d
    return g
def run(seed):
    r = random.Random(seed); at = list(range(N)) + [-1] * (C - N); r.shuffle(at)
    edge = [-.05 * (((xy(c)[0] - mid[0]) / 5) ** 2 + ((xy(c)[1] - mid[1]) / 2.4) ** 2) for c in range(C)]
    def one(c, i, skip): return 0 if i < 0 else edge[c] + sum(pair(i, k, D[c][o]) for o, k in enumerate(at) if k >= 0 and o != c and o != skip)
    n = 40000
    for it in range(n):
        heat = .5 * (1 - it / n) ** 2 + .004; a, b = r.randrange(C), r.randrange(C); i, j = at[a], at[b]
        if a == b or i == j: continue
        old = one(a, i, b) + one(b, j, a); new = one(b, i, a) + one(a, j, b)
        if new > old or r.random() < math.exp((new - old) / heat): at[a], at[b] = j, i
    pos = {T[i]: c for c, i in enumerate(at) if i >= 0}
    tot = sum(pair(at[a], at[b], D[a][b]) for a in range(C) for b in range(a) if at[a] >= 0 and at[b] >= 0)
    return tot, pos
def kept(pos): w = [1, .7, .45]; return sum(w[i] for t in T for i, n in enumerate(top[t]) if D[pos[t]][pos[n]] < 1.01) / (sum(w) * N)
if __name__ == "__main__":
    with Pool(3) as ex: tot, pos = max(ex.imap_unordered(run, range(int(sys.argv[1]))), key=lambda x: x[0])
    P = {t: xy(c) for t, c in pos.items()}
    if P["techno"][0] < P["folk"][0]: P = {t: (COL - .5 - x, y) for t, (x, y) in P.items()}
    if P["metal"][1] < P["ambient"][1]: P = {t: (x, (ROW - 1) * .866 - y) for t, (x, y) in P.items()}
    json.dump({"alt": sorted(ALT), "g": P}, open("layout.json", "w"), indent=0)
    print("kinship kept %.0f %%" % (100 * kept(pos))); print("closest kin apart:", [(t, top[t][0]) for t in T if D[pos[t]][pos[top[t][0]]] > 1.01])
    for r in range(ROW):
        l = sorted((x, t) for t, (x, y) in P.items() if abs(y - r * .866) < .1); s = [" " * 11] * (COL * 2 + 1)
        print("".join(("      " if (r & 1) else "") + "").join([""]) + "  ".join(f"{x:.1f} {t}" for x, t in l))
