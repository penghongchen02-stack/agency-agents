"""Strategy lab: test many strategy families on real settled Kalshi markets.

    python -m kalshi_bot.lab                 # all strategies, all categories
    python -m kalshi_bot.lab --by-category   # also split each one by category

Every strategy is judged on per-contract P&L after taker fees, on hourly real
quote snapshots, with entries/exits at the displayed bid/ask. The sample is
split in time: a strategy only "holds" if it is profitable in BOTH halves and
significant overall, because testing dozens of ideas guarantees a few lucky ones.
"""
from __future__ import annotations

import argparse
from collections import defaultdict

from .backtest import MIN_VOLUME, load, stats
from .fees import MAKER_RATE, taker_fee_per_contract as fee


def snaps(row, max_spread=0.03, min_volume=MIN_VOLUME):
    """Tradable snapshots: (index, ts, yes_bid, yes_ask), point-in-time volume filter."""
    cum = 0.0
    for i, (t, bid, ask, _last, vol) in enumerate(row["candles"]):
        if t >= row["close_ts"]:
            return
        cum += vol or 0.0
        if cum < min_volume or bid is None or ask is None or not (0 < bid < ask < 1):
            continue
        if ask - bid <= max_spread + 1e-9:
            yield i, t, bid, ask


def ask_of(side, bid, ask):
    return ask if side == "yes" else round(1 - bid, 4)


def bid_of(side, bid, ask):
    return bid if side == "yes" else round(1 - ask, 4)


def settle(row, side):
    return 1.0 if row["result"] == side else 0.0


def exit_or_settle(row, i, side, entry, take=None, stop=None):
    """Walk forward after entry; sell at the bid on take-profit/stop, else settle."""
    for t, bid, ask, _l, _v in row["candles"][i + 1:]:
        if t >= row["close_ts"]:
            break
        if bid is None or ask is None or not (0 < bid < ask < 1):
            continue
        b = bid_of(side, bid, ask)
        if (take is not None and b >= take - 1e-9) or (stop is not None and b <= stop + 1e-9):
            return b - fee(b)
    return settle(row, side)


def trade(row, t, pnl, cost):
    return {"event": row["event_ticker"], "category": row.get("category") or "?", "ts": t,
            "pnl": pnl, "price": cost, "fee": 0.0, "win": pnl > 0,
            "ticker": row.get("ticker"), "series": row.get("series"), "close_ts": row["close_ts"]}


# ---- strategy families ------------------------------------------------------
def band(lo, hi, hours=None, take_mult=None, take_add=None, stop_sub=None, max_spread=0.03):
    """Buy whichever side's ask is in [lo, hi) at first touch."""
    def strat(row):
        for i, t, bid, ask in snaps(row, max_spread):
            if hours and not (hours[0] <= (row["sched_ts"] - t) / 3600 < hours[1]):
                continue
            for side in ("yes", "no"):
                a = ask_of(side, bid, ask)
                if lo <= a < hi:
                    take = a * take_mult if take_mult else (a + take_add if take_add else None)
                    stop = a - stop_sub if stop_sub else None
                    out = exit_or_settle(row, i, side, a, take, stop) if (take or stop) else settle(row, side)
                    return trade(row, t, out - a - fee(a), a + fee(a))
        return None
    return strat


def both_sides(lo=0.0, hi=1.0, take_add=None):
    """Buy YES and NO of the same market. With take_add, sell each leg when its bid gains that much."""
    def strat(row):
        for i, t, bid, ask in snaps(row):
            if not (lo <= ask <= hi and lo <= 1 - bid <= hi):
                continue
            ya, na = ask, round(1 - bid, 4)
            cost = ya + na + fee(ya) + fee(na)
            if take_add is None:
                return trade(row, t, 1.0 - cost, cost)
            out = (exit_or_settle(row, i, "yes", ya, ya + take_add) +
                   exit_or_settle(row, i, "no", na, na + take_add))
            return trade(row, t, out - cost, cost)
        return None
    return strat


