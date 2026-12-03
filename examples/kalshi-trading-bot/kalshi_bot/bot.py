"""Trading loop: scan real Kalshi markets, apply the rule, trade, settle.

    python -m kalshi_bot.bot                  # paper trading on live data (default)
    python -m kalshi_bot.bot --once           # single scan, then exit
    python -m kalshi_bot.bot --live           # real orders (needs API credentials)
"""
from __future__ import annotations

import argparse
import math
import time
from datetime import datetime, timezone

from .broker import LiveBroker, PaperBroker
from .client import DEMO_URL, PROD_URL, KalshiClient, KalshiError
from .config import LIMITS, RULE
from .strategy import decide


def log(msg: str):
    print(f"[{datetime.now(timezone.utc):%Y-%m-%d %H:%M:%S}Z] {msg}", flush=True)


def _ts(s: str | None) -> float | None:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp() if s else None


def _f(x) -> float | None:
    return float(x) if x not in (None, "") else None


class Bot:
    def __init__(self, client: KalshiClient, broker: PaperBroker):
        self.client, self.broker = client, broker
        self.series_cache: dict[str, dict] = {}

    def series_info(self, series: str) -> dict:
        if series not in self.series_cache:
            try:
                s = self.client.series(series)
                self.series_cache[series] = {"category": s.get("category"),
                                             "fee_multiplier": s.get("fee_multiplier") or 1.0}
            except KalshiError:
                return {"category": None, "fee_multiplier": 1.0}
        return self.series_cache[series]

    # ---- settle ---------------------------------------------------------
    def settle_positions(self):
        for ticker in list(self.broker.positions):
            try:
                m = self.client.market(ticker)
            except KalshiError as exc:
                log(f"settle check failed for {ticker}: {exc}")
                continue
            if m.get("result") in ("yes", "no"):
                pnl = self.broker.settle(ticker, m["result"])
                log(f"SETTLED {ticker} result={m['result']} pnl={pnl:+.2f} cash={self.broker.cash:.2f}")

    # ---- scan + trade ---------------------------------------------------
    def exposure(self) -> tuple[float, dict[str, float]]:
        total, by_event = 0.0, {}
        for p in self.broker.positions.values():
            total += p["cost"]
            by_event[p["event"]] = by_event.get(p["event"], 0.0) + p["cost"]
        return total, by_event

    def scan(self) -> int:
        if not self.client.exchange_status().get("trading_active"):
            log("exchange trading is paused; skipping scan")
            return 0
        now = time.time()
        candidates, n = [], 0
        for m in self.client.markets(status="open", mve_filter="exclude"):
            n += 1
            if m["ticker"] in self.broker.positions or float(m.get("volume_fp") or 0) < LIMITS["min_volume"]:
                continue
            bid, ask = _f(m.get("yes_bid_dollars")), _f(m.get("yes_ask_dollars"))
            if decide(RULE, bid, ask) is None:      # cheap pre-filter on price alone
                continue
            series = m["event_ticker"].split("-")[0]
            info = self.series_info(series)
            sched = _ts(m.get("expected_expiration_time")) or _ts(m["close_time"])
            sig = decide(RULE, bid, ask, category=info["category"], series=series,
                         hours_to_close=(sched - now) / 3600, fee_multiplier=info["fee_multiplier"])
            if sig:
                candidates.append((m, series, info, sig))
        log(f"scanned {n} open markets, {len(candidates)} match the rule")

        placed = 0
        # Most liquid first: displayed quotes there are the most trustworthy.
        candidates.sort(key=lambda c: -float(c[0].get("volume_24h_fp") or 0))
        for m, series, info, sig in candidates:
            total, by_event = self.exposure()
            equity = self.broker.cash + total
            if len(self.broker.positions) >= LIMITS["max_positions"]:
                break
            budget = min(LIMITS["stake"], equity * LIMITS["max_total_exposure"] - total,
                         LIMITS["max_per_event"] - by_event.get(m["event_ticker"], 0.0), self.broker.cash)
            if budget < sig.price:
                continue
            # Re-check against the live book right before trading.
            try:
                book = self.client.orderbook(m["ticker"])
            except KalshiError:
                continue
            yes_bids, no_bids = book.get("yes_dollars") or [], book.get("no_dollars") or []
            if not yes_bids or not no_bids:
                continue
            bid, bid_sz = float(yes_bids[-1][0]), float(yes_bids[-1][1])
            ask, ask_sz = round(1 - float(no_bids[-1][0]), 4), float(no_bids[-1][1])
            sig = decide(RULE, bid, ask, category=info["category"], series=series,
                         fee_multiplier=info["fee_multiplier"])
            if sig is None:
                continue
            depth = ask_sz if sig.side == "yes" else bid_sz
            count = int(min(math.floor(budget / (sig.price + sig.fee)), math.floor(depth)))
            if count < 1:
                continue
            meta = {"event": m["event_ticker"], "series": series, "category": info["category"],
                    "fee_multiplier": info["fee_multiplier"], "title": m.get("title")}
            try:
                filled = self.broker.buy(m["ticker"], sig.side, count, sig.price, meta)
            except KalshiError as exc:
                log(f"order failed {m['ticker']}: {exc}")
                continue
            if filled:
                placed += 1
                log(f"BUY {filled} {sig.side.upper()} {m['ticker']} @ {sig.price:.3f} "
                    f"({info['category']}; {m.get('title')}) cash={self.broker.cash:.2f}")
        return placed

    def summary(self):
        st = self.broker.state
        closed = st["closed"]
        total, _ = self.exposure()
        wins = sum(c["pnl"] > 0 for c in closed)
        log(f"cash={st['cash']:.2f} open={len(st['positions'])} (${total:.2f} at cost) "
            f"closed={len(closed)} wins={wins} realized_pnl={sum(c['pnl'] for c in closed):+.2f}")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--live", action="store_true", help="place real orders")
    ap.add_argument("--demo", action="store_true", help="use Kalshi's demo exchange")
    ap.add_argument("--once", action="store_true", help="one scan then exit")
    ap.add_argument("--interval", type=int, default=600, help="seconds between scans")
    ap.add_argument("--cash", type=float, default=1000.0, help="paper starting cash")
    ap.add_argument("--state", default=None)
    a = ap.parse_args()

    client = KalshiClient(DEMO_URL if a.demo else PROD_URL)
    if a.live:
        broker = LiveBroker(client, a.state or "data/live_state.json")
        log("LIVE mode: real orders will be sent")
    else:
        broker = PaperBroker(a.state or "data/paper_state.json", a.cash)
        log("PAPER mode: real market data, simulated fills")
    bot = Bot(client, broker)
    while True:
        try:
            bot.settle_positions()
            bot.scan()
            bot.summary()
        except KalshiError as exc:
            log(f"scan error: {exc}")
        if a.once:
            return
        time.sleep(a.interval)


if __name__ == "__main__":
    main()
