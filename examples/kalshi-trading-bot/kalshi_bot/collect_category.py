"""Download every market of one Kalshi category over a long period, open ones included.

    python -m kalshi_bot.collect_category --category Politics --since 2026-01-01

Unlike collect.py (which walks all settled markets by date), this goes series by
series, so it can reach the historical archive efficiently and also picks up
markets that are still open. Open markets are saved with result "open" and the
current bid, so a simulation can value positions that have not resolved yet.
"""
from __future__ import annotations

import argparse
import json
import os
import time

from .client import KalshiClient, KalshiError
from .collect import KEEP, _iso, sampled, slim_candle

CHUNK = 4000 * 3600          # seconds of hourly candles per request


def candles_for(client, m, archived, since_ts, now):
    lo = max(int(_iso(m["open_time"])), since_ts - 30 * 86400)
    hi = min(int(_iso(m["close_time"])) + 3600, now)
    out = []
    while lo < hi:
        end = min(lo + CHUNK, hi)
        if archived:
            cs = client.get(f"/historical/markets/{m['ticker']}/candlesticks", start_ts=lo, end_ts=end,
                            period_interval=60).get("candlesticks") or []
        else:
            cs = client.candlesticks([m["ticker"]], lo, end, 60).get(m["ticker"], [])
        out += [slim_candle(c) for c in cs]
        lo = end
    seen, uniq = set(), []
    for c in out:                      # chunk boundaries can repeat a candle
        if c[0] not in seen:
            seen.add(c[0])
            uniq.append(c)
    return uniq


def collect(category, since, min_volume, out, shard=0, shards=1, sample=1, settled_only=False):
    client = KalshiClient()
    since_ts, now = int(_iso(since + "T00:00:00Z")), int(time.time())
    series = sorted(s["ticker"] for s in client.get("/series", category=category).get("series") or [])
    series = [s for i, s in enumerate(series) if i % shards == shard]
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    done = set()
    if os.path.exists(out):
        done = {json.loads(l)["ticker"] for l in open(out)}
    saved = 0
    with open(out, "a") as fh:
        for n, st in enumerate(series):
            try:
                info = client.series(st)
                found = [(m, False) for m in client.markets(series_ticker=st, mve_filter="exclude",
                                                            status="settled" if settled_only else None)]
                for m in client.paginate("/historical/markets", "markets", series_ticker=st, limit=1000):
                    if _iso(m["close_time"]) < since_ts - 30 * 86400:
                        break                      # archive pages run newest to oldest
                    found.append((m, True))
            except KalshiError as exc:
                print(f"  {st}: {exc}", flush=True)
                continue
            for m, archived in found:
                settled = m.get("result") in ("yes", "no")
                is_open = m.get("status") == "active"
                if m["ticker"] in done or not (settled or is_open) or float(m.get("volume_fp") or 0) < min_volume:
                    continue
                if (settled_only and not settled) or not sampled(m["event_ticker"], sample):
                    continue
                if settled and _iso(m["close_time"]) < since_ts:
                    continue
                try:
                    cs = candles_for(client, m, archived, since_ts, now)
                except KalshiError as exc:
                    print(f"  candles failed for {m['ticker']}: {exc}", flush=True)
                    continue
                row = {k: m.get(k) for k in KEEP}
                row.update(series=st, category=info.get("category"), fee_type=info.get("fee_type"),
                           fee_multiplier=info.get("fee_multiplier"), candles=cs)
                if not settled:
                    row.update(result="open", yes_bid=m.get("yes_bid_dollars"), yes_ask=m.get("yes_ask_dollars"))
                fh.write(json.dumps(row) + "\n")
                done.add(m["ticker"])
                saved += 1
            fh.flush()
            if n % 100 == 0:
                print(f"  series {n}/{len(series)} saved={saved}", flush=True)
    print(f"done: {saved} markets -> {out}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--category", default="Politics")
    ap.add_argument("--since", default="2026-01-01")
    ap.add_argument("--min-volume", type=float, default=10000)
    ap.add_argument("--out", default=None)
    ap.add_argument("--shard", type=int, default=0)
    ap.add_argument("--shards", type=int, default=1, help="split the series list for parallel runs")
    ap.add_argument("--sample", type=int, default=1, help="keep 1 in N events (deterministic)")
    ap.add_argument("--settled-only", action="store_true")
    a = ap.parse_args()
    collect(a.category, a.since, a.min_volume, a.out or f"data/cat_{a.category.lower()}_{a.shard}.jsonl", a.shard,
            a.shards, a.sample, a.settled_only)
