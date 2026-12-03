"""Account simulation: what happens to real money following one simple rule.

    python -m kalshi_bot.portfolio --cash 5000 --side no --stake 10
    python -m kalshi_bot.portfolio --side no --category Politics --from 2026-09-01 --to 2026-11-30

Walks every market in time order. On the first tradable hourly quote (10k+
contracts already traded, spread <= 3c) it buys whole contracts of the chosen
side at the displayed ask, pays Kalshi's exact fee (see fees.py), and gets $1
per contract at settlement if the side wins. A trade is skipped when the
account lacks the cash, so capital tied up in slow markets is accounted for.
"""
from __future__ import annotations

import argparse
import glob
import heapq
import math
import zlib
from collections import defaultdict
from datetime import datetime, timezone

from .backtest import load, ts
from .fees import buy_cost
from .lab import snaps


def entries(rows, side, category=None, lo=0.0, hi=1.0, t_from=0.0, t_to=9e18):
    out = []
    for r in rows:
        if category and r.get("category") != category:
            continue
        for _i, t, bid, ask in snaps(r):
            if t < t_from:
                continue
            if t >= t_to:
                break
            s = ("yes" if ask >= 1 - bid else "no") if side == "favorite" else \
                ("no" if ask >= 1 - bid else "yes") if side == "underdog" else side
            p = ask if s == "yes" else round(1 - bid, 4)
            if lo <= p <= hi:
                # Second key is an arbitrary but fixed tie-break. Ordering same-hour entries by
                # close time would leak outcomes (markets that close early often resolved YES).
                if r["result"] == "open":
                    # Not resolved yet: never settles in the run; valued at today's bid for our side.
                    yb, ya = float(r.get("yes_bid") or 0), float(r.get("yes_ask") or 1)
                    close_ts, win = float("inf"), (yb if s == "yes" else 1 - ya)
                else:
                    close_ts, win = r["close_ts"], r["result"] == s
                out.append((t, zlib.crc32(r["ticker"].encode()), close_ts, p, win,
                            r.get("fee_multiplier") or 1.0))
            break
    out.sort()
    return out


def simulate(ents, cash=5000.0, stake=10.0, stake_pct=None):
    start = cash
    open_pos = []                  # (settle_ts, payout)
    locked = 0.0
    stats = dict(trades=0, skipped=0, wins=0, staked=0.0, fees=0.0, low=cash, peak=cash, max_dd=0.0,
                 open_n=0, open_cost=0.0, open_value=0.0)
    monthly = defaultdict(lambda: [0, 0.0, 0.0])        # trades, staked, pnl
    for t, _tie, close_ts, p, win, mult in ents:
        while open_pos and open_pos[0][0] <= t:
            _, payout, cost = heapq.heappop(open_pos)
            cash += payout
            locked -= cost
        equity = cash + locked          # open positions carried at cost
        stats["peak"] = max(stats["peak"], equity)
        stats["max_dd"] = max(stats["max_dd"], stats["peak"] - equity)
        budget = equity * stake_pct if stake_pct else stake
        n = math.floor(budget / (p * (1 + 0.07 * mult * (1 - p))))      # whole contracts
        while n > 0 and buy_cost(p, n, mult) > budget + 1e-9:
            n -= 1
        cost = buy_cost(p, n, mult) if n > 0 else 0.0
        if n < 1 or cost > cash:
            stats["skipped"] += 1
            continue
        cash -= cost
        locked += cost
        unresolved = close_ts == float("inf")
        payout = n * float(win)                   # win is True/False, or the mark price if unresolved
        heapq.heappush(open_pos, (close_ts, payout, cost))
        stats["trades"] += 1
        stats["wins"] += (win is True)
        stats["open_n"] += unresolved
        stats["open_cost"] += cost if unresolved else 0.0
        stats["open_value"] += payout if unresolved else 0.0
        stats["staked"] += cost
        stats["fees"] += cost - n * p
        stats["low"] = min(stats["low"], cash)
        m = monthly[datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m")]
        m[0] += 1
        m[1] += cost
        m[2] += payout - cost
    stats["cash_end"] = cash + sum(x[1] for x in open_pos if x[0] != float("inf"))
    cash += sum(x[1] for x in open_pos)
    stats.update(end=cash, pnl=cash - start, start=start)
    return stats, dict(sorted(monthly.items()))


def report(label, ents, **kw):
    s, monthly = simulate(ents, **kw)
    if not s["trades"]:
        print(f"{label}: no trades")
        return s
    print(f"\n{label}")
    print(f"  start ${s['start']:,.2f} -> end ${s['end']:,.2f}  ({s['pnl']:+,.2f}, {s['pnl'] / s['start'] * 100:+.1f}%)")
    resolved = s["trades"] - s["open_n"]
    print(f"  trades {s['trades']:,}, resolved {resolved:,} (won {s['wins'] / max(resolved, 1) * 100:.1f}%), "
          f"skipped for lack of cash {s['skipped']:,}")
    if s["open_n"]:
        print(f"  still open: {s['open_n']:,} positions, cost ${s['open_cost']:,.2f}, worth ${s['open_value']:,.2f} "
              f"at today's bid; cash once resolved ones pay out ${s['cash_end']:,.2f}")
    print(f"  total staked ${s['staked']:,.0f}, fees paid ${s['fees']:,.2f}, return on stake {s['pnl'] / s['staked'] * 100:+.2f}%")
    print(f"  lowest cash ${s['low']:,.2f}, worst drop from peak ${s['max_dd']:,.2f}")
    for m, (n, st, pnl) in monthly.items():
        print(f"    {m}: {n:>6,} trades  staked ${st:>10,.0f}  pnl {pnl:>+10,.2f}")
    return s


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data", default="data/*.jsonl", help="glob of collector outputs")
    ap.add_argument("--cash", type=float, default=5000.0)
    ap.add_argument("--stake", type=float, default=10.0, help="dollars per trade")
    ap.add_argument("--stake-pct", type=float, default=None, help="fraction of equity per trade instead")
    ap.add_argument("--side", default="no", choices=("no", "yes", "favorite", "underdog"))
    ap.add_argument("--category", default=None)
    ap.add_argument("--lo", type=float, default=0.0)
    ap.add_argument("--hi", type=float, default=1.0)
    ap.add_argument("--from", dest="t_from", default=None, metavar="YYYY-MM-DD")
    ap.add_argument("--to", dest="t_to", default=None, metavar="YYYY-MM-DD", help="inclusive")
    a = ap.parse_args()
    rows, seen = [], set()
    for path in sorted(glob.glob(a.data)):
        if "minute" in path:
            continue
        for r in load(path):
            if r["ticker"] not in seen:
                seen.add(r["ticker"])
                rows.append(r)
    t_from = ts(a.t_from + "T00:00:00Z") if a.t_from else 0.0
    t_to = ts(a.t_to + "T00:00:00Z") + 86400 if a.t_to else 9e18
    ents = entries(rows, a.side, a.category, a.lo, a.hi, t_from, t_to)
    print(f"{len(rows):,} settled markets, {len(ents):,} tradable entries")
    report(f"buy {a.side.upper()}{' in ' + a.category if a.category else ' on every market'}, "
           f"{'%.1f%% of equity' % (a.stake_pct * 100) if a.stake_pct else '$%g' % a.stake} per trade",
           ents, cash=a.cash, stake=a.stake, stake_pct=a.stake_pct)


if __name__ == "__main__":
    main()
