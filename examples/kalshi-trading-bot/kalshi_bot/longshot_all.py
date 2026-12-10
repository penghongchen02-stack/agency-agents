"""$0.25 on everything priced 1-10c and $0.50 on everything priced 10-20c, across ALL of Kalshi.

    python -m kalshi_bot.longshot_all

Every settled Kalshi market with real volume, 4 Oct - 3 Dec, every category. Hourly quotes.
For each market and each side (YES and NO): the first hour its ask is 1-10c we put $0.25 on
it, the first hour it is 10-20c we put $0.50 on it. Bought at the ask plus the taker fee,
held to the end. Only quotes where the market had already traded 10,000 contracts count, so
nothing depends on knowing the future. The two bands are reported together.
"""
from __future__ import annotations

import json
import math
from collections import defaultdict
from datetime import datetime

from .fees import taker_fee_per_contract as fee


def tstat(xs):
    n = len(xs)
    if n < 2:
        return 0.0
    mu = sum(xs) / n
    sd = math.sqrt(sum((x - mu) ** 2 for x in xs) / (n - 1))
    return mu / (sd / math.sqrt(n)) if sd else 0.0


def main():
    seen = set()
    g = defaultdict(lambda: dict(mk=0, n=0, win=0, stake=0.0, pnl=0.0, ev=defaultdict(float)))
    for path in ("data/settled.jsonl", "data/octnov_s4.jsonl"):
        for l in open(path):
            r = json.loads(l)
            if r["ticker"] in seen or r.get("result") not in ("yes", "no"):
                continue
            seen.add(r["ticker"])
            close = datetime.fromisoformat(r["close_time"].replace("Z", "+00:00")).timestamp()
            mult = float(r.get("fee_multiplier") or 1)
            yes = r["result"] == "yes"
            cat = r.get("category") or "Other"
            done, cum, bets = set(), 0.0, []
            for c in r["candles"]:
                ts, bid, ask, _last, vol = c
                cum_before = cum
                cum += vol or 0.0
                if ts >= close or bid is None or ask is None or not (0 < bid < ask < 1) or cum_before < 10000:
                    continue
                for side, p in (("yes", ask), ("no", round(1 - bid, 4))):
                    if 0.01 <= p <= 0.10:
                        band, stake = "a", 0.25
                    elif 0.10 < p <= 0.20:
                        band, stake = "b", 0.50
                    else:
                        continue
                    if (side, band) in done:
                        continue
                    done.add((side, band))
                    cost = p + fee(p, mult)
                    won = yes if side == "yes" else not yes
                    bets.append((stake, won, stake / cost * (1.0 if won else 0.0) - stake))
            for name in (cat, "EVERYTHING"):
                x = g[name]
                x["mk"] += 1
                for stake, won, pnl in bets:
                    x["n"] += 1; x["win"] += won; x["stake"] += stake; x["pnl"] += pnl
                    x["ev"][r["event_ticker"]] += pnl
    L = ["# $0.25 on everything at 1-10c, $0.50 on everything at 10-20c - all of Kalshi", "",
         f"{len(seen):,} settled markets, 4 Oct - 3 Dec. Both bands together.", "",
         "| Category | Markets | Bets | Won | Staked | Result | Return | t | Verdict |", "|---|---|---|---|---|---|---|---|---|"]
    for name in sorted(g, key=lambda k: (k != "EVERYTHING", -g[k]["stake"])):
        x = g[name]
        if x["n"] < 30:
            continue
        t = tstat(list(x["ev"].values()))
        v = "WORKS" if t > 2 else "loses" if t < -2 else "no edge"
        L.append(f"| {name} | {x['mk']:,} | {x['n']:,} | {x['win'] / x['n'] * 100:.1f}% | ${x['stake']:,.2f} | ${x['pnl']:+,.2f} | {x['pnl'] / x['stake'] * 100:+.1f}% | {t:+.1f} | {v} |")
        print(L[-1])
    open("results/kalshi_longshot_all.md", "w").write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