def momentum(move, follow=True, lo=0.10, hi=0.90):
    """After the mid moves by `move` in one hour, follow it (momentum) or fade it (reversion)."""
    def strat(row):
        prev = None
        for i, t, bid, ask in snaps(row):
            mid = (bid + ask) / 2
            if prev is not None and prev[0] == i - 1 and abs(mid - prev[1]) >= move:
                up = mid > prev[1]
                side = "yes" if up == follow else "no"
                a = ask_of(side, bid, ask)
                if lo <= a <= hi:
                    return trade(row, t, settle(row, side) - a - fee(a), a + fee(a))
            prev = (i, mid)
        return None
    return strat


def maker(lo, hi, optimistic=False):
    """Rest a bid at the best bid of the side priced in [lo, hi) for one hour.

    Pessimistic fill: only if the next snapshot's ask is at/below our price (the
    market traded through us, i.e. we are filled exactly when it moves against us).
    Optimistic fill: any trading in the next hour with the bid not above ours.
    Truth lies between; queue position is unknowable from public data.
    """
    def strat(row):
        c = row["candles"]
        mfee = MAKER_RATE if row.get("fee_type") == "quadratic_with_maker_fees" else 0.0
        for i, t, bid, ask in snaps(row):
            if i + 1 >= len(c) or c[i + 1][0] >= row["close_ts"]:
                return None
            for side in ("yes", "no"):
                p = bid_of(side, bid, ask)
                if not (lo <= p < hi):
                    continue
                _t, nb, na, _l, nv = c[i + 1]
                if nb is None or na is None:
                    return None
                n_ask, n_bid = ask_of(side, nb, na), bid_of(side, nb, na)
                filled = (n_ask <= p + 1e-9) or (optimistic and (nv or 0) > 0 and n_bid <= p + 1e-9)
                if not filled:
                    return None          # order expires unfilled; one attempt per market
                cost = p + mfee * p * (1 - p)
                return trade(row, t, settle(row, side) - cost, cost)
        return None
    return strat


STRATEGIES = {
    # underdogs, held to settlement
    "underdog 2-5c": band(0.02, 0.05), "underdog 5-15c": band(0.05, 0.15),
    "underdog 15-30c": band(0.15, 0.30), "underdog 30-45c": band(0.30, 0.45),
    # coin flips and favorites, held to settlement
    "tossup 45-55c": band(0.45, 0.55), "favorite 55-70c": band(0.55, 0.70),
    "favorite 70-85c": band(0.70, 0.85), "favorite 85-92c": band(0.85, 0.92),
    "favorite 92-97c": band(0.92, 0.97), "favorite 97-99c": band(0.97, 0.995),
    # timing (hours to scheduled end)
    "favorite 90-98c, <2h left": band(0.90, 0.98, hours=(0, 2)),
    "favorite 90-98c, 2-24h left": band(0.90, 0.98, hours=(2, 24)),
    "favorite 90-98c, >24h left": band(0.90, 0.98, hours=(24, 1e9)),
    "underdog 5-30c, <2h left": band(0.05, 0.30, hours=(0, 2)),
    "underdog 5-30c, >24h left": band(0.05, 0.30, hours=(24, 1e9)),
    "favorite 90-98c, 1c spread only": band(0.90, 0.98, max_spread=0.01),
    "underdog 5-30c, 1c spread only": band(0.05, 0.30, max_spread=0.01),
    "favorite 60-90c, >4h left (pre-game)": band(0.60, 0.90, hours=(4, 1e9)),
    "underdog 10-40c, >4h left (pre-game)": band(0.10, 0.40, hours=(4, 1e9)),
    # exits
    "underdog 15-35c, sell at 2x": band(0.15, 0.35, take_mult=2.0),
    "underdog 5-15c, sell at 3x": band(0.05, 0.15, take_mult=3.0),
    "tossup 40-60c, sell at +15c": band(0.40, 0.60, take_add=0.15),
    "tossup 40-60c, +15c / stop -15c": band(0.40, 0.60, take_add=0.15, stop_sub=0.15),
    "favorite 85-95c, stop -15c": band(0.85, 0.95, stop_sub=0.15),
    "favorite 70-85c, stop -20c": band(0.70, 0.85, stop_sub=0.20),
    # buying both sides of one market
    "both sides, hold": both_sides(),
    "both sides 40-60c, sell legs +15c": both_sides(0.40, 0.60, take_add=0.15),
    "both sides 40-60c, sell legs +25c": both_sides(0.40, 0.60, take_add=0.25),
    "both sides 25-75c, sell legs +20c": both_sides(0.25, 0.75, take_add=0.20),
    # momentum / mean reversion
    "momentum: follow 10c move": momentum(0.10), "momentum: follow 20c move": momentum(0.20),
    "reversion: fade 10c move": momentum(0.10, follow=False),
    "reversion: fade 20c move": momentum(0.20, follow=False),
    # resting (maker) orders
    "maker favorite 85-97c (pessimistic)": maker(0.85, 0.97),
    "maker favorite 85-97c (optimistic)": maker(0.85, 0.97, optimistic=True),
    "maker middle 30-70c (pessimistic)": maker(0.30, 0.70),
    "maker middle 30-70c (optimistic)": maker(0.30, 0.70, optimistic=True),
    "maker underdog 5-30c (pessimistic)": maker(0.05, 0.30),
    "maker underdog 5-30c (optimistic)": maker(0.05, 0.30, optimistic=True),
}


