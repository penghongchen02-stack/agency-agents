"""Learn how a Polymarket trader's bot works from its own trade history.

    python -m kalshi_bot.trader_lab fetch --days 7            # download every fill of the chosen wallets
    python -m kalshi_bot.trader_lab profile                   # fingerprint each bot: what, when, how

Trades come from Polymarket's public data API. Each fill is tagged maker (their resting
order was hit) or taker (they hit someone else's order) by downloading the feed twice:
once with taker fills only, once with everything.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import time
from collections import Counter, defaultdict

import requests

API = "https://data-api.polymarket.com/v2"
TRADERS = {   # name -> wallet (from the reports' profile links)
    "x-MoneyForWhiskas": "0x3048d65321be3497164cdfc2996f94f98a2e7537",
    "sixx7": "0xee55214ee3a9ee22a404663c76ca832577df7b04",
    "aaaa298": "0x4ebc2722adc772bde8680792d0a6fdf15499a33d",
    "SineNooneEI": "0x38337de21ff0bb0a11a40761507d51e318d633d1",
    "geiyecapixie": "0xcae693bcf9696a2ebf0a62de767719b45f354f85",
    "SirMartingale": "0x9eb48be5d329b282b8a18473db7ca6eaeeec65a1",
    "PBot-6": "0x21d0a97aac03917e752857a551bbe5103a00e8d7",
    "neversmiling": "0xfcdc071df7080c214196bb0b3b751e5417f9d8e3",
    "Bonereaper": "0xeebde7a0e019a63e6b476eb425505b7b3e6eba30",
    "ohanism": "0x89b5cdaaa4866c1e738406712012a630b4078beb",
    "RandomGameBet": "0x904ed7c7820a434ea9b11e7333ed69190d850bec",
    "ratue": "0x912a58103662ebe2e30328a305bc33131eca0f92",
    "vito3corleone": "0x34dd4a4b70eaf79a17878f7938263c801d4dfd83",
    "ferrariChampions2026": "0xfe787d2da716d60e8acff57fb87eb13cd4d10319",
    "BillBenter2026": "0x84ad9c5c547a82ec9a08547b94bd922446e5bfb7",
    "humbleboy": "0x4b59e178095b9bb5ba97598244f2ca8b02fc3aa6",
    "lbtrading": "0xa6db8383b756f1e58c504ff4179e19427dd73155",
    "HondaCivic": "0x15ceffed7bf820cd2d90f90ea24ae9909f5cd5fa",
}
KEEP = ("side", "token_id", "condition_id", "size", "price", "timestamp", "title", "slug", "event_slug", "outcome",
        "outcome_index", "transaction_hash")


def get(path, **params):
    for attempt in range(10):
        try:
            r = requests.get(API + path, params={k: v for k, v in params.items() if v is not None}, timeout=90)
            if r.status_code == 200:
                return r.json()
            if r.status_code in (429, 503):
                time.sleep(float(r.headers.get("Retry-After", 2 + attempt)))
                continue
            print("  http", r.status_code, r.text[:200], flush=True)
            return None
        except requests.RequestException:
            time.sleep(2 + attempt)
    return None


def walk(path, max_rows, **params):
    rows, cur = [], None
    while len(rows) < max_rows:
        d = get(path, cursor=cur, **params) if cur is None else get(path, cursor=cur, **{k: v for k, v in params.items() if k != "limit"})
        if not d or not d.get("data"):
            break
        rows += d["data"]
        cur = (d.get("pagination") or {}).get("next_cursor")
        if not cur:
            break
    return rows


def fetch(days, max_rows, only):
    os.makedirs("data/traders", exist_ok=True)
    start = int(time.time()) - days * 86400
    for name, addr in TRADERS.items():
        if only and name not in only:
            continue
        out = f"data/traders/{name}.jsonl"
        if os.path.exists(out):
            continue
        allr = walk("/trades", max_rows, user=addr, limit=1000, start=start, taker_only="false")
        tak = walk("/trades", max_rows, user=addr, limit=1000, start=start, taker_only="true")
        tkeys = Counter((t["transaction_hash"], t["token_id"], t["side"], t["size"], t["price"]) for t in tak)
        acts = walk("/activity", max_rows, user=addr, limit=1000, start=start, type="MERGE,SPLIT,REDEEM,CONVERSION")
        with open(out, "w") as fh:
            for t in allr:
                k = (t["transaction_hash"], t["token_id"], t["side"], t["size"], t["price"])
                row = {x: t.get(x) for x in KEEP}
                if tkeys[k] > 0:
                    tkeys[k] -= 1
                    row["taker"] = True
                else:
                    row["taker"] = False
                fh.write(json.dumps(row) + "\n")
        with open(f"data/traders/{name}.activity.jsonl", "w") as fh:
            for a in acts:
                fh.write(json.dumps({k: a.get(k) for k in ("type", "timestamp", "condition_id", "size", "usdc_size", "title", "slug", "outcome_index")}) + "\n")
        print(f"{name:<20} fills={len(allr):>7} taker={len(tak):>7} merges/redeems={len(acts):>6}", flush=True)


def kind(slug):
    m = re.match(r"([a-z]+)-updown-(\d+[mh])-(\d+)", slug or "")
    if m:
        return f"crypto {m.group(2)} up/down", m.group(1), int(m.group(3))
    if re.search(r"up-or-down", slug or ""):
        return "crypto hourly/daily up/down", None, None
    if re.search(r"temperature|rain|snow|hurricane", slug or ""):
        return "weather", None, None
    return (slug or "?").split("-")[0], None, None


def load(name):
    return [json.loads(l) for l in open(f"data/traders/{name}.jsonl")]


def profile(only):
    L = ["# How each bot trades (from its own fills)", ""]
    for name in TRADERS:
        if (only and name not in only) or not os.path.exists(f"data/traders/{name}.jsonl"):
            continue
        tr = load(name)
        if not tr:
            continue
        n = len(tr)
        usd = sum(t["size"] * t["price"] for t in tr)
        span = (max(t["timestamp"] for t in tr) - min(t["timestamp"] for t in tr)) / 86400 or 1
        kinds = Counter()
        for t in tr:
            kinds[kind(t["slug"])[0]] += t["size"] * t["price"]
        maker = sum(not t["taker"] for t in tr) / n
        buys = sum(t["side"] == "BUY" for t in tr) / n
        by_mkt = defaultdict(lambda: defaultdict(float))
        for t in tr:
            if t["side"] == "BUY":
                by_mkt[t["condition_id"]][t["outcome_index"]] += t["size"]
        both = sum(len(v) > 1 for v in by_mkt.values()) / max(len(by_mkt), 1)
        # paired cost: average price paid for outcome 0 + outcome 1 in markets where both were bought
        cost = defaultdict(lambda: defaultdict(lambda: [0.0, 0.0]))
        for t in tr:
            if t["side"] == "BUY":
                c = cost[t["condition_id"]][t["outcome_index"]]
                c[0] += t["size"] * t["price"]; c[1] += t["size"]
        pair, wsum = 0.0, 0.0
        for v in cost.values():
            if len(v) == 2:
                (a, b) = v.values()
                m = min(a[1], b[1])
                pair += (a[0] / a[1] + b[0] / b[1]) * m
                wsum += m
        prices = sorted(t["price"] for t in tr)
        q = lambda p: prices[int(p * (n - 1))]
        secs = [t["timestamp"] - kind(t["slug"])[2] for t in tr if kind(t["slug"])[2]]
        sizes = sorted(t["size"] * t["price"] for t in tr)
        L += [f"## {name}", "",
              f"- Fills: {n:,} over {span:.1f} days ({n/span:,.0f} a day), ${usd:,.0f} traded",
              f"- Markets: {', '.join(f'{k} {v/usd*100:.0f}%' for k, v in kinds.most_common(5))}",
              f"- Resting orders (maker) {maker*100:.0f}% / hitting orders (taker) {(1-maker)*100:.0f}%; buys {buys*100:.0f}%, sells {(1-buys)*100:.0f}%",
              f"- Bought both outcomes in {both*100:.0f}% of {len(by_mkt):,} markets"
              + (f"; average cost of a matched pair {pair/wsum*100:.1f}c (under 100c = locked-in profit)" if wsum else ""),
              f"- Prices paid: 10% below {q(.1)*100:.0f}c, median {q(.5)*100:.0f}c, 90% below {q(.9)*100:.0f}c; typical fill ${sizes[n//2]:.2f}"]
        if secs:
            secs.sort()
            L.append(f"- Timing inside the market window: median {secs[len(secs)//2]:.0f}s after it opens "
                     f"(10% by {secs[len(secs)//10]:.0f}s, 90% by {secs[len(secs)*9//10]:.0f}s)")
        L.append("")
    open("results/trader_profiles.md", "w").write("\n".join(L) + "\n")
    print("\n".join(L))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=("fetch", "profile"))
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--max-rows", type=int, default=400000)
    ap.add_argument("--only", nargs="*")
    a = ap.parse_args()
    if a.cmd == "fetch":
        fetch(a.days, a.max_rows, a.only)
    else:
        profile(a.only)


if __name__ == "__main__":
    main()
