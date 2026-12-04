"""Check the one family that survived the 11,520-variation hunt, with REAL start times.

    python -m kalshi_bot.cs2_dip

Family: esports whole-match market, some minutes after the real start, rest a buy order on
the underdog D cents under its price at that moment; once filled, rest a sell order higher
(or hold). The hunt timed "30 min in" from the market's closing time, which leaks how long
the match lasted. Here the clock is the real scheduled start from Polymarket's event page.
"""
from __future__ import annotations

import json
import re
import zlib
from collections import defaultdict

import numpy as np

from . import pair_maker as pm
from .mm import maker_fee

GAMES = {"cs2": "Counter-Strike", "lol": "League of Legends", "dota2": "Dota 2", "val": "Valorant"}


def run(tapes, start, mins, d, exit_, who, strict):
    """-> pnl or None (order not placed)."""
    t0 = start + mins * 60
    S = []
    for won, close, tr in tapes:
        a = np.array(tr, dtype=float)
        a = a[a[:, 0] < close - 30]
        k = int(np.searchsorted(a[:, 0], t0))
        if k == 0 or k >= len(a) or t0 - a[k - 1, 0] > 900:
            return None
        S.append((won, float(a[k - 1, 1]), a[k:, 1], a[k:, 3] > 0.5))
    if abs(S[0][1] + S[1][1] - 1) > 0.08:
        return None
    fav = 0 if S[0][1] >= S[1][1] else 1
    won, p0, price, ty = S[fav] if who == "favourite" else S[1 - fav]
    lv = round(p0 - d, 2)
    if lv < 0.02:
        return None
    q = 0.01 if strict else 0.0
    hit = (~ty) & (price <= lv - q + 1e-9)
    if not hit.any():
        return 0.0
    i = int(np.argmax(hit))
    c = lv + maker_fee(lv, 0.0)
    tgt = {"hold": None, "+10": lv + 0.10, "+20": lv + 0.20, "start": p0, "double": min(2 * lv, 0.95)}[exit_]
    if tgt is not None and tgt <= 0.98:
        h2 = ty[i + 1:] & (price[i + 1:] >= round(tgt, 2) + q - 1e-9)
        if h2.any():
            return round(tgt, 2) - c
    return (1.0 if won else 0.0) - c


def main():
    pm.load()
    start = json.load(open("data/es_start.json"))
    evs = {}
    for l in open("data/es_kalshi.jsonl"):
        r = json.loads(l)
        if re.search(r"-game\d$", r["slug"]):
            continue
        e = r["kalshi"][0]["event"]
        if e in pm.EVENTS and start.get(r["slug"]):
            evs[e] = (r["slug"].split("-")[0], start[r["slug"]])
    L = ["# Underdog dip-buying in esports matches on Kalshi, timed from the real start", "",
         f"{len(evs):,} whole-match markets with a real start time. Split in two halves by game.", "",
         "| Game | Who | Order placed | Buy | Exit | Queue | Games (A / B) | Filled | Profit per game: half A | half B | t: half A | t: half B | Return on money spent |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    out = []
    for game in ("cs2", "dota2", "lol", "val"):
        ge = [e for e, (g, _s) in evs.items() if g == game]
        for who in ("underdog", "favourite"):
            for mins in (0, 15, 30, 45, 60, 90, 120):
                for d in (0.05, 0.10, 0.15, 0.20):
                    for ex in ("hold", "+10", "+20", "start", "double"):
                        for strict in (False, True):
                            h = {0: [], 1: []}
                            cost = fills = 0
                            for e in ge:
                                r = run(pm.EVENTS[e]["mk"], evs[e][1], mins, d, ex, who, strict)
                                if r is None:
                                    continue
                                h[zlib.crc32(e.encode()) & 1].append(r)
                                fills += r != 0
                            if min(len(h[0]), len(h[1])) < 30:
                                continue
                            ta, tb = pm.tstat(h[0]), pm.tstat(h[1])
                            out.append((game, who, mins, d, ex, strict, len(h[0]), len(h[1]), fills, sum(h[0]) / len(h[0]) * 100, sum(h[1]) / len(h[1]) * 100, ta, tb))
    key = {(o[0], o[1], o[2], o[3], o[4]): {} for o in out}
    for o in out:
        key[(o[0], o[1], o[2], o[3], o[4])][o[5]] = o
    good = 0
    rows = []
    for k, v in key.items():
        if False in v and True in v:
            f, b = v[False], v[True]
            ok = min(f[11], f[12], b[11], b[12]) > 2
            good += ok
            rows.append((-(f[11] + f[12] + b[11] + b[12]), ok, f, b))
    rows.sort(key=lambda r: r[0])
    for _s, ok, f, b in rows[:40]:
        for o in (f, b):
            L.append(f"| {GAMES[o[0]]} | {o[1]} | {o[2]} min after start | {o[3]*100:.0f}c under | {o[4]} | {'back' if o[5] else 'front'} | {o[6]} / {o[7]} | {o[8]} | "
                     f"{o[9]:+.2f}c | {o[10]:+.2f}c | {o[11]:+.1f} | {o[12]:+.1f} | {'RELIABLE' if ok and not o[5] else ''} |")
    L.insert(4, f"Variations tried here: {len(rows)}. Reliable on both halves, front and back (t > 2 four times): {good}. Expected by luck: about {len(rows) * 0.0005:.1f}.\n")
    open("results/kalshi_cs2_dip.md", "w").write("\n".join(L) + "\n")
    print(L[4])
    for _s, ok, f, b in rows[:25]:
        print(f"{GAMES[f[0]]:<18} {f[1]:<9} +{f[2]:>3}min d={f[3]*100:.0f}c {f[4]:<6} n={f[6]}/{f[7]} fills={f[8]:>4} front {f[9]:+.2f}/{f[10]:+.2f}c t {f[11]:+.1f}/{f[12]:+.1f} | back {b[9]:+.2f}/{b[10]:+.2f}c t {b[11]:+.1f}/{b[12]:+.1f} {'RELIABLE' if ok else ''}")
    # the exact family from the hunt, by timing
    print()
    for mins in (0, 15, 30, 45, 60, 90, 120):
        v = key.get(("cs2", "underdog", mins, 0.15, "double"))
        if v:
            f, b = v[False], v[True]
            print(f"CS2 underdog 15c under, sell at double, +{mins:>3}min: n={f[6]+f[7]} fills={f[8]} front {f[9]:+.2f}/{f[10]:+.2f}c t {f[11]:+.1f}/{f[12]:+.1f} | back t {b[11]:+.1f}/{b[12]:+.1f}")


if __name__ == "__main__":
    main()
