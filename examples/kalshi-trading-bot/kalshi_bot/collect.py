"""Download real settled Kalshi markets plus their hourly quote history.

Output is a JSONL file (one settled market per line) used by the backtester:
    python -m kalshi_bot.collect --days 21 --min-volume 500
"""
from __future__ import annotations

import argparse
import json
import os
import time

from .client import KalshiClient

KEEP = ("ticker", "event_ticker", "title", "open_time", "close_time", "result",
        "volume_fp", "open_interest_fp", "settlement_value_dollars", "expected_expiration_time")


def _f(x) -> float | None:
    return float(x) if x not in (None, "") else None


def slim_candle(c: dict) -> list:
    """[end_ts, yes_bid, yes_ask, last_price, volume] at candle close."""
    return [c["end_period_ts"], _f(c["yes_bid"].get("close_dollars")), _f(c["yes_ask"].get("close_dollars")),
            _f(c["price"].get("close_dollars")), _f(c.get("volume_fp"))]


def collect(days: float, min_volume: float, out: str, period: int = 60, client: KalshiClient | None = None,
            end_days_ago: float = 0.0):
    client = client or KalshiClient()
    now = int(time.time() - end_days_ago * 86400)
    start = now - int(days * 86400)
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)

    done = set()
    if os.path.exists(out):
        with open(out) as fh:
            done = {json.loads(line)["ticker"] for line in fh}

    series_cache: dict[str, dict] = {}
    seen = total = 0
    # Walk day by day and flush each day, so an interrupted run resumes cleanly
    # and partial data is usable while the download continues.
    day = start
    with open(out, "a") as fh:
        while day < now:
            hi = min(day + 86400, now)
            picked = []
            for m in client.markets(status="settled", mve_filter="exclude", min_close_ts=day, max_close_ts=hi):
                seen += 1
                if m.get("result") not in ("yes", "no") or m["ticker"] in done:
                    continue
                if float(m.get("volume_fp") or 0) < min_volume:
                    continue
                picked.append(m)
                done.add(m["ticker"])
            _write_day(client, picked, period, series_cache, fh)
            fh.flush()
            total += len(picked)
            print(f"  through {time.strftime('%Y-%m-%d %H:%M', time.gmtime(hi))}: seen={seen} saved={total}", flush=True)
            day = hi
    print(f"done: {total} new markets -> {out}")


def _write_day(client, picked, period, series_cache, fh):
    for i in range(0, len(picked), 25):
        chunk = picked[i:i + 25]
        lo = min(int(_iso(m["open_time"])) for m in chunk)
        hi = max(int(_iso(m["close_time"])) for m in chunk) + 3600
        lo = max(lo, hi - 45 * 86400)
        try:
            candles = client.candlesticks([m["ticker"] for m in chunk], lo, hi, period)
        except Exception:
            # Batch exceeded the 10k-candle cap (one long-lived market in the
            # chunk): fall back to one request per market with its own window.
            candles = {}
            for m in chunk:
                mhi = int(_iso(m["close_time"])) + 3600
                mlo = max(int(_iso(m["open_time"])), mhi - 45 * 86400)
                try:
                    candles.update(client.candlesticks([m["ticker"]], mlo, mhi, period))
                except Exception as exc:
                    print(f"  candles failed for {m['ticker']}: {exc}", flush=True)
        for m in chunk:
            st = m["event_ticker"].split("-")[0]
            if st not in series_cache:
                try:
                    s = client.series(st)
                    series_cache[st] = {"category": s.get("category"), "fee_type": s.get("fee_type"),
                                        "fee_multiplier": s.get("fee_multiplier")}
                except Exception:
                    series_cache[st] = {"category": None, "fee_type": None, "fee_multiplier": 1}
            row = {k: m.get(k) for k in KEEP}
            row.update(series=st, **series_cache[st])
            row["candles"] = [slim_candle(c) for c in candles.get(m["ticker"], [])]
            fh.write(json.dumps(row) + "\n")


def _iso(s: str) -> float:
    from datetime import datetime
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--days", type=float, default=21)
    ap.add_argument("--min-volume", type=float, default=500)
    ap.add_argument("--period", type=int, default=60, choices=(1, 60, 1440))
    ap.add_argument("--end-days-ago", type=float, default=0.0, help="shift the window back (for parallel runs)")
    ap.add_argument("--out", default="data/settled.jsonl")
    a = ap.parse_args()
    collect(a.days, a.min_volume, a.out, a.period, end_days_ago=a.end_days_ago)
