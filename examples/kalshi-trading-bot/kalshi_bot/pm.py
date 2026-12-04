"""The same simple rules, tried on Polymarket US, where API fees are much lower.

    python -m kalshi_bot.pm fetch      # pre-game prices for every finished game-winner market
    python -m kalshi_bot.pm test       # price-band rules, first week to hunt, second week to check

Polymarket US charges API takers 0.0695 x price x (1 - price) and rebates 70% of it until
31 Dec 2026, so the fee at 50c is about 0.5c against Kalshi's 1.75c. Rules that lost only
the fee on Kalshi are worth a second look here.

Entry: the displayed ask 60 minutes before the scheduled start (longPrice for the first
team, shortPrice for the other), plus the fee. Held to settlement.
"""
from __future__ import annotations

import argparse
import json
import math
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from .crossvenue import PM_FILE, get

OUT = "data/pm_pregame.jsonl"
BANDS = [(0.03, 0.15), (0.15, 0.35), (0.35, 0.50), (0.50, 0.65), (0.65, 0.80), (0.80, 0.90), (0.90, 0.95), (0.95, 0.99)]


def one(m):
    h = get("/v1/price-history", symbol=m["slug"], fidelity=1,
            **{"timestamp.startTimestamp": int(m["start"] - 3 * 3600), "timestamp.endTimestamp": int(m["start"] + 300)})
    pts = [(p["timestamp"], p.get("longPrice"), p.get("shortPrice")) for p in (h or {}).get("history") or []]
    snap = {}
    for mins in (120, 60, 30, 5):
        cut = m["start"] - mins * 60
        prev = [p for p in pts if cut - 600 <= p[0] <= cut and p[1] is not None and p[2] is not None]
        if prev:
            snap[str(mins)] = [prev[-1][1], prev[-1][2]]
    return dict(m, snap=snap)


def fetch():
    ms = [json.loads(l) for l in open(PM_FILE)]
    done = set()
    try:
        done = {json.loads(l)["slug"] for l in open(OUT)}
    except FileNotFoundError:
        pass
    ms = [m for m in ms if m["slug"] not in done]
    with open(OUT, "a") as fh, ThreadPoolExecutor(6) as ex:
        for i, r in enumerate(ex.map(one, ms)):
            fh.write(json.dumps(r) + "\n")
            if i % 1000 == 0:
                fh.flush()
                print(f"  {i}/{len(ms)}", flush=True)
            time.sleep(0.02)
    print("done")


def score(tr):
    n = len(tr)
    if n < 2:
        return dict(n=n, roi=0.0, t=0.0, win=0.0)
    pnl = [p for p, _ in tr]
    m = sum(pnl) / n
    var = sum((x - m) ** 2 for x in pnl) / (n - 1)
    return dict(n=n, roi=sum(pnl) / sum(c for _, c in tr) * 100, t=m / math.sqrt(var / n) if var else 0.0,
                win=sum(p > 0 for p in pnl) / n * 100)


def test(coef, mins, cut, out, max_spread):
    cut_ts = datetime.fromisoformat(cut).replace(tzinfo=timezone.utc).timestamp()
    rows = [json.loads(l) for l in open(OUT)]
    cells = {"hunt": defaultdict(list), "check": defaultdict(list)}
    used = 0
    for r in rows:
        s = r["snap"].get(str(mins))
        if not s:
            continue
        lp, sp = s
        if not (0 < lp < 1 and 0 < sp < 1) or lp + sp - 1 > max_spread or lp + sp < 1:
            continue
        used += 1
        part = "hunt" if r["start"] < cut_ts else "check"
        fav, dog = (("long", lp), ("short", sp)) if lp >= sp else (("short", sp), ("long", lp))
        for role, (side, p) in (("favourite", fav), ("underdog", dog)):
            win = r["long_won"] if side == "long" else not r["long_won"]
            cost = p + coef * p * (1 - p)
            pnl = (1.0 if win else 0.0) - cost
            band = next((b for b in BANDS if b[0] <= p < b[1]), None)
            if band is None:
                continue
            for g in ("ALL", r["league"]):
                cells[part][(g, band)].append((pnl, cost))
            cells[part][("ALL", role)].append((pnl, cost))
    L = ["# Simple rules on Polymarket US game-winner markets", "",
         f"{used:,} finished games with a quote {mins} minutes before the start (spread at most {max_spread*100:.0f}c). "
         f"Fee coefficient {coef:.4f}. Hunt: games before {cut}. Check: games from {cut}.", "",
         "| Group | Price paid | Hunt: trades | Hunt: return | Hunt: t | Check: trades | Check: win rate | Check: return | Check: t | Verdict |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    n_rules = cand = held = 0
    rowsout = []
    for k, tr in cells["hunt"].items():
        s = score(tr)
        if s["n"] < 100:
            continue
        n_rules += 1
        v = score(cells["check"].get(k, []))
        if s["t"] >= 2 or k[0] == "ALL":
            ok = s["t"] >= 2 and v["t"] >= 2 and v["n"] >= 100
            cand += s["t"] >= 2
            held += ok
            name = k[1] if isinstance(k[1], str) else f"{k[1][0]*100:.0f}-{k[1][1]*100:.0f}c"
            verdict = "HOLDS" if ok else ("fails" if s["t"] >= 2 else "-")
            rowsout.append((-s["t"], f"| {k[0]} | {name} | {s['n']:,} | {s['roi']:+.2f}% | {s['t']:+.1f} | {v['n']:,} | {v['win']:.1f}% | {v['roi']:+.2f}% | {v['t']:+.1f} | {verdict} |"))
    for _, line in sorted(rowsout):
        L.append(line)
        print(line)
    L += ["", f"Rules with 100+ hunt trades: {n_rules}. Looked good in the hunt week: {cand}. Held in the check week: {held}."]
    print(L[-1])
    if out:
        open(out, "w").write("\n".join(L) + "\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=("fetch", "test"))
    ap.add_argument("--fee", type=float, default=0.0695 * 0.3)
    ap.add_argument("--mins", type=int, default=60)
    ap.add_argument("--cut", default="2026-11-27")
    ap.add_argument("--max-spread", type=float, default=0.04)
    ap.add_argument("--out", default="results/polymarket_rules.md")
    a = ap.parse_args()
    if a.cmd == "fetch":
        fetch()
    else:
        test(a.fee, a.mins, a.cut, a.out, a.max_spread)


if __name__ == "__main__":
    main()
