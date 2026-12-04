"""Four parked bids per game: a low one and a middle one on each team.

    python -m kalshi_bot.four_bids

Before the game, rest buy orders at fixed prices on both teams and never touch them: a low
bid (5-25c) that only fills if that team collapses, and a middle bid (40-50c). If the game
"goes weird" - a team crashes and then comes back - the low bid pays many times over, and
two fills on opposite teams make a cheap pair.

Replay on Kalshi's real trade tape. Orders go in H hours before the market closes (about
the start of the game). An order is only placed if it is at least 2c under the team's price
at that moment, so it really rests. It fills on the first real sale at its price (front of
line: fair, we were there first) or below it (back). Maker fee where charged. Held to the end.
"""
from __future__ import annotations

from collections import defaultdict

from . import pair_maker as pm
from .mm import maker_fee
from .pregame_pairs import hours

LEVELS = (0.05, 0.10, 0.15, 0.20, 0.25, 0.40, 0.45, 0.50)
COMBOS = ((0.10, 0.40), (0.20, 0.40), (0.25, 0.45), (0.15, 0.50))


def one(ev):
    H = hours(ev["sport"]) * 3600
    sides = []
    for won, close, tr in ev["mk"]:
        t0 = close - H
        p0, k = None, None
        for k, (ts, price, _c, _ty) in enumerate(tr):
            if ts >= t0:
                break
            p0, pt = price, ts
        else:
            return None
        if p0 is None or t0 - pt > 12 * 3600:
            return None
        sells = [price for ts, price, _c, ty in tr[k:] if not ty and ts < close - 30]
        sides.append((won, p0, min(sells) if sells else 9.0))
    if len(sides) != 2 or abs(sides[0][1] + sides[1][1] - 1) > 0.08:
        return None
    out = {}
    for lv in LEVELS:
        for strict in (False, True):
            r = []
            for won, p0, low in sides:
                if lv > p0 - 0.02:
                    r.append(None)                       # not placed: would not rest
                    continue
                filled = (low < lv - 1e-9) if strict else (low <= lv + 1e-9)
                c = lv + maker_fee(lv, ev["rate"])
                r.append(((1.0 if won else 0.0) - c, c) if filled else (0.0, 0.0))
            out[(lv, strict)] = r
    return out


def main():
    pm.load()
    res = {}
    for e, ev in pm.EVENTS.items():
        if len(ev["mk"]) == 2:
            r = one(ev)
            if r:
                res[e] = r
    groups = defaultdict(list)
    for e in res:
        groups[pm.EVENTS[e]["sport"]].append(e)
        groups["ALL SPORTS"].append(e)
    L = ["# Four parked bids per game on Kalshi", "", f"{len(res):,} two-team Kalshi games with a price before the start.", "",
         "## Each bid level on its own (all sports)", "",
         "| Bid | Queue | Orders placed | Filled | Filled ones that won | Needed to break even | Profit per order placed | Return on money spent | t |", "|---|---|---|---|---|---|---|---|---|"]

    def level(evs, lv, strict):
        per, placed, filled, wins, cost, pnl = [], 0, 0, 0, 0.0, 0.0
        for e in evs:
            g = 0.0
            for x in res[e][(lv, strict)]:
                if x is None:
                    continue
                placed += 1
                if x[1] > 0:
                    filled += 1; wins += x[0] > 0; cost += x[1]; pnl += x[0]; g += x[0]
            per.append(g)
        return dict(placed=placed, filled=filled, wins=wins, cost=cost, pnl=pnl, t=pm.tstat(per))

    for lv in LEVELS:
        for strict in (False, True):
            a = level(groups["ALL SPORTS"], lv, strict)
            L.append(f"| {lv*100:.0f}c | {'back' if strict else 'front'} | {a['placed']:,} | {a['filled'] / max(a['placed'], 1) * 100:.0f}% | {a['wins'] / max(a['filled'], 1) * 100:.1f}% | {lv*100:.0f}% | "
                     f"{a['pnl'] / max(a['placed'], 1) * 100:+.2f}c | {a['pnl'] / a['cost'] * 100 if a['cost'] else 0:+.1f}% | {a['t']:+.1f} |")
            print(L[-1])

    def combo(evs, lo, hi, strict):
        per, cost, weird, full = [], 0.0, 0, 0
        for e in evs:
            g, n = 0.0, 0
            lows = 0
            for lv in (lo, hi):
                for x in res[e][(lv, strict)]:
                    if x and x[1] > 0:
                        g += x[0]; cost += x[1]; n += 1
                        lows += lv == lo
            per.append(g)
            weird += lows > 0
            full += n == 4
        n = len(per)
        return dict(n=n, pnl=sum(per), per=sum(per) / max(n, 1), ret=sum(per) / cost * 100 if cost else 0.0, t=pm.tstat(per), win=sum(p > 0 for p in per) / max(n, 1) * 100,
                    lose=sum(p < 0 for p in per) / max(n, 1) * 100, weird=weird / max(n, 1) * 100, worst=min(per) if per else 0, best=max(per) if per else 0)

    L += ["", "## The four-bid set, sport by sport", "",
          "One contract at each of four prices: low and middle on each team. Front of line.", "",
          "| Sport | Games | Low / middle bid | Games where a low bid filled | Games won | Games lost | Profit per game | Return on money spent | t | Back of line: return |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for sport in sorted(groups, key=lambda s: (s != "ALL SPORTS", s)):
        evs = groups[sport]
        if len(evs) < 30:
            continue
        for lo, hi in COMBOS:
            a, b = combo(evs, lo, hi, False), combo(evs, lo, hi, True)
            L.append(f"| {sport} | {a['n']} | {lo*100:.0f}c / {hi*100:.0f}c | {a['weird']:.0f}% | {a['win']:.0f}% | {a['lose']:.0f}% | {a['per']*100:+.2f}c | {a['ret']:+.1f}% | {a['t']:+.1f} | {b['ret']:+.1f}% |")
            print(f"{sport:<40} {lo*100:.0f}/{hi*100:.0f} n={a['n']:>4} lowfill {a['weird']:.0f}% win {a['win']:.0f}% lose {a['lose']:.0f}% {a['per']*100:+.2f}c/game {a['ret']:+.1f}% t={a['t']:+.1f} | back {b['ret']:+.1f}%", flush=True)
    open("results/kalshi_four_bids.md", "w").write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