def evaluate(rows, strat):
    return [t for t in (strat(r) for r in rows) if t]


def event_pairs(rows):
    """Buy YES on both markets of a two-market event (e.g. both teams) at the same snapshot."""
    by = defaultdict(list)
    for r in rows:
        by[r["event_ticker"]].append(r)
    out = []
    for a, b in (v for v in by.values() if len(v) == 2):
        qb = {t: ask for _i, t, _bid, ask in snaps(b)}
        for _i, t, _bid, ask in snaps(a):
            if t in qb:
                cost = ask + qb[t] + fee(ask) + fee(qb[t])
                out.append(trade(a, t, settle(a, "yes") + settle(b, "yes") - cost, cost))
                break
    return out


def line(name, trades, cut):
    s = stats(trades)
    if s["n"] < 30:
        return None
    a = stats([t for t in trades if t["ts"] < cut])
    b = stats([t for t in trades if t["ts"] >= cut])
    pa, pb = a.get("pnl_c", 0.0), b.get("pnl_c", 0.0)
    holds = s["t"] > 2 and pa > 0 and pb > 0 and min(a["n"], b["n"]) >= 15
    verdict = "HOLDS" if holds else ("loses" if s["t"] < -2 else "no edge")
    return (s["roi_pct"], f"{name:<40} n={s['n']:>5} ev={s['events']:>5} pnl={s['pnl_c']:+6.2f}c "
            f"t={s['t']:+5.1f} roi={s['roi_pct']:+6.2f}%  halves {pa:+6.2f}c / {pb:+6.2f}c  {verdict}")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data", default="data/settled.jsonl")
    ap.add_argument("--by-category", action="store_true")
    a = ap.parse_args()
    rows = load(a.data)
    tss = sorted(r["close_ts"] for r in rows)
    cut = (tss[0] + tss[-1]) / 2
    print(f"{len(rows)} settled markets; pnl = cents per contract after fees; halves = first / second half of the period\n")
    groups = defaultdict(list)
    for name, strat in STRATEGIES.items():
        trades = evaluate(rows, strat)
        groups["ALL"].append(line(name, trades, cut))
        if a.by_category:
            by = defaultdict(list)
            for t in trades:
                by[t["category"]].append(t)
            for c, ts_ in by.items():
                groups[c].append(line(name, ts_, cut))
    groups["ALL"].append(line("both outcomes of a 2-market event", event_pairs(rows), cut))
    for g, lines in groups.items():
        lines = sorted((l for l in lines if l), reverse=True)
        if lines:
            print(f"=== {g}")
            print("\n".join(l[1] for l in lines), "\n")


if __name__ == "__main__":
    main()
