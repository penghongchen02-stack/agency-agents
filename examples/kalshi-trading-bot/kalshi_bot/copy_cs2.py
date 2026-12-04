"""Copy a winning Polymarket trader on Kalshi (Counter-Strike).

    python -m kalshi_bot.copy_cs2 fetch     # Kalshi trade tape for the matches he traded
    python -m kalshi_bot.copy_cs2 test [start end out]   # buy on Kalshi what he just bought on Polymarket

aaaa298 only hits orders, only Counter-Strike, and made about $240K in a week. Kalshi lists
the same matches and maps. Test: each time he buys a team, we buy the same team on Kalshi
`delay` seconds later at Kalshi's ask (from the real tape, cheapest of "buy YES on the team"
and "buy NO on the other team"), pay the taker fee and hold to the end. At most one copy per
market per minute, 1 contract each. t is clustered by match.
"""
from __future__ import annotations

import bisect
import json
import math
import re
import sys
from collections import defaultdict
from datetime import datetime, timezone

from .client import KalshiClient
from .fees import taker_fee_per_contract as fee
from .mm import _ts
from .mm_guard import quote_series

SRC, MKTS, TAPE = "data/traders/aaaa298.jsonl", "data/cs2_kalshi.jsonl", "data/cs2_trades.jsonl"


def norm(s):
    return re.sub(r"[^a-z0-9]", "", s.lower().replace("team ", "").replace(" gaming", "").replace(" esports", ""))


def same(a, b):
    a, b = norm(a), norm(b)
    return a == b or (len(a) > 2 and len(b) > 2 and (a in b or b in a))


def his_markets():
    out = {}
    for l in open(SRC):
        r = json.loads(l)
        if r["slug"] in out:
            continue
        m = re.match(r"Counter-Strike: (.+?) vs (.+?)(?: \(BO\d\))?(?: - (.*))?$", r["title"])
        if not m:
            continue
        a, b, rest = m.groups()
        mp = re.match(r"Map (\d) Winner", rest or "")
        if rest and not mp and "(" not in r["title"]:
            continue
        if rest and not mp and not re.search(r"\(BO\d\)", r["title"]):
            continue
        d = re.search(r"(\d{4}-\d\d-\d\d)", r["slug"]).group(1)
        out[r["slug"]] = dict(slug=r["slug"], teams=[a.strip(), b.strip()], map=int(mp.group(1)) if mp else None,
                              day=datetime.fromisoformat(d).replace(tzinfo=timezone.utc).timestamp())
    return out


def fetch():
    c = KalshiClient(min_interval=0.26)
    lo = min(json.loads(l)["timestamp"] for l in open(SRC)) - 86400
    ks = []
    for s in ("KXCS2GAME", "KXCS2MAP"):
        cur = None
        while True:
            d = c.get("/markets", series_ticker=s, status="settled", limit=1000, min_close_ts=int(lo), cursor=cur)
            ks += [dict(ticker=m["ticker"], event=m["event_ticker"], series=s, team=m.get("yes_sub_title") or "",
                        close_ts=_ts(m["close_time"]), result=m["result"]) for m in d.get("markets", [])]
            cur = d.get("cursor")
            if not cur or not d.get("markets"):
                break
    by_ev = defaultdict(list)
    for k in ks:
        by_ev[k["event"]].append(k)
    hm, links = his_markets(), []
    for h in hm.values():
        want = "KXCS2MAP" if h["map"] else "KXCS2GAME"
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
            links.append(dict(slug=h["slug"], kalshi=[c2[0][0], c2[0][1]]))
    print(f"his markets {len(hm)}, matched on Kalshi {len(links)}", flush=True)
    with open(MKTS, "w") as fh:
        for l in links:
            fh.write(json.dumps(l) + "\n")
    done = set()
    try:
        done = {json.loads(l)["ticker"] for l in open(TAPE)}
    except FileNotFoundError:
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
            print(f"  {i + 1}/{len(links)}", flush=True)


def stat(per):
    n = len(per)
    if n < 2:
        return 0.0
    mu = sum(per) / n
    sd = math.sqrt(sum((x - mu) ** 2 for x in per) / (n - 1))
    return mu / (sd / math.sqrt(n)) if sd else 0.0


