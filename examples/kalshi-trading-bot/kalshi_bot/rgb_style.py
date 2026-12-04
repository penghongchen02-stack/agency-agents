"""RandomGameBet's exact style, rebuilt on Kalshi.

    python -m kalshi_bot.rgb_style

His style: a bid on each team, the two adding up to about 96c, both moved all game as the
price moves; small size; pairs cashed in; leftovers held to the end.

On Kalshi a game is two markets, and "buy Team A at 58c" can rest in two places: as a YES
bid in A's market, or as a YES offer at 42c in B's market (same thing: A = $1 - B). The bot
uses both, so it sees every taker in the game, like he does.

  fair price of a team = average of its own market's mid and (1 - the other market's mid)
  bid for each team    = fair - d      (d = 2c gives his 96c pair)
  fill                 = a real taker trade at our price (front of line) or through it (back)
  speed                = how old our quote is when the taker arrives:
                         "fastest" = built from every trade strictly before this one
                         0.2s / 1s = a bot that needs that long to move its orders
  size                 = 1 contract per team per minute; stop buying a team once it is
                         CAP contracts ahead of the other
The bot picks d for each sport on half the games; results are shown on the other half.
"""
from __future__ import annotations

import bisect
import math
import zlib
from collections import defaultdict
from multiprocessing import Pool

from . import pair_maker as pm
from .mm import maker_fee

CAP = 5
DS = (0.01, 0.02, 0.03, 0.04)
LAGS = (None, 0.2, 1.0)          # None = strictly-before (fastest possible)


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
    out = {}
    for lag in LAGS:
        fair = []
        for ts, i, _p, _y in merged:
            js = [(bisect.bisect_left(qt[k], ts) if lag is None else bisect.bisect_right(qt[k], ts - lag)) - 1 for k in (0, 1)]
            if js[0] < 0 or js[1] < 0 or ts - qt[0][js[0]] > 300 or ts - qt[1][js[1]] > 300:
                fair.append(None)
                continue
            m0, m1 = q[0][js[0]][1], q[1][js[1]][1]
            if abs(m0 + m1 - 1) > 0.06:
                fair.append(None)
                continue
            fair.append((m0 + 1 - m1) / 2)                     # fair price of team 0
        for d in DS:
            for strict in (False, True):
                pos, cash, fills, last = [0, 0], 0.0, 0, {}
                for (ts, i, price, ty), f0 in zip(merged, fair):
                    if f0 is None:
                        continue
                    f_i = f0 if i == 0 else 1 - f0               # fair of the team whose market this trade is in
                    if ty:      # taker buys YES i -> we sell YES i = we buy the OTHER team at (1 - price)
                        team = 1 - i
                        bid_team = math.floor(((1 - f_i) - d) * 100 + 1e-6) / 100
                        my = round(1 - bid_team, 2)             # our offer in market i
                        hit = (price > my + 1e-9) if strict else (price >= my - 1e-9)
                    else:       # taker sells YES i -> we buy team i
                        team = i
                        bid_team = math.floor((f_i - d) * 100 + 1e-6) / 100
                        my = bid_team
                        hit = (price < my - 1e-9) if strict else (price <= my + 1e-9)
                    if not hit or not 0.04 <= bid_team <= 0.95:
                        continue
                    key = (team, i)
                    minute = int(ts // 60)
                    if last.get(key) == minute or pos[team] - pos[1 - team] >= CAP:
                        continue
                    last[key] = minute; pos[team] += 1; fills += 1
                    cash += bid_team + maker_fee(my, ev["rate"])
                out[(lag, d, strict)] = (pos[win] - cash, fills, cash, min(pos), abs(pos[0] - pos[1]))
    return e, out


def agg(res, evs, key):
    v = [res[e][key] for e in evs]
    pnl = [x[0] for x in v]
    fills = sum(x[1] for x in v); cost = sum(x[2] for x in v)
    return dict(n=len(v), pnl=sum(pnl), fills=fills, ret=sum(pnl) / cost * 100 if cost else 0.0, per=sum(pnl) / fills * 100 if fills else 0.0,
                t=pm.tstat(pnl), win=sum(p > 0 for p in pnl) / max(len(v), 1) * 100,
                paired=2 * sum(x[3] for x in v) / max(fills, 1) * 100, pc=cost / max(fills, 1) * 2 * 100)


def main():
    pm.load()
    with Pool(4) as p:
        res = {e: r for e, r in p.imap_unordered(one, list(pm.EVENTS), chunksize=20) if r}
    print(f"{len(res):,} two-team games", flush=True)
    groups = defaultdict(list)
    for e in res:
        groups[pm.EVENTS[e]["sport"]].append(e)
        groups["ALL SPORTS"].append(e)
    name = {None: "fastest possible", 0.2: "0.2s to react", 1.0: "1s to react"}
    L = ["# RandomGameBet's exact style on Kalshi", "",
         f"{len(res):,} two-team Kalshi games, every real trade (sports: 21 Nov - 2 Dec; esports: 5 Oct - 4 Dec). "
         "Bids on both teams that follow the price, resting in both markets of the game. The bot picks the distance on half the games; this is the other half.", "",
         "**WORKS = reliable profit (t > 2) even at the back of the line.**", "",
         "| Sport | Speed | Games | Bot's pick | Queue | Fills | Shares in pairs | Avg pair cost | Profit per fill | Return | Total | Games profitable | t | Verdict |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    board = []
    for sport, evs in groups.items():
        evs = sorted(evs, key=lambda e: zlib.crc32(e.encode()))
        tune, check = evs[::2], evs[1::2]
        if len(check) < 15:
            continue
        for lag in LAGS:
            d = max(DS, key=lambda d: agg(res, tune, (lag, d, False))["t"] + agg(res, tune, (lag, d, True))["t"])
            tf = agg(res, tune, (lag, d, False))
            cf, cb = agg(res, check, (lag, d, False)), agg(res, check, (lag, d, True))
            verdict = "WORKS" if cf["t"] > 2 and cb["t"] > 2 and tf["t"] > 0 else "only if first in line" if cf["t"] > 2 and tf["t"] > 0 else "loses" if cf["t"] < -2 else "no edge"
            board.append((sport != "ALL SPORTS", sport, LAGS.index(lag), lag, d, cf, cb, verdict))
    for _a, sport, _i, lag, d, cf, cb, verdict in sorted(board):
        for qn, c in (("front", cf), ("back", cb)):
            L.append(f"| {sport} | {name[lag]} | {c['n']} | {d*100:.0f}c under fair | {qn} | {c['fills']:,} | {c['paired']:.0f}% | {c['pc']:.1f}c | {c['per']:+.2f}c | {c['ret']:+.2f}% | "
                     f"${c['pnl']:,.2f} | {c['win']:.0f}% | {c['t']:+.1f} | {verdict if qn == 'front' else ''} |")
        print(f"{sport:<42} {name[lag]:<17} d={d*100:.0f}c n={cf['n']:>4} front {cf['per']:+.2f}c {cf['ret']:+.1f}% t={cf['t']:+.1f} pair {cf['pc']:.1f}c paired {cf['paired']:.0f}% | "
              f"back {cb['per']:+.2f}c t={cb['t']:+.1f} {verdict}", flush=True)
    open("results/kalshi_rgb_style.md", "w").write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
