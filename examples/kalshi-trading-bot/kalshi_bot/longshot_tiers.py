"""Small bets on live longshots: $0.25 on every team at 1-10c, $0.50 on every team at 10-20c.

    python -m kalshi_bot.longshot_tiers

Kalshi's real trade tape, two-team games. For each team, the first time during the game that
someone really bought it at a price in the band, we buy at that same price and pay the taker
fee. One bet per team per band per game, held to the end.
"""
from __future__ import annotations

from collections import defaultdict

from . import pair_maker as pm
from .fees import taker_fee_per_contract as fee
from .pregame_pairs import hours

TIERS = (("1-10c", 0.01, 0.10, 0.25), ("10-20c", 0.10, 0.20, 0.50))


def main():
    pm.load()
    g = defaultdict(lambda: defaultdict(lambda: dict(n=0, win=0, stake=0.0, pnl=0.0, psum=0.0, per=[])))
    games = defaultdict(int)
    for e, ev in pm.EVENTS.items():
        if len(ev["mk"]) != 2:
            continue
        H = hours(ev["sport"]) * 3600
        res = defaultdict(float)
        for won, close, tr in ev["mk"]:
            done = set()
            for ts, price, _c, ty in tr:
                if ts < close - H or ts > close - 60 or not ty:
                    continue
                for name, lo, hi, stake in TIERS:
                    if name in done or not (lo < price <= hi if lo > 0.05 else lo <= price <= hi):
                        continue
                    done.add(name)
                    cost = price + fee(price, 1.0)
                    k = stake / cost
                    pnl = k * (1.0 if won else 0.0) - stake
                    for sp in (ev["sport"], "ALL SPORTS"):
                        x = g[sp][name]
                        x["n"] += 1; x["win"] += won; x["stake"] += stake; x["pnl"] += pnl; x["psum"] += cost
                    res[name] += pnl
        for sp in (ev["sport"], "ALL SPORTS"):
            games[sp] += 1
            for name, *_ in TIERS:
                g[sp][name]["per"].append(res[name])
    L = ["# $0.25 on every live 1-10c team, $0.50 on every live 10-20c team (Kalshi)", "",
         "| Sport | Games | Band | Bets | Avg cost incl. fee | Won | Needed to break even | Staked | Result | Return | t |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    tot = []
    for sp in sorted(g, key=lambda s: (s != "ALL SPORTS", s)):
        if games[sp] < 30:
            continue
        both = [0.0, 0.0]
        for name, *_ in TIERS:
            x = g[sp][name]
            if not x["n"]:
                continue
            avg = x["psum"] / x["n"]
            L.append(f"| {sp} | {games[sp]:,} | {name} | {x['n']:,} | {avg*100:.1f}c | {x['win']/x['n']*100:.1f}% | {avg*100:.1f}% | ${x['stake']:,.2f} | ${x['pnl']:+,.2f} | {x['pnl']/x['stake']*100:+.1f}% | {pm.tstat(x['per']):+.1f} |")
            both[0] += x["stake"]; both[1] += x["pnl"]
        comb = [a + b for a, b in zip(g[sp]["1-10c"]["per"], g[sp]["10-20c"]["per"])]
        L.append(f"| {sp} | {games[sp]:,} | **both** | | | | | ${both[0]:,.2f} | ${both[1]:+,.2f} | {both[1]/max(both[0],1e-9)*100:+.1f}% | {pm.tstat(comb):+.1f} |")
        print(L[-3] if len(L) > 13 else ""); print(L[-2]); print(L[-1])
    open("results/kalshi_longshot_tiers.md", "w").write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
