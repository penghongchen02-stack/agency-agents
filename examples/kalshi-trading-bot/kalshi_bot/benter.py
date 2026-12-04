"""Work out how BillBenter2026 trades, then try it on Kalshi.

    python -m kalshi_bot.benter meta       # result and start time of every market he traded
    python -m kalshi_bot.benter profile    # where his money comes from
"""
from __future__ import annotations

import json
import os
import re
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import requests

from .copy_cs2 import stat
from .trader_lab import get

SRC, META = "data/traders/BillBenter2026.jsonl", "data/benter_meta.json"
NAMES = {"nba": "NBA", "cfb": "College football", "nfl": "NFL", "nhl": "NHL", "atp": "Tennis ATP", "wta": "Tennis WTA", "cs2": "Counter-Strike",
         "dota2": "Dota 2", "lol": "League of Legends", "val": "Valorant", "mlb": "MLB", "wnba": "WNBA"}


def kind(f):
    s, t = f["slug"], f["title"] or ""
    p = s.split("-")[0]
    if re.search(r"spread|handicap", s) or "Spread" in t or "Handicap" in t:
        k = "spread"
    elif re.search(r"total|over|under", s) or "O/U" in t:
        k = "total"
    elif re.search(r"-game\d$", s):
        k = "single map"
    else:
        k = "winner"
    return NAMES.get(p, "Soccer and other"), k


