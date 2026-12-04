"""RandomGameBet's resting bids on Kalshi, but on ONE kind of team only: underdog or favourite.

    python -m kalshi_bot.rgb_sides

Same replay as kalshi_bot.rgb_style (bids follow the price, rest in both markets of the game,
real trade tape, maker fee, held to the end), except no pairing: every fill is judged on its
own and sorted by the price paid. Underdog = bought under 50c. Favourite = 50c or more.
The bot picks the distance under fair for each sport and side on half the games; the table
shows the other half.
"""
from __future__ import annotations

import bisect
import math
import zlib
from collections import defaultdict
from multiprocessing import Pool

from . import pair_maker as pm
from .mm import maker_fee

DS = (0.01, 0.02, 0.03, 0.04)
LAGS = (None, 1.0)
BANDS = [(0.04, 0.20), (0.20, 0.35), (0.35, 0.50), (0.50, 0.65), (0.65, 0.80), (0.80, 0.96)]
PER_TEAM = 20


def one(e):
    ev = pm.EVENTS[e]
    if len(ev["mk"]) != 2:
        return e, None
    q, qt, merged = [], [], []
    for i, (_w, close, tr) in enumerate(ev["mk"]):
        s, tb, ta = [], None, None
        for ts, price, _c, ty in tr:
            if ty:
                ta = price
            else:
                tb = price
            if tb is not None and ta is not None:
                s.append((ts, (tb + ta) / 2))
            if ts < close - 60:
                merged.append((ts, i, price, ty))
        q.append(s); qt.append([x[0] for x in s])
    merged.sort()
    win = 0 if ev["mk"][0][0] else 1
    out = defaultdict(lambda: [0.0, 0, 0.0])
    for lag in LAGS:
        fair = []
        for ts, i, _p, _y in merged:
            js = [(bisect.bisect_left(qt[k], ts) if lag is None else bisect.bisect_right(qt[k], ts - lag)) - 1 for k in (0, 1)]
            if js[0] < 0 or js[1] < 0 or ts - qt[0][js[0]] > 300 or ts - qt[1][js[1]] > 300:
                fair.append(None); continue
            m0, m1 = q[0][js[0]][1], q[1][js[1]][1]
            fair.append((m0 + 1 - m1) / 2 if abs(m0 + m1 - 1) <= 0.06 else None)
        for d in DS:
            for strict in (False, True):
                last, cnt = {}, defaultdict(int)
                for (ts, i, price, ty), f0 in zip(merged, fair):
                    if f0 is None:
                        continue
                    f_i = f0 if i == 0 else 1 - f0
                    if ty:
                        team = 1 - i
                        bid = math.floor(((1 - f_i) - d) * 100 + 1e-6) / 100
                        my = round(1 - bid, 2)
                        hit = (price > my + 1e-9) if strict else (price >= my - 1e-9)
                    else:
                        team = i
                        bid = math.floor((f_i - d) * 100 + 1e-6) / 100
                        my = bid
                        hit = (price < my - 1e-9) if strict else (price <= my + 1e-9)
                    if not hit:
                        continue
                    b = next((k for k, (lo, hi) in enumerate(BANDS) if lo <= bid < hi), None)
                    if b is None:
                        continue
                    key = (team, i, b)
                    minute = int(ts // 60)
                    if last.get(key) == minute or cnt[(team, b)] >= PER_TEAM:
                        continue
                    last[key] = minute; cnt[(team, b)] += 1
                    c = bid + maker_fee(my, ev["rate"])
                    o = out[(lag, d, strict, b)]
                    o[0] += (1.0 if team == win else 0.0) - c; o[1] += 1; o[2] += c
    return e, {k: tuple(v) for k, v in out.items()}


def agg(res, evs, lag, d, strict, bands):
    pnl, fills, cost = [], 0, 0.0
    for e in evs:
        p = 0.0
        for b in bands:
            v = res[e].get((lag, d, strict, b))
            if v:
                p += v[0]; fills += v[1]; cost += v[2]
        pnl.append(p)
    return dict(n=len(evs), pnl=sum(pnl), fills=fills, per=sum(pnl) / fills * 100 if fills else 0.0, ret=sum(pnl) / cost * 100 if cost else 0.0, t=pm.tstat(pnl))


def main():
    pm.load()
    with Pool(4) as p:
        res = {e: r for e, r in p.imap_unordered(one, list(pm.EVENTS), chunksize=20) if r is not None}
    groups = defaultdict(list)
    for e in res:
        groups[pm.EVENTS[e]["sport"]].append(e)
        groups["ALL SPORTS"].append(e)
    sides = {"UNDERDOG (under 50c)": (0, 1, 2), "FAVOURITE (50c and up)": (3, 4, 5)}
    name = {None: "fastest possible", 1.0: "1s to react"}
    L = ["# Resting bids on Kalshi: underdogs only, or favourites only", "",
         f"{len(res):,} two-team Kalshi games, every real trade. The bot picks the distance under fair on half the games; this is the other half.", "",
         "**WORKS = reliable profit (t > 2) even at the back of the line.**", "",
         "| Sport | Side | Speed | Games | Bot's pick | Fills (front) | Profit per fill: front | Return: front | t: front | Profit per fill: back | t: back | Verdict |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    board = []
    for sport, evs in groups.items():
        evs = sorted(evs, key=lambda e: zlib.crc32(e.encode()))
        tune, check = evs[::2], evs[1::2]
        if len(check) < 15:
            continue
        for sn, bands in sides.items():
            for lag in LAGS:
                d = max(DS, key=lambda d: agg(res, tune, lag, d, False, bands)["t"] + agg(res, tune, lag, d, True, bands)["t"])
                tf = agg(res, tune, lag, d, False, bands)
                cf, cb = agg(res, check, lag, d, False, bands), agg(res, check, lag, d, True, bands)
                v = "WORKS" if cf["t"] > 2 and cb["t"] > 2 and tf["t"] > 0 else "only if first in line" if cf["t"] > 2 and tf["t"] > 0 else "loses" if cf["t"] < -2 else "no edge"
                board.append((-(cf["t"] + cb["t"]), sport, sn, lag, d, cf, cb, v))
    for _s, sport, sn, lag, d, cf, cb, v in sorted(board):
        L.append(f"| {sport} | {sn} | {name[lag]} | {cf['n']} | {d*100:.0f}c under | {cf['fills']:,} | {cf['per']:+.2f}c | {cf['ret']:+.2f}% | {cf['t']:+.1f} | {cb['per']:+.2f}c | {cb['t']:+.1f} | {v} |")
        print(f"{sport:<40} {sn[:9]:<9} {name[lag]:<16} d={d*100:.0f}c n={cf['n']:>4} fills {cf['fills']:>6} front {cf['per']:+.2f}c {cf['ret']:+.1f}% t={cf['t']:+.1f} | back {cb['per']:+.2f}c t={cb['t']:+.1f} {v}", flush=True)
    L += ["", "## By price paid, all sports, all games (2c under fair, no picking)", "", "| Price paid | Speed | Queue | Fills | Profit per fill | Return | t |", "|---|---|---|---|---|---|---|"]
    allv = list(res)
    for b, (lo, hi) in enumerate(BANDS):
        for lag in LAGS:
            for strict in (False, True):
                a = agg(res, allv, lag, 0.02, strict, (b,))
                L.append(f"| {lo*100:.0f}-{hi*100:.0f}c | {name[lag]} | {'back' if strict else 'front'} | {a['fills']:,} | {a['per']:+.2f}c | {a['ret']:+.2f}% | {a['t']:+.1f} |")
                print(L[-1])
    open("results/kalshi_rgb_sides.md", "w").write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
