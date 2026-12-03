"""In-game "back both sides, add to whoever is winning" strategies, minute by minute.

    python -m kalshi_bot.ingame collect     # 1-minute real quotes for settled game markets
    python -m kalshi_bot.ingame test

One market per game (the more traded one); its YES and NO are the two teams.
Start: put $1 on each side. Then follow a staking plan as the lead develops.
All buys are at the displayed ask plus the taker fee; everything is held to settlement.
"""
from __future__ import annotations

import argparse
import json
import math
import os
from collections import defaultdict

from .backtest import load
from .client import KalshiClient
from .collect import slim_candle
from .fees import taker_fee_per_contract as fee

WINDOW_H = 5          # hours of 1-minute history before the close
THRESHOLDS = (0.60, 0.70, 0.80, 0.90)


def collect(src: str, out: str):
    rows = [r for r in load(src) if r.get("category") == "Sports"
            and (r["series"].endswith("GAME") or r["series"].endswith("MATCH"))]
    best = {}
    for r in rows:                               # one market per game: the most traded
        if r["event_ticker"] not in best or float(r["volume_fp"]) > float(best[r["event_ticker"]]["volume_fp"]):
            best[r["event_ticker"]] = r
    done = set()
    if os.path.exists(out):
        done = {json.loads(l)["ticker"] for l in open(out)}
    todo = sorted((r for r in best.values() if r["ticker"] not in done), key=lambda r: r["close_ts"])
    client = KalshiClient()
    print(f"{len(todo)} games to fetch", flush=True)
    with open(out, "a") as fh:
        i = 0
        while i < len(todo):
            # group games that close near each other so one window covers them (10k-candle cap)
            chunk = [todo[i]]
            while (len(chunk) < 25 and i + len(chunk) < len(todo)
                   and todo[i + len(chunk)]["close_ts"] - chunk[0]["close_ts"] < 3600):
                chunk.append(todo[i + len(chunk)])
            i += len(chunk)
            lo, hi = int(chunk[0]["close_ts"] - WINDOW_H * 3600), int(chunk[-1]["close_ts"]) + 60
            try:
                cs = client.candlesticks([r["ticker"] for r in chunk], lo, hi, 1)
            except Exception as exc:
                print(f"  chunk failed: {exc}", flush=True)
                continue
            for r in chunk:
                row = {k: r[k] for k in ("ticker", "event_ticker", "series", "result", "close_ts", "sched_ts", "volume_fp")}
                row["candles"] = [slim_candle(c) for c in cs.get(r["ticker"], [])]
                fh.write(json.dumps(row) + "\n")
            if i % 500 < 25:
                print(f"  {i}/{len(todo)}", flush=True)


def quotes(row, max_spread=0.03):
    """Tradable minutes: (ts, {'yes': ask, 'no': ask})."""
    for t, bid, ask, _l, _v in row["candles"]:
        if t >= row["close_ts"]:
            return
        if bid is None or ask is None or not (0 < bid < ask < 1) or ask - bid > max_spread + 1e-9:
            continue
        yield t, {"yes": ask, "no": round(1 - bid, 4)}


def play(row, hedge=1.0, adds=None, fade=False, confirm=0, late_only=None, start_band=(0.35, 0.65)):
    """Run one staking plan on one game. Returns (pnl, staked, n_buys) in dollars, or None.

    adds: {threshold: dollars} added to a side the first time its ask reaches the threshold.
    fade: add to the OTHER (losing) side instead (the opposite plan, as a control).
    confirm: the side must stay at/above the threshold this many consecutive minutes first.
    late_only: (lo, hi) hours-to-scheduled-end window in which adds are allowed.
    """
    adds = adds or {}
    staked = payoff = 0.0
    nb = 0
    started = False
    fired = set()
    streak = defaultdict(int)

    def buy(side, dollars, q):
        nonlocal staked, payoff, nb
        p = q[side]
        n = dollars / (p + fee(p))               # contracts, fee included in the stake
        staked += dollars
        nb += 1
        if row["result"] == side:
            payoff += n

    for t, q in quotes(row):
        if not started:
            if not (start_band[0] <= q["yes"] <= start_band[1]):
                continue                           # only games that start reasonably even
            started = True
            if hedge:
                buy("yes", hedge, q)
                buy("no", hedge, q)
            continue
        for side in ("yes", "no"):
            for th, dollars in adds.items():
                key = (side, th)
                streak[key] = streak[key] + 1 if q[side] >= th else 0
                if key in fired or streak[key] <= confirm or q[side] > 0.97:
                    continue
                if late_only and not (late_only[0] <= (row["sched_ts"] - t) / 3600 < late_only[1]):
                    continue
                fired.add(key)
                buy(("no" if side == "yes" else "yes") if fade else side, dollars, q)
    if not started or nb == 0:
        return None
    return payoff - staked, staked, nb


