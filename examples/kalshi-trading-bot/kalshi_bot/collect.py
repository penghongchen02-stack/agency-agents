"""Download real settled Kalshi markets plus their hourly quote history.

Output is a JSONL file (one settled market per line) used by the backtester:
    python -m kalshi_bot.collect --days 21 --min-volume 500
"""
from __future__ import annotations

import argparse
import json
import os
import time
import zlib

from .client import KalshiClient

KEEP = ("ticker", "event_ticker", "title", "open_time", "close_time", "result",
        "volume_fp", "open_interest_fp", "settlement_value_dollars", "expected_expiration_time")


def _f(x) -> float | None:
    return float(x) if x not in (None, "") else None


def slim_candle(c: dict) -> list:
    """[end_ts, yes_bid, yes_ask, last_price, volume] at candle close.
    Live candles use `close_dollars`/`volume_fp`; archived ones use `close`/`volume`."""
    def close(d):
        return _f(d.get("close_dollars", d.get("close")))
    return [c["end_period_ts"], close(c["yes_bid"]), close(c["yes_ask"]), close(c["price"]),
            _f(c.get("volume_fp", c.get("volume")))]


def sampled(event_ticker: str, k: int) -> bool:
    """Deterministic 1-in-k sample by event, so every market of a kept event is kept."""
    return k <= 1 or zlib.crc32(event_ticker.encode()) % k == 0


def collect(days: float, min_volume: float, out: str, period: int = 60, client: KalshiClient | None = None,
            end_days_ago: float = 0.0, sample: int = 1):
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
                if float(m.get("volume_fp") or 0) < min_volume or not sampled(m["event_ticker"], sample):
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


def collect_historical(since: str, min_volume: float, out: str, sample: int, period: int = 60,
                       client: KalshiClient | None = None):
    """Archived markets (settled before GET /historical/cutoff). The archive has no time
    filter and serves candles one market at a time, so this pages newest-to-oldest until
    `since` and is best used with a sample."""
    client = client or KalshiClient()
    stop = _iso(since + "T00:00:00Z")
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    done = set()
    if os.path.exists(out):
        with open(out) as fh:
            done = {json.loads(line)["ticker"] for line in fh}
    series_cache: dict[str, dict] = {}
    seen = saved = old_pages = 0
    cursor = None
    with open(out, "a") as fh:
        while True:
            data = client.get("/historical/markets", limit=1000, mve_filter="exclude", cursor=cursor)
            ms = data.get("markets") or []
            if not ms:
                break
            seen += len(ms)
            old_pages = old_pages + 1 if all(_iso(m["close_time"]) < stop for m in ms) else 0
            for m in ms:
                if (m.get("result") not in ("yes", "no") or m["ticker"] in done or _iso(m["close_time"]) < stop
                        or float(m.get("volume_fp") or 0) < min_volume or not sampled(m["event_ticker"], sample)):
                    continue
                hi = int(_iso(m["close_time"])) + 3600
                lo = max(int(_iso(m["open_time"])), hi - 45 * 86400)
                try:
                    cs = client.get(f"/historical/markets/{m['ticker']}/candlesticks", start_ts=lo, end_ts=hi,
                                    period_interval=period).get("candlesticks") or []
                except Exception as exc:
                    print(f"  candles failed for {m['ticker']}: {exc}", flush=True)
                    continue
                st = m["event_ticker"].split("-")[0]
                if st not in series_cache:
                    try:
                        sr = client.series(st)
                        series_cache[st] = {"category": sr.get("category"), "fee_type": sr.get("fee_type"),
                                            "fee_multiplier": sr.get("fee_multiplier")}
                    except Exception:
                        series_cache[st] = {"category": None, "fee_type": None, "fee_multiplier": 1}
                row = {k: m.get(k) for k in KEEP}
                row.update(series=st, **series_cache[st])
                row["candles"] = [slim_candle(c) for c in cs]
                fh.write(json.dumps(row) + "\n")
                saved += 1
            fh.flush()
            if seen % 50000 < 1000:
                print(f"  seen={seen} saved={saved} at {ms[-1]['close_time']}", flush=True)
            cursor = data.get("cursor")
            if not cursor or old_pages >= 5:
                break
    print(f"done: {saved} archived markets -> {out}")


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
    ap.add_argument("--sample", type=int, default=1, help="keep 1 in N events (deterministic)")
    ap.add_argument("--historical-since", default=None, metavar="YYYY-MM-DD",
                    help="read the archive (markets settled before the historical cutoff) back to this date")
    a = ap.parse_args()
    if a.historical_since:
        collect_historical(a.historical_since, a.min_volume, a.out, a.sample, a.period)
    else:
        collect(a.days, a.min_volume, a.out, a.period, end_days_ago=a.end_days_ago, sample=a.sample)
