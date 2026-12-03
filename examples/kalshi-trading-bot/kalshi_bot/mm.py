"""Market making tested against the real trade tape.

    python -m kalshi_bot.mm fetch --max-markets 2500     # download every trade for sampled games
    python -m kalshi_bot.mm test                         # replay quoting strategies against them

Method. Quotes come from 1-minute candles (data/minute.jsonl); our bot only ever sees a
quote that is already at least one full candle old, so there is no lookahead. Each minute
the bot rests one buy and one sell order. A resting order fills only when a real taker
trade would have reached it:

  join    we sit at the displayed best bid / ask, behind everyone already there.
          "join-opt" fills when a trade prints at our price (front of the queue);
          "join-pes" fills only when a trade prints through our price (back of the queue).
          The truth lies between them.
  FAST    the same ideas for a bot with no delay: the quote is rebuilt from the tape itself
          (last trade that hit the bid, last trade that lifted the ask), so it reacts to
          every trade instantly. The slow bot above sees quotes 1-2 minutes late.
  inside  we improve the best price by 1c, so we are first in line and every taker
          trade on that side reaches us first. No queue assumption needed.

Fills pay Kalshi's maker fee where the series charges one. Whatever inventory is left is
paid out at settlement. One fill per side per minute, inventory capped at +/-CAP.
"""
from __future__ import annotations

import argparse
import json
import math
import random
import zlib
from collections import defaultdict
from datetime import datetime

from .client import KalshiClient
from .fees import MAKER_RATE

CAP = 3


def _ts(s: str) -> float:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def fetch(src: str, out: str, max_markets: int, max_pages: int):
    rows = [json.loads(l) for l in open(src)]
    events = sorted({r["event_ticker"] for r in rows}, key=lambda e: zlib.crc32(e.encode()))
    done = set()
    try:
        done = {json.loads(l)["ticker"] for l in open(out)}
    except FileNotFoundError:
        pass
    keep, n = set(), 0
    by_event = defaultdict(list)
    for r in rows:
        by_event[r["event_ticker"]].append(r)
    for e in events:
        if n >= max_markets:
            break
        keep.add(e)
        n += len(by_event[e])
    client = KalshiClient(min_interval=0.26)
    k = 0
    with open(out, "a") as fh:
        for e in events:
            if e not in keep:
                continue
            for r in by_event[e]:
                k += 1
                if r["ticker"] in done:
                    continue
                trades, cur, pages = [], None, 0
                while pages < max_pages:
                    d = client.get("/markets/trades", ticker=r["ticker"], limit=1000, cursor=cur)
                    pages += 1
                    for t in d.get("trades", []):
                        trades.append([round(_ts(t["created_time"]), 3), float(t["yes_price_dollars"]),
                                       float(t["count_fp"]), 1 if t["taker_side"] == "yes" else 0])
                    cur = d.get("cursor")
                    if not cur or not d.get("trades"):
                        break
                trades.sort()
                fh.write(json.dumps(dict(ticker=r["ticker"], truncated=bool(cur) and pages >= max_pages, trades=trades)) + "\n")
                if k % 100 == 0:
                    fh.flush()
                    print(f"  fetched {k}/{n}", flush=True)
    print(f"done: {k} markets -> {out}", flush=True)


def fetch_siblings(src: str, trades_path: str, out: str, meta_out: str, max_pages: int):
    """The sample holds one market per game. Fetch the other side(s) of each game too, so
    that results are not tilted by which side was sampled."""
    have = {json.loads(l)["ticker"] for l in open(trades_path)}
    rows = {}
    for l in open(src):
        r = json.loads(l)
        if r["ticker"] in have:
            rows[r["event_ticker"]] = r
    done_ev = set()
    try:
        done_ev = {json.loads(l)["event_ticker"] for l in open(meta_out)}
    except FileNotFoundError:
        pass
    client = KalshiClient(min_interval=0.26)
    with open(out, "a") as fh, open(meta_out, "a") as mh:
        for k, (ev, base) in enumerate(sorted(rows.items())):
            if ev in done_ev:
                continue
            ms = client.get("/markets", event_ticker=ev, limit=100).get("markets", [])
            for m in ms:
                if m["ticker"] == base["ticker"] or m.get("result") not in ("yes", "no"):
                    continue
                trades, cur, pages = [], None, 0
                while pages < max_pages:
                    d = client.get("/markets/trades", ticker=m["ticker"], limit=1000, cursor=cur)
                    pages += 1
                    for t in d.get("trades", []):
                        trades.append([round(_ts(t["created_time"]), 3), float(t["yes_price_dollars"]),
                                       float(t["count_fp"]), 1 if t["taker_side"] == "yes" else 0])
                    cur = d.get("cursor")
                    if not cur or not d.get("trades"):
                        break
                trades.sort()
                fh.write(json.dumps(dict(ticker=m["ticker"], truncated=bool(cur) and pages >= max_pages, trades=trades)) + "\n")
                mh.write(json.dumps(dict(ticker=m["ticker"], event_ticker=ev, series=base["series"], result=m["result"],
                                         close_ts=base["close_ts"], sched_ts=base.get("sched_ts"), candles=[])) + "\n")
            mh.write(json.dumps(dict(ticker=None, event_ticker=ev)) + "\n")
            if k % 50 == 0:
                fh.flush(); mh.flush()
                print(f"  events {k}/{len(rows)}", flush=True)
    print("done siblings", flush=True)


