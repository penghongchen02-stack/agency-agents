"""Live scan for multi-outcome arbitrage on real Kalshi order books.

    python -m kalshi_bot.arb

In an event flagged mutually exclusive, at most one market resolves YES, so:
  * buy-all-NO  : buying NO on all n outcomes pays at least n-1. Risk-free
                  profit when sum(yes bids) > 1 + fees.
  * buy-all-YES : buying YES on every outcome pays 1 only if the list is
                  exhaustive (often it is not: "someone else" can win), so it
                  is reported separately and is NOT risk-free.
"""
from __future__ import annotations

from .client import KalshiClient
from .fees import taker_fee_per_contract as fee


def _f(x):
    return float(x) if x not in (None, "") else 0.0


def scan(client: KalshiClient | None = None, min_size: float = 1.0):
    client = client or KalshiClient()
    events = n_me = 0
    found = {"no": [], "yes": []}
    for e in client.paginate("/events", "events", status="open", with_nested_markets="true", limit=200):
        events += 1
        ms = [m for m in e.get("markets") or [] if m.get("status") == "active"]
        if not e.get("mutually_exclusive") or len(ms) < 2:
            continue
        n_me += 1
        bids = [(_f(m["yes_bid_dollars"]), _f(m["yes_bid_size_fp"])) for m in ms]
        asks = [(_f(m["yes_ask_dollars"]), _f(m["yes_ask_size_fp"])) for m in ms]
        # buy every NO at (1 - yes_bid); payoff >= n - 1
        if all(b > 0 and s >= min_size for b, s in bids):
            cost = sum(1 - b + fee(1 - b) for b, _ in bids)
            edge = (len(ms) - 1) - cost
            if edge > 0:
                found["no"].append((edge, min(s for _, s in bids), e["event_ticker"], e.get("title"), len(ms)))
        # buy every YES; payoff 1 only if outcomes are exhaustive
        if all(0 < a < 1 and s >= min_size for a, s in asks):
            cost = sum(a + fee(a) for a, _ in asks)
            if cost < 1:
                found["yes"].append((1 - cost, min(s for _, s in asks), e["event_ticker"], e.get("title"), len(ms)))
    print(f"scanned {events} open events, {n_me} mutually exclusive with 2+ active markets")
    for key, label in (("no", "buy-all-NO (risk-free if filled)"), ("yes", "buy-all-YES (only if outcomes are exhaustive)")):
        rows = sorted(found[key], reverse=True)
        print(f"\n{label}: {len(rows)} opportunities after fees")
        for edge, size, tk, title, n in rows[:15]:
            print(f"  +{edge * 100:5.2f}c per set  size {size:8.0f}  ${edge * size:8.2f} max  {n:>2} legs  {tk}  {title}")
    return found


if __name__ == "__main__":
    scan()
