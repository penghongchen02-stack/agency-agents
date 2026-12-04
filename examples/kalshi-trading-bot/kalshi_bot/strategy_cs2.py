"""Work out HOW aaaa298 trades Counter-Strike, from his 60 days of fills.

    python -m kalshi_bot.strategy_cs2

For each of his buys: what the price of that team did just before and just after (Kalshi
tape for the same market), how far into the match it was, how big, and whether it won.
"""
from __future__ import annotations

import bisect
import json
import math
import re
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from .copy_cs2 import MKTS, SRC, TAPE, stat
from .mm_guard import quote_series

MON = {m: i + 1 for i, m in enumerate("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split())}


def start_ts(event):
    m = re.search(r"-(\d\d)([A-Z]{3})(\d\d)(\d\d)(\d\d)", event)
    if not m:
        return None
    y, mo, d, h, mi = m.groups()
    return (datetime(2000 + int(y), MON[mo], int(d), int(h), int(mi), tzinfo=timezone.utc) + timedelta(hours=5)).timestamp()  # ticker is US Eastern


def main():
    links = {json.loads(l)["slug"]: json.loads(l)["kalshi"] for l in open(MKTS)}
    q, qt = {}, {}
    for l in open(TAPE):
        t = json.loads(l)
        q[t["ticker"]] = quote_series(t["trades"])
        qt[t["ticker"]] = [x[0] for x in q[t["ticker"]]]

    def mid(mine, other, ts):
        for tk, flip in ((mine, False), (other, True)):
            i = bisect.bisect_right(qt.get(tk, []), ts) - 1
            if i >= 0 and ts - q[tk][i][0] <= 300:
                m = (q[tk][i][1] + q[tk][i][2]) / 2
                return 1 - m if flip else m
        return None

    fills = sorted((json.loads(l) for l in open(SRC)), key=lambda f: f["timestamp"])
    buys = [f for f in fills if f["side"] == "BUY" and f["slug"] in links]
    rows = []
    for f in buys:
        k = links[f["slug"]]
        mine, other = k[f["outcome_index"]], k[1 - f["outcome_index"]]
        ts = f["timestamp"]
        m0 = mid(mine["ticker"], other["ticker"], ts - 2)
        if m0 is None:
            continue
        st = start_ts(mine["event"])
        r = dict(usd=f["size"] * f["price"], size=f["size"], price=f["price"], won=mine["result"] == "yes", ts=ts, slug=f["slug"],
                 ev=f["event_slug"], map=mine["series"] == "KXCS2MAP", idx=f["outcome_index"], m0=m0,
                 live=(ts - st) / 60 if st else None, left=(mine["close_ts"] - ts) / 60)
        for name, dt in (("b10", -10), ("b60", -60), ("b300", -300), ("a10", 10), ("a60", 60), ("a300", 300)):
            m = mid(mine["ticker"], other["ticker"], ts + dt - (2 if dt < 0 else 0))
            r[name] = None if m is None else ((m0 - m) if dt < 0 else (m - m0))
        r["pnl"] = r["size"] * ((1.0 if r["won"] else 0.0) - r["price"])
        rows.append(r)
    tot_usd = sum(r["usd"] for r in rows)
    L = ["# How aaaa298 trades Counter-Strike", "",
         f"{len(rows):,} buys, ${tot_usd:,.0f}, in {len({r['slug'] for r in rows})} markets Kalshi also listed, 5 Oct - 4 Dec. "
         "Profit = held to the end at his own Polymarket price.", ""]

    def table(title, keyf, order=None):
        g = defaultdict(list)
        for r in rows:
            k = keyf(r)
            if k is not None:
                g[k].append(r)
        L.extend([f"## {title}", "", "| Group | Buys | Share of his money | Avg price | Win rate | His return | His profit | t | Price move next 60s |", "|---|---|---|---|---|---|---|---|---|"])
        for k in (order or sorted(g)):
            v = g.get(k)
            if not v:
                continue
            usd = sum(r["usd"] for r in v)
            pnl = sum(r["pnl"] for r in v)
            per = defaultdict(float)
            for r in v:
                per[r["ev"]] += r["pnl"]
            a = [r["a60"] for r in v if r["a60"] is not None]
            L.append(f"| {k} | {len(v):,} | {usd / tot_usd * 100:.0f}% | {sum(r['price'] * r['size'] for r in v) / sum(r['size'] for r in v) * 100:.0f}c | "
                     f"{sum(r['won'] for r in v) / len(v) * 100:.0f}% | {pnl / usd * 100:+.1f}% | ${pnl:,.0f} | {stat(list(per.values())):+.1f} | "
                     f"{sum(a) / max(len(a), 1) * 100:+.2f}c |")
        L.append("")

    def bucket(x, edges, names):
        if x is None:
            return None
        for e, n in zip(edges, names):
            if x < e:
                return n
        return names[-1]

    mv_names = ["1 fell 3c+", "2 fell 1-3c", "3 flat", "4 rose 1-3c", "5 rose 3c+"]
    mv_edges = [-0.03, -0.01, 0.01, 0.03]
    table("Match winner vs single map", lambda r: "single map" if r["map"] else "whole match")
    table("When (minutes from scheduled start)", lambda r: bucket(r["live"], [-60, 0, 20, 60, 120], ["1 over 1h before", "2 last hour before", "3 first 20 min", "4 20-60 min in", "5 1-2h in", "6 2h+ in"]))
    table("Price he paid", lambda r: bucket(r["price"], [0.2, 0.4, 0.6, 0.8, 0.9], ["1 under 20c", "2 20-40c", "3 40-60c", "4 60-80c", "5 80-90c", "6 90c+"]))
    table("What his team's price did in the 10 seconds before he bought", lambda r: bucket(r["b10"], mv_edges, mv_names))
    table("What his team's price did in the 60 seconds before he bought", lambda r: bucket(r["b60"], mv_edges, mv_names))
    table("What his team's price did in the 5 minutes before he bought", lambda r: bucket(r["b300"], [-0.10, -0.03, 0.03, 0.10], ["1 fell 10c+", "2 fell 3-10c", "3 flat", "4 rose 3-10c", "5 rose 10c+"]))
    table("Size of the buy", lambda r: bucket(r["usd"], [20, 100, 500, 2000], ["1 under $20", "2 $20-100", "3 $100-500", "4 $500-2000", "5 $2000+"]))
    table("His price vs Kalshi's price at that moment", lambda r: bucket(r["price"] - r["m0"], [-0.03, -0.01, 0.01, 0.03], ["1 he paid 3c+ less", "2 1-3c less", "3 same", "4 1-3c more", "5 3c+ more"]))

    # per-market behaviour
    by = defaultdict(list)
    for r in rows:
        by[r["slug"]].append(r)
    both = sw = 0
    first_fav = []
    spans, counts, lean = [], [], []
    for v in by.values():
        sides = [r["idx"] for r in v]
        both += len(set(sides)) == 2
        sw += sum(a != b for a, b in zip(sides, sides[1:]))
        spans.append((v[-1]["ts"] - v[0]["ts"]) / 60)
        counts.append(len(v))
        usd = [sum(r["usd"] for r in v if r["idx"] == i) for i in (0, 1)]
        won_idx = next((r["idx"] for r in v if r["won"]), 1 - v[0]["idx"])
        lean.append(usd[won_idx] / sum(usd))
        first_fav.append(v[0]["price"])
    spans.sort(); counts.sort(); lean.sort(); first_fav.sort()
    md = lambda x: x[len(x) // 2]
    L += ["## Inside one market", "",
          f"- Markets: {len(by)}. Bought both teams in {both / len(by) * 100:.0f}% of them. Changes sides {sw / len(by):.1f} times per market on average.",
          f"- Buys per market: typical {md(counts)}. Time from first to last buy: typical {md(spans):.0f} minutes.",
          f"- Share of his money that ended on the winning team: typical {md(lean) * 100:.0f}% "
          f"(over 80% in {sum(x > 0.8 for x in lean) / len(lean) * 100:.0f}% of markets, under 20% in {sum(x < 0.2 for x in lean) / len(lean) * 100:.0f}%).",
          f"- Price of his first buy in a market: typical {md(first_fav) * 100:.0f}c.", ""]
    open("results/strategy_cs2.md", "w").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
