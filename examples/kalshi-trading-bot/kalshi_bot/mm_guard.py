"""Kalshi market making with the lesson from the winning Polymarket bots: pull the order
the moment another price for the same game moves.

    python -m kalshi_bot.mm_guard

Every Kalshi game has two markets (Team A wins / Team B wins). They are two prices for one
event: A is worth 1 minus B. When news hits, one of them moves first. A resting order on the
slower one gets picked off. This bot rests at the best bid and ask of its own market, but
never bids above (or offers below) what the OTHER market implied `lag` seconds ago, plus a
tolerance. Everything else matches kalshi_bot.mm: real trade tape, one contract a side per
minute, at most 3 held, maker fees charged, leftover paid at settlement.
"""
from __future__ import annotations

import bisect
import json
import math
import zlib
from collections import defaultdict

from .fees import MAKER_RATE
from .mm import maker_fee, CAP


def quote_series(trades):
    """[(ts, bid, ask)] after each trade: bid = last print that hit the bid, ask = last print that lifted the ask."""
    out, tb, ta = [], None, None
    for ts, price, _c, taker_yes in trades:
        if taker_yes:
            ta = price
        else:
            tb = price
        if tb is not None and ta is not None:
            out.append((ts, min(tb, ta), max(tb, ta)))
    return out


def replay(row, trades, sib_q, g, lag, strict, rate, window=None, cap=CAP, lo=0.05, hi=0.95):
    settle = 1.0 if row["result"] == "yes" else 0.0
    own = quote_series(trades)
    own_t = [q[0] for q in own]
    sib_t = [q[0] for q in sib_q]
    cash, inv, fills, peak = 0.0, 0, 0, 0.0
    last_buy = last_sell = None
    for ts, price, _c, taker_yes in trades:
        i = bisect.bisect_left(own_t, ts) - 1            # own quote strictly before this trade
        if i < 0 or ts - own[i][0] > 600:
            continue
        _t, bid, ask = own[i]
        if not (lo <= bid and ask <= hi) or ask <= bid:
            continue
        hrs = (row["close_ts"] - ts) / 3600
        if window and not (window[0] <= hrs < window[1]):
            continue
        my_bid, my_ask = bid, ask
        if g is not None:
            j = bisect.bisect_right(sib_t, ts - lag) - 1  # what the other market showed `lag` seconds ago
            if j < 0 or ts - sib_q[j][0] > 600:
                continue                                  # no second opinion: do not quote
            s_bid, s_ask = 1 - sib_q[j][2], 1 - sib_q[j][1]
            my_bid = min(bid, round(s_bid + g, 2))
            my_ask = max(ask, round(s_ask - g, 2))
        minute = int(ts // 60)
        if not taker_yes and inv < cap and minute != last_buy:
            if (price < my_bid - 1e-9) if strict else (price <= my_bid + 1e-9):
                cash -= my_bid + maker_fee(my_bid, rate)
                inv += 1; fills += 1; last_buy = minute
        elif taker_yes and inv > -cap and minute != last_sell:
            if (price > my_ask + 1e-9) if strict else (price >= my_ask - 1e-9):
                cash += my_ask - maker_fee(my_ask, rate)
                inv -= 1; fills += 1; last_sell = minute
        peak = max(peak, abs(inv) * (ask if inv > 0 else 1 - bid))
    return dict(pnl=cash + inv * settle, fills=fills, peak=peak)


def main():
    rate_of = {}
    for l in open("data/sports_2026_list.jsonl"):
        m = json.loads(l)
        if m["series"] not in rate_of:
            rate_of[m["series"]] = MAKER_RATE * float(m.get("fee_multiplier") or 1) if "maker" in (m.get("fee_type") or "") else 0.0
    rows = {}
    for path in ("data/minute.jsonl", "data/sib_meta.jsonl"):
        for l in open(path):
            r = json.loads(l)
            if r.get("ticker"):
                rows[r["ticker"]] = r
    tape = {}
    for path in ("data/trades.jsonl", "data/trades_sib.jsonl"):
        for l in open(path):
            try:
                t = json.loads(l)
            except json.JSONDecodeError:
                continue
            if t["ticker"] in rows and t["trades"]:
                tape[t["ticker"]] = t["trades"]
    events = defaultdict(list)
    for tk in tape:
        events[rows[tk]["event_ticker"]].append(tk)
    pairs = {e: v for e, v in events.items() if len(v) == 2}
    print(f"{len(pairs):,} two-sided games, {sum(len(tape[t]) for v in pairs.values() for t in v):,} trades", flush=True)
    qs = {t: quote_series(tape[t]) for v in pairs.values() for t in v}

    def run(evs, **kw):
        per, fills, peak = [], 0, 0.0
        for e in evs:
            a, b = pairs[e]
            tot = 0.0
            for x, y in ((a, b), (b, a)):
                r = replay(rows[x], tape[x], qs[y], rate=rate_of.get(rows[x]["series"], 0.0), **kw)
                tot += r["pnl"]; fills += r["fills"]; peak += r["peak"]
            per.append(tot)
        n = len(per)
        mu = sum(per) / n
        sd = math.sqrt(sum((x - mu) ** 2 for x in per) / (n - 1))
        return dict(pnl=sum(per), fills=fills, per_fill=sum(per) / max(fills, 1) * 100, roc=sum(per) / max(peak, 1) * 100,
                    t=mu / (sd / math.sqrt(n)) if sd else 0.0, win=sum(x > 0 for x in per) / n * 100)

    evs = sorted(pairs, key=lambda e: zlib.crc32(e.encode()))
    hunt, check = evs[::2], evs[1::2]
    L = ["# Kalshi market making with a second-opinion guard", "",
         f"{len(pairs):,} two-sided Kalshi games (21 Nov - 2 Dec), real trade tape. Half the games to tune, the other half to check.", "",
         "| Bot | Queue | Sample | Fills | Profit per fill | Total | Return on money tied up | Games profitable | t | Verdict |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    variants = [("No guard (the earlier test)", dict(g=None, lag=0))]
    for lag in (0.3, 1, 3):
        for g in (0.0, 0.01, 0.02):
            variants.append((f"Guard: other market {lag}s ago, tolerance {g*100:.0f}c", dict(g=g, lag=lag)))
    variants += [("Guard 1s/0c, pre-game only", dict(g=0.0, lag=1, window=(3, 1e9))),
                 ("Guard 1s/0c, in-game only", dict(g=0.0, lag=1, window=(0, 3)))]
    for name, kw in variants:
        for strict in (False, True):
            h = run(hunt, strict=strict, **kw)
            c = run(check, strict=strict, **kw)
            verdict = "WORKS" if h["t"] > 2 and c["t"] > 2 else "loses" if c["t"] < -2 else "no edge"
            for label, r in (("tune", h), ("CHECK", c)):
                L.append(f"| {name} | {'back' if strict else 'front'} | {label} | {r['fills']:,} | {r['per_fill']:+.2f}c | ${r['pnl']:,.2f} | "
                         f"{r['roc']:+.2f}% | {r['win']:.0f}% | {r['t']:+.1f} | {verdict if label == 'CHECK' else ''} |")
            print(f"{name:<48} {'back ' if strict else 'front'} tune {h['per_fill']:+.2f}c t={h['t']:+5.1f} | check fills={c['fills']:>6} "
                  f"{c['per_fill']:+.2f}c ${c['pnl']:>8.2f} t={c['t']:+5.1f} {verdict}", flush=True)
    open("results/kalshi_mm_guard.md", "w").write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
