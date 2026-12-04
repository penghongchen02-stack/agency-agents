"""Dig into aaaa298: is it a fast score feed, or something else?

    python -m kalshi_bot.deep_cs2 meta     # real start times, map end times and scores (Polymarket gamma)
    python -m kalshi_bot.deep_cs2 tape     # full Polymarket tape for his recent map markets (who else trades)
    python -m kalshi_bot.deep_cs2 study    # the tests
"""
from __future__ import annotations

import bisect
import json
import os
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime

import requests

from .copy_cs2 import MKTS, SRC, TAPE, stat
from .mm_guard import quote_series
from .trader_lab import walk

META, PTAPE = "data/cs2_meta.json", "data/cs2_pm_tape.jsonl"
ME = "0x4ebc2722adc772bde8680792d0a6fdf15499a33d"


def _t(s):
    s = s.replace(" ", "T").replace("+00", "+00:00") if s.endswith("+00") else s.replace("Z", "+00:00")
    return datetime.fromisoformat(s).timestamp()


def meta():
    evs = sorted({json.loads(l)["event_slug"] for l in open(SRC)})
    out = json.load(open(META)) if os.path.exists(META) else {}
    for i, e in enumerate(evs):
        if e in out:
            continue
        try:
            d = requests.get("https://gamma-api.polymarket.com/events", params={"slug": e}, timeout=30).json()
        except Exception:
            continue
        if not d:
            continue
        ev = d[0]
        out[e] = dict(start=_t(ev["startTime"]) if ev.get("startTime") else None, score=ev.get("score"),
                      closed={m["slug"]: _t(m["closedTime"]) for m in ev.get("markets", []) if m.get("closedTime")})
        if i % 50 == 0:
            print(i, len(evs), flush=True)
            json.dump(out, open(META, "w"))
        time.sleep(0.1)
    json.dump(out, open(META, "w"))
    print("events", len(out))


def tape(n=160):
    fills = [json.loads(l) for l in open(SRC)]
    by = defaultdict(float)
    cond = {}
    for f in fills:
        if "-game" in f["slug"]:
            by[f["slug"]] += f["size"] * f["price"]
            cond[f["slug"]] = (f["condition_id"], f["timestamp"])
    pick = sorted(by, key=lambda s: -cond[s][1])[:n]
    done = {json.loads(l)["slug"] for l in open(PTAPE)} if os.path.exists(PTAPE) else set()
    with open(PTAPE, "a") as fh:
        for i, s in enumerate(pick):
            if s in done:
                continue
            rows = walk("/trades", 200000, condition=cond[s][0], limit=1000, taker_only="true")
            fh.write(json.dumps(dict(slug=s, trades=[[r["timestamp"], r["proxy_wallet"], r["side"], r["outcome_index"], r["size"], r["price"], r.get("name") or ""]
                                                     for r in rows])) + "\n")
            fh.flush()
            print(i, s, len(rows), flush=True)