def _t(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def meta():
    fills = [json.loads(l) for l in open(SRC)]
    m = json.load(open(META)) if os.path.exists(META) else {"res": {}, "start": {}}

    def res(c):
        d = get("/resolutions", condition=c)
        r = (d or {}).get("data") or []
        return c, (r[0].get("payouts") if r and r[0].get("status") == "resolved" else None)

    def start(e):
        try:
            d = requests.get("https://gamma-api.polymarket.com/events", params={"slug": e}, timeout=30).json()
            return e, (_t(d[0]["startTime"]) if d and d[0].get("startTime") else None)
        except Exception:
            return e, None

    conds = sorted({f["condition_id"] for f in fills} - set(m["res"]))
    evs = sorted({f["event_slug"] for f in fills} - set(m["start"]))
    with ThreadPoolExecutor(6) as ex:
        for i, (c, p) in enumerate(ex.map(res, conds)):
            m["res"][c] = p
            if i % 1000 == 0:
                print("res", i, len(conds), flush=True)
        json.dump(m, open(META, "w"))
        for i, (e, s) in enumerate(ex.map(start, evs)):
            m["start"][e] = s
            if i % 1000 == 0:
                print("start", i, len(evs), flush=True)
    json.dump(m, open(META, "w"))
    print("resolved", sum(v is not None for v in m["res"].values()), "of", len(m["res"]), "| start", sum(v is not None for v in m["start"].values()), "of", len(m["start"]))


def rows():
    m = json.load(open(META))
    out = []
    for l in open(SRC):
        f = json.loads(l)
        p = m["res"].get(f["condition_id"])
        if not p or sum(p) == 0:
            continue
        pay = p[f["outcome_index"]] / sum(p)
        st = m["start"].get(f["event_slug"])
        sp, k = kind(f)
        out.append(dict(f, sport=sp, kind=k, pay=pay, usd=f["size"] * f["price"], pnl=f["size"] * (pay - f["price"]),
                        mins=(f["timestamp"] - st) / 60 if st else None))
    return out


def bucket(x, edges, names):
    if x is None:
        return None
    for e, n in zip(edges, names):
        if x < e:
            return n
    return names[-1]


def profile():
    R = rows()
    tot = sum(r["usd"] for r in R)
    pnl = sum(r["pnl"] for r in R)
    per = defaultdict(float)
    for r in R:
        per[r["event_slug"]] += r["pnl"]
    L = ["# How BillBenter2026 trades", "",
         f"{len(R):,} buys, ${tot:,.0f}, {len(per):,} games, 5 Oct - 4 Dec. He only buys, almost always by hitting an order, and holds to the end.",
         f"Profit ${pnl:,.0f} ({pnl / tot * 100:+.2f}%), t {stat(list(per.values())):+.1f}.", ""]

    def table(title, keyf, rs=R, min_n=30):
        g = defaultdict(list)
        for r in rs:
            k = keyf(r)
            if k is not None:
                g[k].append(r)
        L.extend([f"## {title}", "", "| Group | Buys | Games | Share of money | Avg price | Win rate | Profit | Return | t |", "|---|---|---|---|---|---|---|---|---|"])
        for k in sorted(g, key=lambda k: (-sum(r["usd"] for r in g[k])) if not str(k)[0].isdigit() else str(k)):
            v = g[k]
            if len(v) < min_n:
                continue
            usd = sum(r["usd"] for r in v); p = sum(r["pnl"] for r in v)
            pe = defaultdict(float)
            for r in v:
                pe[r["event_slug"]] += r["pnl"]
            L.append(f"| {k} | {len(v):,} | {len(pe):,} | {usd / tot * 100:.0f}% | {usd / sum(r['size'] for r in v) * 100:.0f}c | "
                     f"{sum(r['pay'] > 0.5 for r in v) / len(v) * 100:.0f}% | ${p:,.0f} | {p / usd * 100:+.1f}% | {stat(list(pe.values())):+.1f} |")
        L.append("")

    when = lambda r: bucket(r["mins"], [-720, -60, 0, 30, 90], ["1 over 12h before", "2 1-12h before", "3 last hour before", "4 first 30 min", "5 30-90 min in", "6 later"])
    table("By sport", lambda r: f"{r['sport']} ({r['kind']})")
    table("When (from the scheduled start)", when)
    table("Sport x before/after the start", lambda r: None if r["mins"] is None else f"{r['sport']} - {'before start' if r['mins'] < 0 else 'live'}")
    table("Price he paid", lambda r: bucket(r["price"], [0.1, 0.2, 0.35, 0.5, 0.65, 0.8, 0.9], ["1 under 10c", "2 10-20c", "3 20-35c", "4 35-50c", "5 50-65c", "6 65-80c", "7 80-90c", "8 90c+"]))
    table("Size of the buy", lambda r: bucket(r["usd"], [5, 20, 100, 500], ["1 under $5", "2 $5-20", "3 $20-100", "4 $100-500", "5 $500+"]))

    # per-market behaviour: how many times he comes back, and does he average down or chase
    by = defaultdict(list)
    for r in R:
        by[(r["slug"], r["outcome_index"])].append(r)
    chase = defaultdict(list)
    for v in by.values():
        v.sort(key=lambda r: r["timestamp"])
        for a, b in zip(v, v[1:]):
            if b["timestamp"] - a["timestamp"] < 30:
                continue
            d = b["price"] - a["price"]
            chase[bucket(d, [-0.10, -0.03, 0.03, 0.10], ["1 price fell 10c+ since his last buy (adds to a loser)", "2 fell 3-10c", "3 about the same", "4 rose 3-10c", "5 rose 10c+ (adds to a winner)"])].append(b)
    L += ["## When he buys the same team again", "", "| Since his last buy of that team | Buys | Share of money | Return |", "|---|---|---|---|"]
    for k in sorted(chase):
        v = chase[k]
        usd = sum(r["usd"] for r in v)
        L.append(f"| {k} | {len(v):,} | {usd / tot * 100:.0f}% | {sum(r['pnl'] for r in v) / usd * 100:+.1f}% |")
    mk = defaultdict(set)
    for r in R:
        mk[r["slug"]].add(r["outcome_index"])
    L += ["", f"- Markets: {len(mk):,}. Bought both sides in {sum(len(v) == 2 for v in mk.values()) / len(mk) * 100:.0f}% of them.",
          f"- Typical number of buys per market: {sorted(len(v) for v in by.values())[len(by) // 2]}.", ""]
    open("results/benter_profile.md", "w").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    {"meta": meta, "profile": profile}[sys.argv[1]]()
