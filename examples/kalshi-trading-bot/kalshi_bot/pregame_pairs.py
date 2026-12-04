"""Park the bids before the game and leave them.

    python -m kalshi_bot.pregame_pairs

Idea: before the game starts, rest one buy order on every team, `d` cents under that team's
price at that moment, and never touch it again. Because the orders were placed early they
are first in line when the price swings down to them during the game. If every side fills,
the set costs less than $1 and pays $1.

Replay on Kalshi's real trade tape. Orders go in H hours before the market closes (H = a
normal game length for the sport plus a margin, so normally just before the start). An order
fills on the first real sale at its price or lower after that. Maker fee paid where charged.
The bot picks `d` for each sport on half the games; the table shows the other half.
"""
from __future__ import annotations

import bisect
import math
import zlib
from collections import defaultdict

from . import pair_maker as pm
from .mm import maker_fee

DS = (0.01, 0.02, 0.03, 0.05, 0.08, 0.12, 0.18, 0.25)
HOURS = {"Tennis": 3, "Basketball": 3, "Football": 4.5, "Hockey": 3.5, "Soccer": 2.5, "Cricket": 5, "Table Tennis": 1,
         "eBasketball (video game)": 0.75, "eSoccer (video game)": 0.75}


def hours(sport):
    if sport.startswith("Esports"):
        return 1.25 if "single map" in sport else 3.5
    return HOURS.get(sport, 3)


def one(ev):
    """-> {(d, strict): (pnl, cost, n_filled, n_sides, winner_filled)} or None if no usable pre-game price."""
    H = hours(ev["sport"]) * 3600
    sides = []
    for won, close, tr in ev["mk"]:
        t0 = close - H
        tb = ta = None
        tbt = tat = 0
        k = 0
        for k, (ts, price, _c, ty) in enumerate(tr):
            if ts >= t0:
                break
            if ty:
                ta, tat = price, ts
            else:
                tb, tbt = price, ts
        else:
            return None
        if tb is None or ta is None or t0 - min(tbt, tat) > 6 * 3600 or abs(ta - tb) > 0.06:
            return None
        sells = [price for ts, price, _c, ty in tr[k:] if not ty and ts < close - 30]
        low = min(sells) if sells else 9.0
        sides.append((won, (tb + ta) / 2, low))
    if abs(sum(m for _w, m, _l in sides) - 1) > 0.06:
        return None
    out = {}
    for d in DS:
        for strict in (False, True):
            pnl = cost = 0.0
            n = 0
            wf = False
            for won, mid, low in sides:
                bid = math.floor((mid - d) * 100 + 1e-6) / 100
                if bid < 0.02:
                    continue
                if (low < bid - 1e-9) if strict else (low <= bid + 1e-9):
                    c = bid + maker_fee(bid, ev["rate"])
                    cost += c; n += 1
                    pnl += (1.0 if won else 0.0) - c
                    wf = wf or won
            out[(d, strict)] = (pnl, cost, n, len(sides), wf)
    return out


def agg(res, evs, key):
    v = [res[e][key] for e in evs]
    pnl = [x[0] for x in v]
    cost = sum(x[1] for x in v)
    n = len(v)
    full = sum(x[2] == x[3] for x in v)
    return dict(n=n, pnl=sum(pnl), ret=sum(pnl) / cost * 100 if cost else 0.0, t=pm.tstat(pnl), full=full / max(n, 1) * 100,
                none=sum(x[2] == 0 for x in v) / max(n, 1) * 100, per=sum(pnl) / max(n, 1) * 100, win=sum(p > 0 for p in pnl) / max(n, 1) * 100)


def main():
    pm.load()
    res = {}
    for e, ev in pm.EVENTS.items():
        r = one(ev)
        if r:
            res[e] = r
    print(f"{len(res):,} of {len(pm.EVENTS):,} games have a clean price before the start", flush=True)
    groups = defaultdict(list)
    for e in res:
        groups[pm.EVENTS[e]["sport"]].append(e)
        groups["ALL SPORTS"].append(e)
    L = ["# Park the bids before the game and leave them (Kalshi)", "",
         f"{len(res):,} Kalshi games with a clean price before the start. One contract per team, placed before the game, never moved, held to the end.", "",
         "Front = the first sale at our price fills us (fair here: we were in line early). Back = only a sale below our price fills us.", "",
         "| Sport | Games (check) | Bot's pick: bid under the pre-game price | Queue | Every side filled | Nothing filled | Profit per game | Return on money put up | Games profitable | t | Verdict |",
         "|---|---|---|---|---|---|---|---|---|---|---|"]
    board = []
    for sport, evs in groups.items():
        evs = sorted(evs, key=lambda e: zlib.crc32(e.encode()))
        tune, check = evs[::2], evs[1::2]
        if len(check) < 15:
            continue
        d = max(DS, key=lambda d: agg(res, tune, (d, False))["t"] + agg(res, tune, (d, True))["t"])
        tf, tb = agg(res, tune, (d, False)), agg(res, tune, (d, True))
        cf, cb = agg(res, check, (d, False)), agg(res, check, (d, True))
        verdict = "WORKS" if cf["t"] > 2 and cb["t"] > 2 and tf["t"] > 0 else "loses" if cf["t"] < -2 else "no edge"
        board.append((-(cf["t"] + cb["t"]), sport, d, cf, cb, tf, tb, verdict))
    for _s, sport, d, cf, cb, tf, tb, verdict in sorted(board):
        for qn, c in (("front", cf), ("back", cb)):
            L.append(f"| {sport} | {c['n']} | {d*100:.0f}c | {qn} | {c['full']:.0f}% | {c['none']:.0f}% | {c['per']:+.2f}c | {c['ret']:+.2f}% | {c['win']:.0f}% | {c['t']:+.1f} | {verdict if qn == 'front' else ''} |")
        print(f"{sport:<42} d={d*100:>2.0f}c tune t f/b {tf['t']:+.1f}/{tb['t']:+.1f} | check n={cf['n']:>4} full {cf['full']:.0f}% front {cf['per']:+.2f}c/game {cf['ret']:+.1f}% t={cf['t']:+.1f} | back {cb['ret']:+.1f}% t={cb['t']:+.1f} {verdict}", flush=True)
    L += ["", "## Every distance, all games together (no picking)", "", "| Bid under pre-game price | Queue | Every side filled | Nothing filled | Profit per game | Return | t |", "|---|---|---|---|---|---|---|"]
    allv = list(res)
    for d in DS:
        for strict in (False, True):
            a = agg(res, allv, (d, strict))
            L.append(f"| {d*100:.0f}c | {'back' if strict else 'front'} | {a['full']:.0f}% | {a['none']:.0f}% | {a['per']:+.2f}c | {a['ret']:+.2f}% | {a['t']:+.1f} |")
            print(L[-1])
    open("results/kalshi_pregame_pairs.md", "w").write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
