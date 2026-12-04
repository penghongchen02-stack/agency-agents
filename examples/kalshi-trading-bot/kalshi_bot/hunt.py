"""Hunt for a rule, then check it on months the hunt never saw.

    python -m kalshi_bot.hunt --data data/climate_and_weather_2026.jsonl --train-to 2026-07-01

A rule is: group (a series, or a family of series) x side x price band x hours left.
Each market gives at most one trade per rule (first hourly snapshot that fits), bought at
the displayed ask plus the taker fee and held to settlement.

Step 1 scores every rule on the months before --train-to.
Step 2 takes only the rules that looked good there and scores them once on the later months.
With thousands of rules, a few will look good in step 1 by luck. Only step 2 counts.
"""
from __future__ import annotations

import argparse
import glob
import math
import re
from collections import defaultdict
from datetime import datetime, timezone

from .backtest import load
from .fees import taker_fee_per_contract as fee
from .lab import snaps

BANDS = [(0.03, 0.15), (0.15, 0.35), (0.35, 0.50), (0.50, 0.65), (0.65, 0.80), (0.80, 0.90), (0.90, 0.95), (0.95, 0.99)]
HOURS = [(0, 2), (2, 6), (6, 12), (12, 24), (24, 72), (72, 1e9)]


def family(series: str) -> str:
    """KXHIGHNY, KXHIGHTPHX -> KXHIGH*; KXRAINDCHI -> KXRAIN*."""
    m = re.match(r"(KX)?(HIGH|LOW|RAIN|SNOW|HUR|TORNADO|AVGT|HDD|CDD|WIND|EMERGENCY|TEMP)", series)
    return (m.group(2) + "*") if m else series


def trades_of(row, max_spread):
    """Yield (rule_key_parts, pnl, cost) candidates: first fitting snapshot per (side, band, hours)."""
    seen = set()
    mult = float(row.get("fee_multiplier") or 1)
    yes = row["result"] == "yes"
    for _i, t, bid, ask in snaps(row, max_spread=max_spread):
        hrs = (row["close_ts"] - t) / 3600
        hb = next((h for h in HOURS if h[0] <= hrs < h[1]), None)
        if hb is None:
            continue
        for side, p in (("yes", ask), ("no", round(1 - bid, 4))):
            band = next((b for b in BANDS if b[0] <= p < b[1]), None)
            if band is None:
                continue
            for key in ((side, band, hb), (side, band, None)):
                if key in seen:
                    continue
                seen.add(key)
                cost = p + fee(p, mult)
                win = yes if side == "yes" else not yes
                yield key, (1.0 if win else 0.0) - cost, cost, t


def score(tr):
    """tr: list of (event, pnl, cost). Event-clustered t on pnl per contract."""
    ev = defaultdict(float)
    for e, pnl, _ in tr:
        ev[e] += pnl
    n, k = len(tr), len(ev)
    tot = sum(p for _, p, _ in tr)
    cost = sum(c for _, _, c in tr)
    if k < 2:
        return dict(n=n, events=k, roi=0.0, t=0.0, win=0.0)
    m = tot / k
    var = sum((x - m) ** 2 for x in ev.values()) / (k - 1)
    t = m / math.sqrt(var / k) if var > 0 else 0.0
    return dict(n=n, events=k, roi=tot / cost * 100, t=t, win=sum(p > 0 for _, p, _ in tr) / n * 100)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", nargs="+", required=True)
    ap.add_argument("--train-to", default="2026-07-01", help="months before this date are for hunting, later ones for checking")
    ap.add_argument("--min-events", type=int, default=80)
    ap.add_argument("--min-t", type=float, default=2.5)
    ap.add_argument("--max-spread", type=float, default=0.03)
    ap.add_argument("--out")
    ap.add_argument("--title", default="Rule hunt")
    a = ap.parse_args()
    cut = datetime.fromisoformat(a.train_to).replace(tzinfo=timezone.utc).timestamp()
    rows, seen = [], set()
    for pat in a.data:
        for f in sorted(glob.glob(pat)):
            for r in load(f):
                if r["ticker"] not in seen and r.get("result") in ("yes", "no"):
                    seen.add(r["ticker"])
                    rows.append(r)
    train, valid = defaultdict(list), defaultdict(list)
    for r in rows:
        s = r.get("series") or r["ticker"].split("-")[0]
        groups = {("series", s), ("family", family(s)), ("all", "ALL")}
        for tag in r.get("tags") or []:
            groups.add(("tag", tag))
        ev = r.get("event_ticker") or r.get("event")
        for key, pnl, cost, t in trades_of(r, a.max_spread):
            for g in groups:
                (train if t < cut else valid)[(g,) + key].append((ev, pnl, cost))
    n_rules = len(train)
    cands = []
    for k, tr in train.items():
        s = score(tr)
        if s["events"] >= a.min_events and s["t"] >= a.min_t:
            cands.append((k, s))
    cands.sort(key=lambda x: -x[1]["t"])
    L = [f"# {a.title}", "",
         f"{len(rows):,} markets. Hunt period: before {a.train_to}. Check period: {a.train_to} onward.", "",
         f"- Rules tried: {n_rules:,}",
         f"- Looked good in the hunt period (t >= {a.min_t}, {a.min_events}+ events): {len(cands)}",
         f"- Expected by pure luck: about {n_rules * 0.0062:.0f}" if a.min_t == 2.5 else "", "",
         "| Group | Side | Price | Hours left | Hunt: trades | Hunt: return | Hunt: t | Check: trades | Check: win rate | Check: return | Check: t | Verdict |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    passed = 0
    for k, s in cands:
        (gk, gv), side, band, hb = k
        v = score(valid.get(k, []))
        ok = v["events"] >= 40 and v["t"] >= 2.0 and v["roi"] > 0
        passed += ok
        verdict = "HOLDS" if ok else ("too few to check" if v["events"] < 40 else "fails")
        hrs = "any" if hb is None else (f"{hb[0]}-{hb[1]}h" if hb[1] < 1e8 else f"{hb[0]}h+")
        line = (f"| {gv} | {side.upper()} | {band[0]*100:.0f}-{band[1]*100:.0f}c | {hrs} | {s['n']:,} | {s['roi']:+.2f}% | {s['t']:+.1f} | "
                f"{v['n']:,} | {v['win']:.1f}% | {v['roi']:+.2f}% | {v['t']:+.1f} | {verdict} |")
        L.append(line)
        print(line)
    L += ["", f"**Rules that held up on the unseen months: {passed} of {len(cands)}.**"]
    print(f"rules={n_rules} candidates={len(cands)} held={passed}")
    if a.out:
        open(a.out, "w").write("\n".join(x for x in L) + "\n")


if __name__ == "__main__":
    main()
