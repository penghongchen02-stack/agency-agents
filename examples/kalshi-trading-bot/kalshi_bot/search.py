"""Search for an edge inside one category, with an honest train/validate split.

    python -m kalshi_bot.search --category Sports --train "data/live*.jsonl" --validate "data/part*.jsonl"

Every (series, side, price band) cell is scored on the training period. Cells that
look profitable there are then checked once on a later, untouched period. With
thousands of cells some will look good by luck; only the validation column counts.
"""
from __future__ import annotations

import argparse
import glob
from collections import defaultdict

from .backtest import load, stats
from .fees import taker_fee_per_contract as fee
from .lab import snaps

BANDS = [(0.03, 0.15), (0.15, 0.35), (0.35, 0.50), (0.50, 0.65), (0.65, 0.85), (0.85, 0.95), (0.95, 0.99)]


def cells(rows, category, key):
    """First tradable snapshot of each market -> one YES trade and one NO trade, bucketed."""
    out = defaultdict(list)
    for r in rows:
        if r.get("category") != category:
            continue
        for _i, t, bid, ask in snaps(r):
            for side, p in (("yes", ask), ("no", round(1 - bid, 4))):
                for lo, hi in BANDS:
                    if lo <= p < hi:
                        f = fee(p, r.get("fee_multiplier") or 1.0)
                        tr = {"event": r["event_ticker"], "ts": t, "price": p, "fee": f, "win": r["result"] == side,
                              "pnl": (1.0 if r["result"] == side else 0.0) - p - f}
                        out[(key(r), side, lo, hi)].append(tr)
                        out[("ALL", side, lo, hi)].append(tr)
            break
    return out


def read(pattern):
    rows, seen = [], set()
    for path in sorted(glob.glob(pattern)):
        for r in load(path):
            if r["ticker"] not in seen and r["result"] in ("yes", "no"):
                seen.add(r["ticker"])
                rows.append(r)
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--category", default="Sports")
    ap.add_argument("--train", default="data/live*.jsonl")
    ap.add_argument("--validate", default="data/part*.jsonl")
    ap.add_argument("--min-events", type=int, default=60)
    ap.add_argument("--min-t", type=float, default=2.0)
    a = ap.parse_args()
    key = lambda r: r["series"]
    tr, va = cells(read(a.train), a.category, key), cells(read(a.validate), a.category, key)
    tested, picks = 0, []
    for k, trades in tr.items():
        s = stats(trades)
        if s["events"] < a.min_events:
            continue
        tested += 1
        if s["t"] >= a.min_t and s["pnl_c"] > 0:
            picks.append((s["t"], k, s))
    print(f"{tested} cells tested on training data, {len(picks)} look profitable there (t >= {a.min_t})")
    print(f"expected by pure luck: about {tested * 0.023:.0f}\n")
    held = 0
    for _t, k, s in sorted(picks, reverse=True):
        v = stats(va.get(k, []))
        ok = v["n"] >= 30 and v["pnl_c"] > 0 and v["t"] > 1
        held += ok
        vs = (f"n={v['n']:>5} pnl={v['pnl_c']:+6.2f}c t={v['t']:+5.1f} roi={v['roi_pct']:+6.2f}%" if v["n"] else "no trades")
        print(f"{k[0]:<24} {k[1].upper():<3} {k[2]:.2f}-{k[3]:.2f}  train n={s['n']:>5} ev={s['events']:>4} "
              f"pnl={s['pnl_c']:+6.2f}c t={s['t']:+5.1f} | validate {vs}  {'HELD' if ok else ''}")
    print(f"\n{held} of {len(picks)} held up on the validation period")


if __name__ == "__main__":
    main()