flat = {th: 1.0 for th in THRESHOLDS}
PLANS = {
    "A. both sides only, no adds": dict(),
    "B. both sides + $1 to leader at 60/70/80/90c": dict(adds=flat),
    "C. both sides + growing adds $1/$2/$3/$4": dict(adds={0.60: 1, 0.70: 2, 0.80: 3, 0.90: 4}),
    "D. both sides + big late add $4 at 90c": dict(adds={0.90: 4}),
    "E. both sides + early add $4 at 60c": dict(adds={0.60: 4}),
    "F. adds only (no starting hedge)": dict(hedge=0, adds=flat),
    "G. B, but lead must hold 10 min first": dict(adds=flat, confirm=10),
    "H. B, but lead must hold 30 min first": dict(adds=flat, confirm=30),
    "I. B, adds only in last hour": dict(adds=flat, late_only=(-99, 1)),
    "J. B, adds only before last hour": dict(adds=flat, late_only=(1, 99)),
    "K. OPPOSITE: add to the loser at 60/70/80/90c": dict(adds=flat, fade=True),
    "L. OPPOSITE, growing adds on the loser": dict(adds={0.60: 1, 0.70: 2, 0.80: 3, 0.90: 4}, fade=True),
}


def summarize(res):
    n = len(res)
    pnl = [r[0] for r in res]
    mean = sum(pnl) / n
    se = math.sqrt(sum((x - mean) ** 2 for x in pnl) / (n - 1)) / math.sqrt(n) if n > 1 else 0.0
    staked = sum(r[1] for r in res)
    return n, mean, se, sum(pnl) / staked * 100, sum(r[2] for r in res) / n


def test(path: str):
    rows = [json.loads(l) for l in open(path)]
    rows = [r for r in rows if len(r["candles"]) > 30]
    cut = sorted(r["close_ts"] for r in rows)[len(rows) // 2]
    print(f"{len(rows)} games with 1-minute quotes\n")

    print("What you pay vs how often it wins, the first time a side reaches each price in-game:")
    for th in THRESHOLDS + (0.95,):
        w = c = k = 0
        for r in rows:
            for side in ("yes", "no"):
                for _t, q in quotes(r):
                    if th <= q[side] < th + 0.05:
                        k += 1
                        w += r["result"] == side
                        c += q[side] + fee(q[side])
                        break
        if k:
            print(f"  reaches {th:.2f}: n={k:>5}  wins {w / k:.3f}  cost incl. fee {c / k:.3f}  edge {100 * (w - c) / k:+.2f}c")

    print("\nStaking plans ($ per game; t = mean / standard error across games):")
    for name, kw in PLANS.items():
        out = [(r["close_ts"], play(r, **kw)) for r in rows]
        res = [x for _, x in out if x]
        if len(res) < 30:
            continue
        n, mean, se, roi, nb = summarize(res)
        a = summarize([x for t, x in out if x and t < cut])
        b = summarize([x for t, x in out if x and t >= cut])
        print(f"  {name:<46} games={n:>5} buys/game={nb:4.1f} pnl=${mean:+.3f} ±{se:.3f} "
              f"t={mean / se:+5.1f} roi={roi:+6.2f}%  halves {a[3]:+6.2f}% / {b[3]:+6.2f}%")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", choices=("collect", "test"))
    ap.add_argument("--src", default="data/settled.jsonl")
    ap.add_argument("--data", default="data/minute.jsonl")
    a = ap.parse_args()
    collect(a.src, a.data) if a.cmd == "collect" else test(a.data)