def test(start="2026-01-01", end="2027-01-01", out="results/copy_cs2.md"):
    lo, hi = (datetime.fromisoformat(d).replace(tzinfo=timezone.utc).timestamp() for d in (start, end))
    links = {json.loads(l)["slug"]: json.loads(l)["kalshi"] for l in open(MKTS)}
    tape = {}
    for l in open(TAPE):
        t = json.loads(l)
        tape[t["ticker"]] = t["trades"]
    q = {tk: quote_series(tr) for tk, tr in tape.items()}
    qt = {tk: [x[0] for x in v] for tk, v in q.items()}

    def quote(tk, ts):
        i = bisect.bisect_right(qt[tk], ts) - 1
        return q[tk][i] if i >= 0 and ts - q[tk][i][0] <= 120 else None

    fills = [json.loads(l) for l in open(SRC)]
    fills = [f for f in fills if f["side"] == "BUY" and f["slug"] in links and lo <= f["timestamp"] < hi]
    fills.sort(key=lambda f: f["timestamp"])
    L = ["# Copying aaaa298 (Counter-Strike) on Kalshi", "",
         f"{len(fills):,} of his buys in {len({f['slug'] for f in fills})} markets that Kalshi also listed, {start} to {end}.", "",
         "| Copy | Delay | Trades | Win rate | Avg price paid | Profit per trade | Return | Matches profitable | t | Verdict |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    bands = [("all his buys", 0, 1e9, 0, 1), ("his big buys ($500+)", 500, 1e9, 0, 1), ("his buys under 50c", 0, 1e9, 0, 0.5),
             ("his buys 50c and up", 0, 1e9, 0.5, 1)]
    for name, smin, smax, pmin, pmax in bands:
        for delay in (-60, 0, 5, 30, 120):
            per, n, wins, cost_sum, pnl_sum, seen = defaultdict(float), 0, 0, 0.0, 0.0, set()
            for f in fills:
                usd = f["size"] * f["price"]
                if not (smin <= usd < smax and pmin <= f["price"] < pmax):
                    continue
                k = links[f["slug"]]
                mine, other = k[f["outcome_index"]], k[1 - f["outcome_index"]]
                ts = f["timestamp"] + delay
                if ts >= mine["close_ts"] - 60:
                    continue
                key = (mine["ticker"], int(ts // 60))
                if key in seen:
                    continue
                a, b = quote(mine["ticker"], ts), quote(other["ticker"], ts)
                asks = [x for x in ((a[2] if a else None), (1 - b[1] if b else None)) if x is not None]
                if not asks:
                    continue
                p = min(asks)
                if not 0.02 <= p <= 0.98:
                    continue
                seen.add(key)
                c = p + fee(p, 1.0)
                pnl = (1.0 if mine["result"] == "yes" else 0.0) - c
                per[mine["event"].rsplit("-", 1)[0] if mine["series"] == "KXCS2MAP" else mine["event"]] += pnl
                n += 1; wins += pnl > 0; cost_sum += c; pnl_sum += pnl
            if n < 30:
                continue
            t = stat(list(per.values()))
            v = "WORKS" if t > 2 else "loses" if t < -2 else "no edge"
            dl = "1 min BEFORE him (cheating, for reference)" if delay < 0 else f"{delay}s after"
            L.append(f"| {name} | {dl} | {n:,} | {wins / n * 100:.1f}% | {cost_sum / n * 100:.1f}c | {pnl_sum / n * 100:+.2f}c | "
                     f"{pnl_sum / cost_sum * 100:+.2f}% | {sum(x > 0 for x in per.values())}/{len(per)} | {t:+.1f} | {v} |")
            print(L[-1], flush=True)
    # his own result on the same fills, at his Polymarket prices (no fee)
    per, cost, pnl = defaultdict(float), 0.0, 0.0
    for f in fills:
        k = links[f["slug"]][f["outcome_index"]]
        x = f["size"] * ((1.0 if k["result"] == "yes" else 0.0) - f["price"])
        per[f["event_slug"]] += x; cost += f["size"] * f["price"]; pnl += x
    L += ["", f"His own buys in these markets, held to the end at his Polymarket prices: ${pnl:,.0f} on ${cost:,.0f} "
              f"({pnl / cost * 100:+.2f}%), t {stat(list(per.values())):+.1f} over {len(per)} matches."]
    print(L[-1])
    open(out, "w").write("\n".join(L) + "\n")


if __name__ == "__main__":
    {"fetch": fetch, "test": test}[sys.argv[1]](*sys.argv[2:])
