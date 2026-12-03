"""Two-step download for a whole category over a long period (archive included).

    python -m kalshi_bot.archive_sample list  --category Sports --since 2026-01-01
    python -m kalshi_bot.archive_sample fetch --category Sports --max-markets 30000

Kalshi's archive serves price history one market at a time and is rate limited,
so `list` first records every qualifying settled market (cheap), then `fetch`
downloads hourly quotes for an even random sample of events from every month.
Run a single process: the rate limit is shared, parallel runs only collide.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import time
from collections import defaultdict

from .client import KalshiClient, KalshiError
from .collect import KEEP, _iso
from .collect_category import candles_for


def do_list(category, since, min_volume, out):
    client = KalshiClient(min_interval=0.26)
    since_ts = int(_iso(since + "T00:00:00Z"))
    series = sorted(client.get("/series", category=category).get("series") or [], key=lambda s: s["ticker"])
    done = set()
    if os.path.exists(out + ".done"):
        done = set(open(out + ".done").read().split())
    n = 0
    with open(out, "a") as fh, open(out + ".done", "a") as dh:
        for i, s in enumerate(series):
            st = s["ticker"]
            if st in done:
                continue
            try:
                found = [(m, False) for m in client.markets(series_ticker=st, mve_filter="exclude", status="settled")]
                for m in client.paginate("/historical/markets", "markets", series_ticker=st, limit=1000):
                    if _iso(m["close_time"]) < since_ts:
                        break                                  # archive pages run newest to oldest
                    found.append((m, True))
            except KalshiError as exc:
                print(f"  {st}: {exc}", flush=True)
                continue
            for m, archived in found:
                if (m.get("result") not in ("yes", "no") or float(m.get("volume_fp") or 0) < min_volume
                        or _iso(m["close_time"]) < since_ts):
                    continue
                row = {k: m.get(k) for k in KEEP}
                row.update(series=st, category=category, fee_type=s.get("fee_type"), fee_multiplier=s.get("fee_multiplier"),
                           tags=s.get("tags"), series_title=s.get("title"), archived=archived)
                fh.write(json.dumps(row) + "\n")
                n += 1
            dh.write(st + "\n")
            fh.flush(); dh.flush()
            if i % 200 == 0:
                print(f"  series {i}/{len(series)} markets={n}", flush=True)
    print(f"done: {n} markets listed -> {out}")


def do_fetch(listing, out, max_markets, since, seed=7, tag=None, exclude=None):
    client = KalshiClient(min_interval=0.26)
    since_ts, now = int(_iso(since + "T00:00:00Z")), int(time.time())
    rows = {}
    for l in open(listing):
        r = json.loads(l)
        if tag and tag not in (r.get("tags") or []):
            continue
        rows[r["ticker"]] = r
    if exclude:                                                  # fresh markets only: drop whole events seen before
        seen_events = {json.loads(l)["event_ticker"] for l in open(exclude)}
        rows = {t: r for t, r in rows.items() if r["event_ticker"] not in seen_events}
    by_month = defaultdict(lambda: defaultdict(list))            # month -> event -> markets
    for r in rows.values():
        by_month[r["close_time"][:7]][r["event_ticker"]].append(r)
    # Same number of markets from every month, whole events at a time, random order.
    rng = random.Random(seed)
    quota = max_markets // max(len(by_month), 1)
    picked = []
    for month in sorted(by_month):
        events = sorted(by_month[month])
        rng.shuffle(events)
        got = 0
        for e in events:
            if got >= quota:
                break
            picked += by_month[month][e]
            got += len(by_month[month][e])
        print(f"  {month}: {sum(len(v) for v in by_month[month].values()):>7} listed, {got:>6} sampled "
              f"({got / max(sum(len(v) for v in by_month[month].values()), 1) * 100:.1f}%)", flush=True)
    done = set()
    if os.path.exists(out):
        done = {json.loads(l)["ticker"] for l in open(out)}
    rng.shuffle(picked)                                          # so a partial run is still an even sample
    n = 0
    with open(out, "a") as fh:
        for r in picked:
            if r["ticker"] in done:
                continue
            try:
                r["candles"] = candles_for(client, r, r["archived"], since_ts, now)
            except KalshiError as exc:
                print(f"  candles failed for {r['ticker']}: {exc}", flush=True)
                continue
            fh.write(json.dumps(r) + "\n")
            n += 1
            if n % 1000 == 0:
                fh.flush()
                print(f"  fetched {n}/{len(picked) - len(done)}", flush=True)
    print(f"done: {n} markets -> {out}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", choices=("list", "fetch"))
    ap.add_argument("--category", default="Sports")
    ap.add_argument("--since", default="2026-01-01")
    ap.add_argument("--min-volume", type=float, default=10000)
    ap.add_argument("--max-markets", type=int, default=30000)
    ap.add_argument("--tag", help="fetch: only series with this tag, e.g. Football")
    ap.add_argument("--exclude", help="fetch: skip events already present in this data file (out-of-sample draw)")
    ap.add_argument("--out", help="fetch: output file")
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    base = f"data/{a.category.lower().replace(' ', '_')}_2026"
    if a.cmd == "list":
        do_list(a.category, a.since, a.min_volume, base + "_list.jsonl")
    else:
        do_fetch(base + "_list.jsonl", a.out or base + ".jsonl", a.max_markets, a.since, a.seed, a.tag, a.exclude)