def study():
    links = {json.loads(l)["slug"]: json.loads(l)["kalshi"] for l in open(MKTS)}
    meta_ = json.load(open(META))
    q, qt = {}, {}
    for l in open(TAPE):
        t = json.loads(l)
        q[t["ticker"]] = quote_series(t["trades"])
        qt[t["ticker"]] = [x[0] for x in q[t["ticker"]]]

    def mid(k, idx, ts):
        for tk, flip in ((k[idx]["ticker"], False), (k[1 - idx]["ticker"], True)):
            i = bisect.bisect_right(qt.get(tk, []), ts) - 1
            if i >= 0 and ts - q[tk][i][0] <= 300:
                m = (q[tk][i][1] + q[tk][i][2]) / 2
                return 1 - m if flip else m
        return None

    fills = sorted((json.loads(l) for l in open(SRC)), key=lambda f: f["timestamp"])
    rows = []
    for f in fills:
        if f["side"] != "BUY" or f["slug"] not in links or f["event_slug"] not in meta_:
            continue
        m = meta_[f["event_slug"]]
        if not m["start"]:
            continue
        k = links[f["slug"]]
        ts = f["timestamp"]
        is_map = "-game" in f["slug"]
        mapn = int(f["slug"][-1]) if is_map else None
        ends = sorted(v for s, v in m["closed"].items() if "-game" in s and s[-1].isdigit() and len(s.split("-game")[1]) == 1)
        if ts < m["start"]:
            phase = "1 before the match starts"
        elif is_map:
            prev_end = m["closed"].get(f["slug"][:-1] + str(mapn - 1)) if mapn > 1 else m["start"]
            this_end = m["closed"].get(f["slug"])
            if prev_end is None or this_end is None:
                continue
            if ts < prev_end:
                phase = "2 map market, earlier map still playing"
            elif ts > this_end - 180:
                phase = "5 map market, last 3 min"
            else:
                phase = "3 map market, this map playing"
        else:
            in_break = any(0 <= ts - e <= 600 for e in ends)
            phase = "6 match market, break between maps" if in_break else "4 match market, a map playing"
        won = k[f["outcome_index"]]["result"] == "yes"
        r = dict(ts=ts, slug=f["slug"], ev=f["event_slug"], idx=f["outcome_index"], size=f["size"], price=f["price"], usd=f["size"] * f["price"],
                 won=won, phase=phase, k=k, pnl=f["size"] * ((1.0 if won else 0.0) - f["price"]))
        r["path"] = {dt: mid(k, f["outcome_index"], ts + dt) for dt in (-120, -60, -30, -10, -5, -2, 0, 2, 5, 10, 30, 60, 120, 300, 900)}
        rows.append(r)
    tot = sum(r["usd"] for r in rows)
    L = ["# Digging into aaaa298: what is his edge?", "", f"{len(rows):,} buys, ${tot:,.0f}. Real start and map-end times from Polymarket.", ""]

    # 1. phases, with split of profit into "first 5 minutes" and "the rest"
    L += ["## 1. When he bets, and where the profit comes from", "",
          "Profit is split in two: what the price did in the first 5 minutes after his buy (news he had early), and what happened after that until the end (being right about the game).", "",
          "| When | Buys | Share of money | Avg price | Return | Profit | t | of which first 5 min | of which after 5 min |", "|---|---|---|---|---|---|---|---|---|"]
    g = defaultdict(list)
    for r in rows:
        g[r["phase"]].append(r)
    g["ALL"] = rows
    for k in sorted(g):
        v = g[k]
        usd = sum(r["usd"] for r in v); pnl = sum(r["pnl"] for r in v)
        per = defaultdict(float)
        early = late = 0.0
        for r in v:
            per[r["ev"]] += r["pnl"]
            m5 = r["path"][300]
            if m5 is None:
                m5 = r["price"]
            early += r["size"] * (m5 - r["price"]); late += r["size"] * ((1.0 if r["won"] else 0.0) - m5)
        L.append(f"| {k} | {len(v):,} | {usd / tot * 100:.0f}% | {usd / sum(r['size'] for r in v) * 100:.0f}c | {pnl / usd * 100:+.1f}% | ${pnl:,.0f} | "
                 f"{stat(list(per.values())):+.1f} | ${early:,.0f} | ${late:,.0f} |")
    L.append("")

    # 2. event study
    L += ["## 2. Kalshi price of his team around each buy (cents, 0 = two seconds before he buys)", "",
          "| When | " + " | ".join(f"{dt:+d}s" for dt in (-120, -60, -30, -10, -5, 0, 2, 5, 10, 30, 60, 120, 300, 900)) + " |", "|---|" + "---|" * 14]
    for k in sorted(g):
        cells = []
        for dt in (-120, -60, -30, -10, -5, 0, 2, 5, 10, 30, 60, 120, 300, 900):
            xs = [(r["path"][dt] - r["path"][-2]) * r["usd"] for r in g[k] if r["path"][dt] is not None and r["path"][-2] is not None]
            ws = [r["usd"] for r in g[k] if r["path"][dt] is not None and r["path"][-2] is not None]
            cells.append(f"{sum(xs) / max(sum(ws), 1) * 100:+.1f}")
        L.append(f"| {k} | " + " | ".join(cells) + " |")
    L += ["", "(Weighted by dollars. A rise before 0 means the market was already moving; a rise after 0 means he was early.)", ""]

    # 3. rhythm
    by = defaultdict(list)
    for r in rows:
        by[r["slug"]].append(r)
    gaps = []
    for v in by.values():
        gaps += [b["ts"] - a["ts"] for a, b in zip(v, v[1:])]
    gaps.sort()
    c = Counter("same second" if x < 1 else "1-10s" if x < 10 else "10-60s" if x < 60 else "1-3 min" if x < 180 else "3-10 min" if x < 600 else "10 min+" for x in gaps)
    L += ["## 3. Rhythm inside one market", "", "Time between one buy and the next: " + ", ".join(f"{k} {c[k] / len(gaps) * 100:.0f}%" for k in ("same second", "1-10s", "10-60s", "1-3 min", "3-10 min", "10 min+")), ""]

    # 4. flips: when he switches team, what had the price done
    L += ["## 4. When he switches to the other team", "", "| | Switches | Old team's price change since his last buy of it | New team: win rate | New team: return |", "|---|---|---|---|---|"]
    sw = []
    for v in by.values():
        for a, b in zip(v, v[1:]):
            if a["idx"] != b["idx"] and b["ts"] - a["ts"] > 5:
                m_then, m_now = mid(a["k"], a["idx"], a["ts"]), mid(a["k"], a["idx"], b["ts"] - 2)
                if m_then is not None and m_now is not None:
                    sw.append((m_now - m_then, b))
    for name, lo, hi in (("old team fell 10c+", -9, -0.10), ("old team fell 3-10c", -0.10, -0.03), ("about flat", -0.03, 0.03), ("old team rose 3-10c", 0.03, 0.10), ("old team rose 10c+", 0.10, 9)):
        v = [(d, b) for d, b in sw if lo <= d < hi]
        if v:
            usd = sum(b["usd"] for _, b in v)
            L.append(f"| {name} | {len(v):,} ({len(v) / len(sw) * 100:.0f}%) | {sum(d for d, _ in v) / len(v) * 100:+.1f}c | {sum(b['won'] for _, b in v) / len(v) * 100:.0f}% | {sum(b['pnl'] for _, b in v) / usd * 100:+.1f}% |")
    L.append("")

    # 5. net position per market at the end
    L += ["## 5. Where his money ends up in each market", ""]
    res = []
    for s, v in by.items():
        sh = [sum(r["size"] for r in v if r["idx"] == i) for i in (0, 1)]
        cost = sum(r["usd"] for r in v)
        w = next((r["idx"] for r in v if r["won"]), None)
        if w is None:
            w = 1 - v[0]["idx"]
        res.append((sh[w] - cost, cost, sh[w], sh[1 - w]))
    winm = sum(p > 0 for p, *_ in res)
    L += [f"- Markets: {len(res)}. Profitable: {winm} ({winm / len(res) * 100:.0f}%).",
          f"- Average win ${sum(p for p, *_ in res if p > 0) / max(winm, 1):,.0f}; average loss ${sum(p for p, *_ in res if p <= 0) / max(len(res) - winm, 1):,.0f}.",
          f"- Shares held on the winner vs the loser at the end: {sum(r[2] for r in res) / sum(r[3] for r in res):.2f} to 1.", ""]

    # 6. the crowd on Polymarket (needs `tape`)
    if os.path.exists(PTAPE):
        lead = Counter(); vol = defaultdict(float); same_dir = defaultdict(lambda: [0, 0]); n_my = 0
        before_me = []
        share = []
        for l in open(PTAPE):
            t = json.loads(l)
            tr = sorted(t["trades"])
            mine = [x for x in tr if x[1] == ME and x[2] == "BUY"]
            if not mine:
                continue
            allv = sum(x[4] * x[5] for x in tr)
            share.append(sum(x[4] * x[5] for x in mine) / max(allv, 1))
            times = [x[0] for x in tr]
            for x in tr:
                if x[1] != ME:
                    vol[(x[1], x[6])] += x[4] * x[5]
            last = -1e9
            for x in mine:
                if x[0] - last < 20:
                    continue
                last = x[0]; n_my += 1
                lo, hi = bisect.bisect_left(times, x[0] - 10), bisect.bisect_right(times, x[0] + 10)
                first = {}
                for y in tr[lo:hi]:
                    if y[1] == ME:
                        continue
                    d = (y[3] == x[3]) == (y[2] == "BUY")      # same direction as him
                    key = (y[1], y[6])
                    same_dir[key][0 if d else 1] += 1
                    if d and key not in first:
                        first[key] = y[0] - x[0]
                for key, dt in first.items():
                    lead[(key, "before" if dt < 0 else "same second" if dt == 0 else "after")] += 1
                pre = [y for y in tr[bisect.bisect_left(times, x[0] - 30):bisect.bisect_left(times, x[0])] if y[1] != ME]
                if pre:
                    p_last = pre[-1][5] if pre[-1][3] == x[3] else 1 - pre[-1][5]
                    before_me.append(x[5] - p_last)
        share.sort(); before_me.sort()
        L += ["## 6. The crowd on Polymarket (his last 160 map markets, every taker trade)", "",
              f"- He is typically {share[len(share) // 2] * 100:.0f}% of all taker volume in a market.",
              f"- His price vs the last trade in the 30s before him: typical {before_me[len(before_me) // 2] * 100:+.1f}c "
              f"(paid 2c+ more than the last trade {sum(x >= 0.02 for x in before_me) / len(before_me) * 100:.0f}% of the time, 2c+ less {sum(x <= -0.02 for x in before_me) / len(before_me) * 100:.0f}%).", "",
              f"Other wallets trading the same direction within 10 seconds of his {n_my:,} bursts:", "",
              "| Wallet | Total taker volume in these markets | Times with him | Same direction | Usually before him | Same second | After him |", "|---|---|---|---|---|---|---|"]
        tops = sorted(same_dir, key=lambda k: -(same_dir[k][0] + same_dir[k][1]))[:15]
        for k in tops:
            a, b = same_dir[k]
            L.append(f"| {k[1] or k[0][:10]} | ${vol[k]:,.0f} | {a + b:,} | {a / (a + b) * 100:.0f}% | {lead[(k, 'before')]} | {lead[(k, 'same second')]} | {lead[(k, 'after')]} |")
        L.append("")
    open("results/deep_cs2.md", "w").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    {"meta": meta, "tape": tape, "study": study}[sys.argv[1]]()
