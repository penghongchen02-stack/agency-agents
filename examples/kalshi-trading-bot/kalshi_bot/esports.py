"""Work out how each winning esports trader trades, using Kalshi's tape as the clock.

    python -m kalshi_bot.esports fetch      # match their markets to Kalshi, download Kalshi trades
    python -m kalshi_bot.esports profile    # one page per trader: what they do and where the money comes from

Markets: match winner and single map/game winner in Counter-Strike, LoL, Dota 2, Valorant.
Profit = every buy and sell marked to the final result at the trader's own price.
"""
from __future__ import annotations

import bisect
import json
import os
import re
import sys
import time
from collections import defaultdict

from .client import KalshiClient
from .copy_cs2 import same, stat
from .mm import _ts
from .mm_guard import quote_series
from .strategy_cs2 import start_ts

WHO = ["aaaa298", "ferrariChampions2026", "SineNooneEI", "geiyecapixie", "RandomGameBet", "BillBenter2026", "humbleboy", "lbtrading"]
SERIES = {"cs2": ("KXCS2GAME", "KXCS2MAP"), "lol": ("KXLOLGAME", "KXLOLMAP"), "dota2": ("KXDOTA2GAME", "KXDOTA2MAP"),
          "val": ("KXVALORANTGAME", "KXVALORANTMAP")}
MKTS, TAPE = "data/es_kalshi.jsonl", "data/es_trades.jsonl"
TITLE = re.compile(r"^(?:Counter-Strike|LoL|Dota 2|Valorant): (.+?) vs (.+?)(?: \((BO\d)\))?(?: - (.*))?$")


def fills_of(name):
    for l in open(f"data/traders/{name}.jsonl"):
        yield json.loads(l)


def parse(f):
    game = f["slug"].split("-")[0]
    if game not in SERIES:
        return None
    m = TITLE.match(f["title"] or "")
    if not m:
        return None
    a, b, bo, rest = m.groups()
    mp = re.match(r"(?:Map|Game) (\d) Winner$", rest or "")
    if not bo and not mp:
        return None
    d = re.search(r"(\d{4})-(\d\d)-(\d\d)", f["slug"])
    if not d:
        return None
    day = time.mktime((int(d.group(1)), int(d.group(2)), int(d.group(3)), 0, 0, 0, 0, 0, 0)) - time.timezone
    return dict(slug=f["slug"], game=game, teams=[a.strip(), b.strip()], map=int(mp.group(1)) if mp else None, day=day)


def fetch():
    hm, lo = {}, 1e18
    for n in WHO:
        for f in fills_of(n):
            lo = min(lo, f["timestamp"])
            if f["slug"] not in hm:
                p = parse(f)
                if p:
                    hm[f["slug"]] = p
    c = KalshiClient(min_interval=0.26)
    by_ev = defaultdict(list)
    for game, sers in SERIES.items():
        for s in sers:
            cur = None
            while True:
                d = c.get("/markets", series_ticker=s, status="settled", limit=1000, min_close_ts=int(lo - 86400), cursor=cur)
                for m in d.get("markets", []):
                    by_ev[m["event_ticker"]].append(dict(ticker=m["ticker"], event=m["event_ticker"], series=s, team=m.get("yes_sub_title") or "",
                                                         close_ts=_ts(m["close_time"]), result=m["result"]))
                cur = d.get("cursor")
                if not cur or not d.get("markets"):
                    break
    links = []
    for h in hm.values():
        want = SERIES[h["game"]][1 if h["map"] else 0]
        c2 = []
        for ev, v in by_ev.items():
            if v[0]["series"] != want or len(v) != 2 or not (h["day"] - 86400 <= v[0]["close_ts"] <= h["day"] + 2.5 * 86400):
                continue
            if h["map"] and ev.rsplit("-", 1)[-1] != str(h["map"]):
                continue
            for x, y in ((v[0], v[1]), (v[1], v[0])):
                if same(h["teams"][0], x["team"]) and same(h["teams"][1], y["team"]):
                    c2.append((x, y))
        if len(c2) == 1:
            links.append(dict(slug=h["slug"], kalshi=list(c2[0])))
    print(f"their markets {len(hm)}, matched on Kalshi {len(links)}", flush=True)
    with open(MKTS, "w") as fh:
        for l in links:
            fh.write(json.dumps(l) + "\n")
    done = set()
    for p in (TAPE, "data/cs2_trades.jsonl"):
        if os.path.exists(p):
            for l in open(p):
                try:
                    done.add(json.loads(l)["ticker"])
                except json.JSONDecodeError:
                    pass
    with open(TAPE, "a") as fh:
        for i, l in enumerate(links):
            for k in l["kalshi"]:
                if k["ticker"] in done:
                    continue
                trades, cur = [], None
                for _ in range(400):
                    d = c.get("/markets/trades", ticker=k["ticker"], limit=1000, cursor=cur)
                    trades += [[round(_ts(t["created_time"]), 3), float(t["yes_price_dollars"]), float(t["count_fp"]),
                                1 if t["taker_side"] == "yes" else 0] for t in d.get("trades", [])]
                    cur = d.get("cursor")
                    if not cur or not d.get("trades"):
                        break
                trades.sort()
                fh.write(json.dumps(dict(ticker=k["ticker"], trades=trades)) + "\n")
                fh.flush()
                done.add(k["ticker"])
            if i % 50 == 0:
                print(f"  {i + 1}/{len(links)}", flush=True)
    print("done", flush=True)