def maker_fee(price: float, rate: float) -> float:
    return math.ceil(rate * price * (1 - price) * 1e6 - 1e-9) / 1e6 if rate else 0.0


def replay(row, trades, mode, rate, lo=0.05, hi=0.95, min_spread=0.0, window=None, sides="both", cap=CAP):
    """Returns dict(buys, sells, cash, inv, pnl, peak) for one market, per 1-lot quoting."""
    candles = row["candles"]
    settle = 1.0 if row["result"] == "yes" else 0.0
    ci, quote = 0, None                     # quote = (bid, ask) from the last finished candle
    cash, inv, buys, sells, fees, peak = 0.0, 0, 0, 0, 0.0, 0.0
    spread_pnl = 0.0
    last_buy_min = last_sell_min = None
    tape = mode.startswith("tape")
    tb = ta = None                           # tape quote: (price, ts) of the last trade at the bid / at the ask
    for ts, price, count, taker_yes in trades:
        if tape:
            # fast bot: the quote is rebuilt from every earlier trade, with no delay
            prev = (tb[0], ta[0]) if tb and ta and ts - tb[1] < 600 and ts - ta[1] < 600 else None
            if taker_yes:
                ta = (price, ts)
            else:
                tb = (price, ts)
            quote = prev
            if quote is None:
                continue
        # only candles that ended at least a minute before this trade are visible
        while not tape and ci < len(candles) and candles[ci][0] <= ts - 60:
            c = candles[ci]
            quote = (c[1], c[2]) if c[1] is not None and c[2] is not None else None
            ci += 1
        if quote is None:
            continue
        hrs = (row["close_ts"] - ts) / 3600
        if window and not (window[0] <= hrs < window[1]):
            continue
        bid, ask = quote
        if not (lo <= bid and ask <= hi) or ask - bid < min_spread - 1e-9 or ask <= bid:
            continue
        if mode in ("inside", "tape-inside"):
            if ask - bid < 0.03 - 1e-9:
                continue
            my_bid, my_ask = round(bid + 0.01, 2), round(ask - 0.01, 2)
        else:
            my_bid, my_ask = bid, ask
        minute = int(ts // 60)
        if not taker_yes and inv < cap and minute != last_buy_min and sides in ("both", "buy"):
            # a taker sold YES at `price`; it reaches our bid if it printed at or below it
            hit = price <= my_bid + 1e-9 if not mode.endswith("pes") else price < my_bid - 1e-9
            if hit:
                f = maker_fee(my_bid, rate)
                cash -= my_bid + f
                fees += f
                inv += 1
                buys += 1
                last_buy_min = minute
        elif taker_yes and inv > -cap and minute != last_sell_min and sides in ("both", "sell"):
            hit = price >= my_ask - 1e-9 if not mode.endswith("pes") else price > my_ask + 1e-9
            if hit:
                f = maker_fee(my_ask, rate)
                cash += my_ask - f
                fees += f
                inv -= 1
                sells += 1
                last_sell_min = minute
        # capital tied up: long inventory costs its price, short costs (1 - price) collateral
        peak = max(peak, abs(inv) * (ask if inv > 0 else 1 - bid))
    pnl = cash + inv * settle
    return dict(buys=buys, sells=sells, pnl=pnl, fees=fees, inv=inv, peak=peak)


VARIANTS = [
    # name, mode, kwargs
    ("FAST bot: join best bid and ask, front of queue (best case)", "tape-opt", {}),
    ("FAST bot: join best bid and ask, back of queue (worst case)", "tape-pes", {}),
    ("FAST bot: quote 1c inside the spread", "tape-inside", {}),
    ("FAST bot: inside, spread 4c or wider", "tape-inside", dict(min_spread=0.04)),
    ("FAST bot: front of queue, spread 2c or wider", "tape-opt", dict(min_spread=0.02)),
    ("FAST bot: front of queue, pre-game only", "tape-opt", dict(window=(3, 1e9))),
    ("FAST bot: front of queue, in-game only", "tape-opt", dict(window=(0, 3))),
    ("FAST bot: front of queue, prices 20-80c", "tape-opt", dict(lo=0.20, hi=0.80)),
    ("FAST bot: front of queue, hold at most 1", "tape-opt", dict(cap=1)),
    ("FAST bot: front of queue, buy side only", "tape-opt", dict(sides="buy")),
    ("FAST bot: front of queue, sell side only", "tape-opt", dict(sides="sell")),
    ("SLOW bot: join the best bid and ask, front of queue (best case)", "join-opt", {}),
    ("SLOW bot: join the best bid and ask, back of queue (worst case)", "join-pes", {}),
    ("SLOW bot: quote 1c inside the spread (first in line)", "inside", {}),
    ("SLOW bot: inside, only when spread is 4c or wider", "inside", dict(min_spread=0.04)),
    ("SLOW bot: inside, only when spread is 6c or wider", "inside", dict(min_spread=0.06)),
    ("SLOW bot: inside, prices 20-80c only", "inside", dict(lo=0.20, hi=0.80)),
    ("SLOW bot: inside, more than 3h before close (pre-game)", "inside", dict(window=(3, 1e9))),
    ("SLOW bot: inside, last 3h (in-game)", "inside", dict(window=(0, 3))),
    ("SLOW bot: inside, buy side only", "inside", dict(sides="buy")),
    ("SLOW bot: inside, sell side only", "inside", dict(sides="sell")),
    ("SLOW bot: inside, hold at most 1 contract", "inside", dict(cap=1)),
    ("SLOW bot: join front of queue, spread 2c or wider", "join-opt", dict(min_spread=0.02)),
    ("SLOW bot: join front of queue, pre-game only", "join-opt", dict(window=(3, 1e9))),
    ("SLOW bot: join front of queue, in-game only", "join-opt", dict(window=(0, 3))),
    ("SLOW bot: join front of queue, prices 20-80c only", "join-opt", dict(lo=0.20, hi=0.80)),
    ("SLOW bot: join back of queue, pre-game only", "join-pes", dict(window=(3, 1e9))),
]


def summarize(per_event):
    """per_event: {event: [result dicts]} -> totals with an event-clustered t statistic."""
    ev = [sum(r["pnl"] for r in rs) for rs in per_event.values()]
    fills = sum(r["buys"] + r["sells"] for rs in per_event.values() for r in rs)
    peak = sum(r["peak"] for rs in per_event.values() for r in rs)
    n = len(ev)
    tot = sum(ev)
    mean = tot / n if n else 0.0
    var = sum((x - mean) ** 2 for x in ev) / (n - 1) if n > 1 else 0.0
    t = mean / math.sqrt(var / n) if var > 0 else 0.0
    return dict(events=n, fills=fills, pnl=tot, per_fill=tot / fills if fills else 0.0, peak=peak,
                roc=tot / peak if peak else 0.0, t=t, win=sum(x > 0 for x in ev) / n if n else 0.0)


def test(minute: str, trades_path: str, meta_path: str, out: str | None):
    rate_of = {}
    try:
        for l in open(meta_path):
            m = json.loads(l)
            if m["series"] not in rate_of:
                rate_of[m["series"]] = MAKER_RATE * float(m.get("fee_multiplier") or 1) if "maker" in (m.get("fee_type") or "") else 0.0
    except FileNotFoundError:
        pass
    rows = {}
    for l in open(minute):
        r = json.loads(l)
        rows[r["ticker"]] = r
    tape = [json.loads(l) for l in open(trades_path)]
    # the other side(s) of each game, so both sides of every game are quoted
    complete = set()
    try:
        for l in open("data/sib_meta.jsonl"):
            r = json.loads(l)
            if r["ticker"] is None:
                complete.add(r["event_ticker"])
            else:
                rows[r["ticker"]] = r
        for l in open("data/trades_sib.jsonl"):
            try:
                tape.append(json.loads(l))
            except json.JSONDecodeError:
                pass                          # last line of a file still being written
    except FileNotFoundError:
        pass
    if complete:
        tape = [t for t in tape if t["ticker"] in rows and rows[t["ticker"]]["event_ticker"] in complete]
    tape = [t for t in tape if t["ticker"] in rows and t["trades"]]
    n_trades = sum(len(t["trades"]) for t in tape)
    lines = [f"# Market making on Kalshi sports, replayed on the real trade tape", "",
             f"{len({rows[t['ticker']]['event_ticker'] for t in tape}):,} complete games (every side of each game), "
             f"{len(tape):,} markets, {n_trades:,} real trades, "
             f"{sum(t['truncated'] for t in tape)} markets with only their most recent trades. "
             f"Bot quotes 1 contract per side each minute, holds at most {CAP}.", "",
             "| Strategy | Events | Fills | Profit per fill | Total profit | Return on money tied up | Events profitable | t | Verdict |",
             "|---|---|---|---|---|---|---|---|---|"]
    by_series = {}
    for name, mode, kw in VARIANTS:
        per_event, per_series = defaultdict(list), defaultdict(lambda: defaultdict(list))
        for t in tape:
            row = rows[t["ticker"]]
            res = replay(row, t["trades"], mode, rate_of.get(row["series"], 0.0), **kw)
            if res["buys"] + res["sells"]:
                per_event[row["event_ticker"]].append(res)
                per_series[row["series"]][row["event_ticker"]].append(res)
        s = summarize(per_event)
        # split-half check on events
        evs = sorted(per_event, key=lambda e: zlib.crc32(e.encode()))
        a = summarize({e: per_event[e] for e in evs[::2]})
        b = summarize({e: per_event[e] for e in evs[1::2]})
        verdict = ("WORKS" if s["t"] > 2 and a["pnl"] > 0 and b["pnl"] > 0 and s["events"] >= 100 else
                   "loses" if s["t"] < -2 else "no edge")
        print(f"{name:<58} ev={s['events']:>5} fills={s['fills']:>7} per_fill={s['per_fill']*100:+6.2f}c "
              f"pnl=${s['pnl']:>9.2f} roc={s['roc']*100:+6.2f}% t={s['t']:+5.1f} {verdict}", flush=True)
        lines.append(f"| {name} | {s['events']:,} | {s['fills']:,} | {s['per_fill']*100:+.2f}c | ${s['pnl']:,.2f} | "
                     f"{s['roc']*100:+.2f}% | {s['win']*100:.0f}% | {s['t']:+.1f} | {verdict} |")
        by_series[name] = {k: summarize(v) for k, v in per_series.items()}
    for name in (VARIANTS[0][0], VARIANTS[1][0], VARIANTS[2][0]):
        lines += ["", f"## By league: {name}", "",
                  "| League | Events | Fills | Profit per fill | Total profit | t |", "|---|---|---|---|---|---|"]
        for k, s in sorted(by_series[name].items(), key=lambda kv: -kv[1]["t"]):
            if s["events"] >= 20:
                lines.append(f"| {k} | {s['events']:,} | {s['fills']:,} | {s['per_fill']*100:+.2f}c | ${s['pnl']:,.2f} | {s['t']:+.1f} |")
    if out:
        open(out, "w").write("\n".join(lines) + "\n")
        print(f"-> {out}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch")
    f.add_argument("--src", default="data/minute.jsonl")
    f.add_argument("--out", default="data/trades.jsonl")
    f.add_argument("--max-markets", type=int, default=2500)
    f.add_argument("--max-pages", type=int, default=20)
    t = sub.add_parser("test")
    t.add_argument("--minute", default="data/minute.jsonl")
    t.add_argument("--trades", default="data/trades.jsonl")
    t.add_argument("--meta", default="data/sports_2026_list.jsonl")
    t.add_argument("--out", default="results/market_making.md")
    sb = sub.add_parser("siblings")
    sb.add_argument("--src", default="data/minute.jsonl")
    sb.add_argument("--trades", default="data/trades.jsonl")
    sb.add_argument("--out", default="data/trades_sib.jsonl")
    sb.add_argument("--meta-out", default="data/sib_meta.jsonl")
    sb.add_argument("--max-pages", type=int, default=20)
    a = ap.parse_args()
    if a.cmd == "siblings":
        fetch_siblings(a.src, a.trades, a.out, a.meta_out, a.max_pages)
    elif a.cmd == "fetch":
        fetch(a.src, a.out, a.max_markets, a.max_pages)
    else:
        test(a.minute, a.trades, a.meta, a.out)


if __name__ == "__main__":
    main()
