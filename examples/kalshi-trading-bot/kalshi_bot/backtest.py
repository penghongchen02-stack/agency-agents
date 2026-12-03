"""Backtest entry rules on real settled Kalshi markets.

    python -m kalshi_bot.backtest scan            # edge by price band x category
    python -m kalshi_bot.backtest run             # the bot's configured rule, in/out of sample

Method: walk each market's hourly quote snapshots in time order, take the first
snapshot that satisfies the rule, buy at the displayed ask, pay the taker fee,
hold to settlement. No information from after the entry snapshot is used.
"""
from __future__ import annotations

import argparse
import json
import math
from collections import defaultdict
from datetime import datetime, timezone

from .strategy import Rule, decide


MIN_VOLUME = 10_000.0


def ts(s: str) -> float:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def load(path: str) -> list[dict]:
    rows = []
    with open(path) as fh:
        for line in fh:
            r = json.loads(line)
            r["close_ts"] = ts(r["close_time"])
            # Scheduled end, known before the outcome (close_time can be an early close).
            r["sched_ts"] = ts(r["expected_expiration_time"]) if r.get("expected_expiration_time") else r["close_ts"]
            rows.append(r)
    return rows


def simulate(row: dict, rule: Rule, min_volume: float = MIN_VOLUME) -> dict | None:
    """First qualifying snapshot -> one trade held to settlement.

    The volume filter uses contracts traded *up to the snapshot*. Filtering on a
    market's final volume would leak the outcome: upsets attract heavy trading.
    """
    cum = 0.0
    for end_ts, bid, ask, _last, vol in row["candles"]:
        if end_ts >= row["close_ts"]:
            break
        cum += vol or 0.0
        if cum < min_volume:
            continue
        sig = decide(rule, bid, ask, category=row.get("category"), series=row.get("series"),
                     hours_to_close=(row["sched_ts"] - end_ts) / 3600,
                     fee_multiplier=row.get("fee_multiplier") or 1.0)
        if sig:
            win = row["result"] == sig.side
            return {"ticker": row["ticker"], "event": row["event_ticker"], "series": row["series"],
                    "category": row.get("category"), "ts": end_ts, "side": sig.side, "price": sig.price,
                    "fee": sig.fee, "win": win, "pnl": (1.0 if win else 0.0) - sig.price - sig.fee}
    return None


def stats(trades: list[dict]) -> dict:
    """Per-contract results. Std error is clustered by event (legs of one game are correlated)."""
    n = len(trades)
    if not n:
        return {"n": 0}
    mean = sum(t["pnl"] for t in trades) / n
    by_event = defaultdict(float)
    for t in trades:
        by_event[t["event"]] += t["pnl"] - mean
    g = len(by_event)
    se = math.sqrt(sum(v * v for v in by_event.values()) * (g / (g - 1) if g > 1 else 1)) / n
    cost = sum(t["price"] + t["fee"] for t in trades) / n
    return {"n": n, "events": g, "win": sum(t["win"] for t in trades) / n,
            "price": sum(t["price"] for t in trades) / n, "pnl_c": mean * 100, "se_c": se * 100,
            "t": mean / se if se else 0.0, "roi_pct": mean / cost * 100}


def fmt(label: str, s: dict) -> str:
    if not s["n"]:
        return f"{label:<34} n=0"
    return (f"{label:<34} n={s['n']:>6} ev={s['events']:>5} win={s['win']:.3f} px={s['price']:.3f} "
            f"pnl={s['pnl_c']:+.2f}c ±{s['se_c']:.2f} t={s['t']:+.1f} roi={s['roi_pct']:+.2f}%")


def run_rule(rows: list[dict], rule: Rule) -> list[dict]:
    return [t for t in (simulate(r, rule) for r in rows) if t]


BANDS = [(0.03, 0.10), (0.10, 0.20), (0.20, 0.35), (0.35, 0.50), (0.50, 0.65), (0.65, 0.80),
         (0.80, 0.90), (0.90, 0.95), (0.95, 0.98)]


def scan(rows: list[dict], max_spread: float):
    cats = sorted({r.get("category") or "?" for r in rows})
    for lo, hi in BANDS:
        print(f"\n== buy at ask in [{lo:.2f}, {hi:.2f}), spread <= {max_spread:.2f}")
        rule = Rule(lo=lo, hi=hi - 1e-6, max_spread=max_spread)
        trades = run_rule(rows, rule)
        print(fmt("ALL", stats(trades)))
        for c in cats:
            sub = [t for t in trades if (t["category"] or "?") == c]
            if len(sub) >= 50:
                print(fmt("  " + c, stats(sub)))


def split_report(rows: list[dict], rule: Rule):
    trades = sorted(run_rule(rows, rule), key=lambda t: t["ts"])
    print(fmt("full period", stats(trades)))
    if len(trades) < 20:
        return trades
    cut = trades[len(trades) // 2]["ts"]
    print(fmt("first half (in-sample)", stats([t for t in trades if t["ts"] < cut])))
    print(fmt("second half (out-of-sample)", stats([t for t in trades if t["ts"] >= cut])))
    days = defaultdict(float)
    for t in trades:
        days[datetime.fromtimestamp(t["ts"], timezone.utc).strftime("%m-%d")] += t["pnl"]
    pos = sum(v > 0 for v in days.values())
    print(f"profitable days: {pos}/{len(days)}   worst day {min(days.values()):+.2f}  best day {max(days.values()):+.2f} (1 contract per trade, $)")
    return trades


if __name__ == "__main__":
    from .config import RULE
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", choices=("scan", "run"))
    ap.add_argument("--data", default="data/settled.jsonl")
    ap.add_argument("--max-spread", type=float, default=0.03)
    a = ap.parse_args()
    rows = load(a.data)
    print(f"{len(rows)} settled markets loaded")
    if a.cmd == "scan":
        scan(rows, a.max_spread)
    else:
        split_report(rows, RULE)