def bucket(x, edges, names):
    if x is None:
        return None
    for e, n in zip(edges, names):
        if x < e:
            return n
    return names[-1]


def profile():
    links = {json.loads(l)["slug"]: json.loads(l)["kalshi"] for l in open(MKTS)}
    q, qt = {}, {}
    for p in (TAPE, "data/cs2_trades.jsonl"):
        for l in open(p):
            try:
                t = json.loads(l)
            except json.JSONDecodeError:
                continue
            q[t["ticker"]] = quote_series(t["trades"])
            qt[t["ticker"]] = [x[0] for x in q[t["ticker"]]]

    def mid(mine, other, ts):
        for tk, flip in ((mine, False), (other, True)):
            i = bisect.bisect_right(qt.get(tk, []), ts) - 1
            if i >= 0 and ts - q[tk][i][0] <= 300:
                m = (q[tk][i][1] + q[tk][i][2]) / 2
                return 1 - m if flip else m
        return None

    L = ["# How the winning esports traders trade", "",
         "Their Polymarket fills over the last 60 days, in match-winner and map-winner markets that Kalshi also lists. "
         "Kalshi's trade tape is the clock: it shows what the price did before and after each fill.", ""]
    summary = []
    for name in WHO:
        rows = []
        for f in fills_of(name):
            if f["slug"] not in links:
                continue
            k = links[f["slug"]]
            mine, other = k[f["outcome_index"]], k[1 - f["outcome_index"]]
            ts = f["timestamp"]
            m0 = mid(mine["ticker"], other["ticker"], ts - 2)
            if m0 is None:
                continue
            sgn = 1 if f["side"] == "BUY" else -1
            won = mine["result"] == "yes"
            st = start_ts(mine["event"])
            r = dict(sgn=sgn, usd=f["size"] * f["price"], size=f["size"], price=f["price"], won=won, ts=ts, slug=f["slug"], ev=f["event_slug"],
                     map=mine["series"].endswith("MAP"), game=f["slug"].split("-")[0], idx=f["outcome_index"], taker=bool(f.get("taker")),
                     m0=m0, live=(ts - st) / 60 if st else None, pnl=sgn * f["size"] * ((1.0 if won else 0.0) - f["price"]))
            for nm, dt in (("b60", -60), ("a10", 10), ("a60", 60), ("a300", 300)):
                m = mid(mine["ticker"], other["ticker"], ts + dt - (2 if dt < 0 else 0))
                r[nm] = None if m is None else sgn * ((m0 - m) if dt < 0 else (m - m0))   # + = moved the way of his trade
            rows.append(r)
        if len(rows) < 50:
            continue
        tot = sum(r["usd"] for r in rows)
        pnl = sum(r["pnl"] for r in rows)
        per = defaultdict(float)
        for r in rows:
            per[r["ev"]] += r["pnl"]
        days = (max(r["ts"] for r in rows) - min(r["ts"] for r in rows)) / 86400
        tk = sum(r["usd"] for r in rows if r["taker"]) / tot
        a60 = [r["a60"] for r in rows if r["a60"] is not None]
        edge = sum(r["sgn"] * (r["m0"] - r["price"]) * r["size"] for r in rows) / sum(r["size"] for r in rows)
        by = defaultdict(list)
        for r in rows:
            by[r["slug"]].append(r)
        both = sum(len({r["idx"] for r in v if r["sgn"] > 0}) == 2 for v in by.values()) / len(by)
        pc = []
        for v in by.values():
            s = [[sum(r["size"] for r in v if r["idx"] == i and r["sgn"] > 0), sum(r["usd"] for r in v if r["idx"] == i and r["sgn"] > 0)] for i in (0, 1)]
            if s[0][0] > 0 and s[1][0] > 0:
                pc.append((s[0][1] / s[0][0] + s[1][1] / s[1][0], min(s[0][0], s[1][0])))
        pair = sum(a * w for a, w in pc) / sum(w for _, w in pc) if pc else None
        L += [f"## {name}", "",
              f"- {len(rows):,} fills, ${tot:,.0f} traded, {len(by)} markets, {len(per)} matches, {days:.0f} days",
              f"- Profit ${pnl:,.0f} ({pnl / tot * 100:+.2f}% of money traded), t {stat(list(per.values())):+.1f}",
              f"- Hits orders (taker) {tk * 100:.0f}% / rests orders (maker) {(1 - tk) * 100:.0f}%; sells {sum(r['usd'] for r in rows if r['sgn'] < 0) / tot * 100:.0f}% of volume",
              f"- Buys both teams in {both * 100:.0f}% of markets" + (f"; a matched pair costs {pair * 100:.1f}c" if pair else ""),
              f"- His price vs Kalshi's price at that moment: {edge * 100:+.2f}c better per share",
              f"- Kalshi price over the next 60s moves {sum(a60) / max(len(a60), 1) * 100:+.2f}c his way", ""]
        summary.append((name, len(rows), tot, pnl, stat(list(per.values())), tk, both, pair, edge, sum(a60) / max(len(a60), 1)))

        def table(title, keyf):
            g = defaultdict(list)
            for r in rows:
                k = keyf(r)
                if k is not None:
                    g[k].append(r)
            L.extend([f"**{title}**", "", "| Group | Fills | Share of money | Avg price | Profit | Return | t | Next 60s his way |", "|---|---|---|---|---|---|---|---|"])
            for k in sorted(g):
                v = g[k]
                usd = sum(r["usd"] for r in v)
                p = sum(r["pnl"] for r in v)
                pe = defaultdict(float)
                for r in v:
                    pe[r["ev"]] += r["pnl"]
                a = [r["a60"] for r in v if r["a60"] is not None]
                L.append(f"| {k} | {len(v):,} | {usd / tot * 100:.0f}% | {usd / sum(r['size'] for r in v) * 100:.0f}c | ${p:,.0f} | {p / usd * 100:+.1f}% | "
                         f"{stat(list(pe.values())):+.1f} | {sum(a) / max(len(a), 1) * 100:+.2f}c |")
            L.append("")

        table("By game", lambda r: r["game"] + (" map" if r["map"] else " match"))
        table("Maker or taker", lambda r: ("taker" if r["taker"] else "maker") + (" buy" if r["sgn"] > 0 else " sell"))
        table("When (minutes from scheduled start)", lambda r: bucket(r["live"], [-60, 0, 30, 90], ["1 over 1h before", "2 last hour before", "3 first 30 min", "4 30-90 min in", "5 later"]))
        table("Price", lambda r: bucket(r["price"], [0.2, 0.4, 0.6, 0.8], ["1 under 20c", "2 20-40c", "3 40-60c", "4 60-80c", "5 80c+"]))
        table("Price move in the 60s before (his way = he chased it)", lambda r: bucket(r["b60"], [-0.03, -0.01, 0.01, 0.03], ["1 against 3c+", "2 against 1-3c", "3 flat", "4 his way 1-3c", "5 his way 3c+"]))
        table("His price vs Kalshi at that moment", lambda r: bucket(r["sgn"] * (r["m0"] - r["price"]), [-0.03, -0.01, 0.01, 0.03], ["1 3c+ worse", "2 1-3c worse", "3 same", "4 1-3c better", "5 3c+ better"]))
    head = ["## Summary", "", "| Trader | Fills | Traded | Profit | Return | t | Taker share | Buys both teams | Pair cost | Price vs Kalshi | Next 60s his way |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for n, k, tot, pnl, t, tk, both, pair, edge, a in summary:
        head.append(f"| {n} | {k:,} | ${tot:,.0f} | ${pnl:,.0f} | {pnl / tot * 100:+.2f}% | {t:+.1f} | {tk * 100:.0f}% | {both * 100:.0f}% | "
                    f"{(f'{pair * 100:.1f}c' if pair else '-')} | {edge * 100:+.2f}c | {a * 100:+.2f}c |")
    L[4:4] = head + [""]
    open("results/esports_traders.md", "w").write("\n".join(L) + "\n")
    print("\n".join(head))


if __name__ == "__main__":
    {"fetch": fetch, "profile": profile}[sys.argv[1]]()
