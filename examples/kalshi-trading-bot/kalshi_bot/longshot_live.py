"""Run the longshot plan on LIVE Kalshi markets.

    python -m kalshi_bot.longshot_live              # paper: real live prices, no real orders
    python -m kalshi_bot.longshot_live --live       # real orders (needs your Kalshi API key on this machine)

Plan: on every live market, on either side (YES or NO), put $0.25 on anything asking 1-10c
and $0.50 on anything asking 10-20c. One bet per market, side and band. Bought at the ask,
taker fee paid, held to the end.

"Live" here = open, closes within the next 24 hours, and has traded at least 1,000 contracts.
Whole contracts only: as many as the stake buys, at least one.
"""
from __future__ import annotations

import argparse
import json
import os
import time
from collections import defaultdict
from datetime import datetime, timezone

from .client import KalshiClient
from .fees import taker_fee_per_contract as fee

STATE, REPORT = "data/longshot_live_state.json", "data/longshot_live.md"   # git-ignored; copy into results/ to save a snapshot
PLAN = "longshot"


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")


def scan(c, st, live_broker=None):
    t = int(time.time())
    cur, new = None, 0
    while True:
        d = c.get("/markets", status="open", limit=1000, min_close_ts=t + 120, max_close_ts=t + 86400, cursor=cur)
        for m in d.get("markets", []):
            if float(m.get("volume_fp") or 0) < 1000 or m.get("market_type", "binary") != "binary":
                continue
            for side in (("no",) if PLAN == "no" else ("yes", "no")):
                try:
                    p = float(m.get(f"{side}_ask_dollars") or 0)
                except ValueError:
                    continue
                if PLAN == "no":
                    if not 0.01 <= p <= 0.99:
                        continue
                    band, stake = "any", 0.25
                elif 0.01 <= p <= 0.10:
                    band, stake = "1-10c", 0.25
                elif 0.10 < p <= 0.20:
                    band, stake = "10-20c", 0.50
                else:
                    continue
                key = f"{m['ticker']}|{side}|{band}"
                if key in st["bets"]:
                    continue
                cost = p + fee(p, 1.0)
                n = round(stake / cost, 4) if PLAN == "no" else max(1, int(stake // cost))   # NO plan: exactly $0.25 (fractional contracts)
                if live_broker is not None:
                    n = live_broker.buy(m["ticker"], side, n, p, {"band": band})
                    if not n:
                        continue
                st["bets"][key] = dict(ticker=m["ticker"], event=m["event_ticker"], side=side, band=band, price=p, n=n, cost=round(n * cost, 4),
                                       at=now(), close=m["close_time"], title=(m.get("title") or "")[:80], result=None, pnl=None)
                new += 1
        cur = d.get("cursor")
        if not cur or not d.get("markets"):
            break
    return new


def settle(c, st):
    t = time.time()
    k = 0
    for b in st["bets"].values():
        if b["result"] is not None or datetime.fromisoformat(b["close"].replace("Z", "+00:00")).timestamp() > t:
            continue
        if k >= 300:
            break
        k += 1
        try:
            m = c.get(f"/markets/{b['ticker']}").get("market", {})
        except Exception:
            continue
        if m.get("result") in ("yes", "no"):
            b["result"] = m["result"]
            b["pnl"] = round(b["n"] * (1.0 if m["result"] == b["side"] else 0.0) - b["cost"], 4)


def report(st, mode):
    cat = lambda b: b["ticker"].split("-")[0]
    done = [b for b in st["bets"].values() if b["result"] is not None]
    openb = [b for b in st["bets"].values() if b["result"] is None]
    L = [f"# {'Buy NO on everything' if PLAN == 'no' else 'Longshot plan'}, live run ({mode})", "", f"Started {st['started']} UTC. Updated {now()} UTC. Scans: {st['scans']}.", "",
         f"- Bets placed: {len(st['bets']):,} (${sum(b['cost'] for b in st['bets'].values()):,.2f})",
         f"- Still open: {len(openb):,} (${sum(b['cost'] for b in openb):,.2f})",
         f"- Finished: {len(done):,}, staked ${sum(b['cost'] for b in done):,.2f}, won {sum(b['pnl'] > 0 for b in done):,}, "
         f"result ${sum(b['pnl'] for b in done):+,.2f}" + (f" ({sum(b['pnl'] for b in done) / sum(b['cost'] for b in done) * 100:+.1f}%)" if done else ""), ""]
    if done:
        g = defaultdict(list)
        for b in done:
            g[cat(b)].append(b)
        L += ["| Market family | Finished bets | Won | Staked | Result |", "|---|---|---|---|---|"]
        for k, v in sorted(g.items(), key=lambda kv: -sum(b["cost"] for b in kv[1]))[:40]:
            L.append(f"| {k} | {len(v)} | {sum(b['pnl'] > 0 for b in v)} | ${sum(b['cost'] for b in v):.2f} | ${sum(b['pnl'] for b in v):+.2f} |")
    os.makedirs("results", exist_ok=True)
    open(REPORT, "w").write("\n".join(L) + "\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--live", action="store_true", help="place real orders")
    ap.add_argument("--interval", type=int, default=300)
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--plan", choices=("longshot", "no"), default="longshot", help="no = $0.25 on NO in every live market")
    a = ap.parse_args()
    global PLAN, STATE, REPORT
    PLAN = a.plan
    if PLAN == "no":
        STATE, REPORT = "data/no_live_state.json", "data/no_live.md"
    c = KalshiClient(min_interval=0.3)
    broker = None
    if a.live:
        if not c.can_trade:
            raise SystemExit("--live needs KALSHI_API_KEY_ID and KALSHI_PRIVATE_KEY_PATH set on this machine")
        from .broker import LiveBroker
        broker = LiveBroker(c, "data/longshot_live_broker.json")
    st = json.load(open(STATE)) if os.path.exists(STATE) else {"started": now(), "scans": 0, "bets": {}}
    while True:
        try:
            settle(c, st)
            new = scan(c, st, broker)
            st["scans"] += 1
            json.dump(st, open(STATE, "w"))
            report(st, "REAL MONEY" if a.live else "paper")
            print(f"{now()} scan {st['scans']}: {new} new bets, {len(st['bets'])} total", flush=True)
        except Exception as e:
            print(f"{now()} error: {e}", flush=True)
        if a.once:
            break
        time.sleep(a.interval)


if __name__ == "__main__":
    main()
