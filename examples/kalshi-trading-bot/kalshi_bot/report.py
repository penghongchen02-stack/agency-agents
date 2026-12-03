"""Full strategy report for one category: every strategy as a $5,000 account, month by month.

    python -m kalshi_bot.report --data "data/sports_2026.jsonl" --out results/sports_2026.md

Each strategy runs as its own account from the first day to the last:
  * start with --cash (default $5,000);
  * risk --risk (default 1%) of current equity per trade, whole contracts only;
  * skip a trade when the cash is not there (money in unresolved markets is locked);
  * buy at the displayed ask plus Kalshi's taker fee; $1 per contract if it wins.
The report shows, per strategy: what it bought, how often it won, the result per
month, and the final balance.
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import os
import zlib
from collections import Counter, defaultdict
from datetime import datetime, timezone

from .backtest import load, stats
from .fees import taker_fee_per_contract as fee
from .lab import STRATEGIES, snaps, trade

BANDS = [(0.03, 0.15), (0.15, 0.35), (0.35, 0.50), (0.50, 0.65), (0.65, 0.85), (0.85, 0.95), (0.95, 0.99)]


def market_type(series: str, title: str) -> str:
    t = (title or "").lower()
    if "spread" in t or series.endswith("SPREAD"):
        return "Spread"
    if "total" in t or series.endswith("TOTAL"):
        return "Total"
    if series.endswith(("GAME", "MATCH")) or t.endswith((" game", " match", "winner")):
        return "Game winner"
    if any(k in t for k in ("champion", "mvp", "award", "season", "playoff", "division", "conference", "wins")):
        return "Futures"
    return "Props / other"


def annotate(rows, meta):
    for r in rows:
        m = meta.get(r["series"], {})
        tags = r.get("tags") or m.get("tags") or []
        r["sport"] = tags[0] if tags else "Other"
        r["league"] = r.get("series_title") or m.get("title") or r["series"]
        r["mtype"] = market_type(r["series"], r["league"])


def pick(side, lo, hi, where=None, hours=None):
    """First tradable quote where `side` is priced in [lo, hi). side: yes | no | favorite | underdog."""
    def strat(row):
        if where and not where(row):
            return None
        for _i, t, bid, ask in snaps(row):
            if hours and not (hours[0] <= (row["sched_ts"] - t) / 3600 < hours[1]):
                continue
            ya, na = ask, round(1 - bid, 4)
            s = side
            if side == "favorite":
                s = "yes" if ya >= na else "no"
            elif side == "underdog":
                s = "yes" if ya < na else "no"
            p = ya if s == "yes" else na
            if lo <= p < hi:
                f = fee(p, row.get("fee_multiplier") or 1.0)
                tr = trade(row, t, (1.0 if row["result"] == s else 0.0) - p - f, p + f)
                tr["side"] = s
                return tr
            if side in ("yes", "no"):
                continue          # keep waiting for the price to enter the band
            return None           # favorite/underdog: judged on the first quote only
        return None
    return strat


def plays(prefix, where, cat):
    """The full playbook for one specialty (a sport, a market type inside a sport, or a league)."""
    for side in ("yes", "no"):
        for lo, hi in BANDS:
            cat[f"{prefix} | {side.upper()} priced {int(lo * 100)}-{int(hi * 100)}c"] = pick(side, lo, hi, where)
    cat[f"{prefix} | NO on everything"] = pick("no", 0.02, 0.99, where)
    cat[f"{prefix} | YES on everything"] = pick("yes", 0.02, 0.99, where)
    cat[f"{prefix} | favorite 65-99c"] = pick("favorite", 0.65, 0.99, where)
    cat[f"{prefix} | heavy favorite 90-99c"] = pick("favorite", 0.90, 0.99, where)
    cat[f"{prefix} | slight favorite 50-65c"] = pick("favorite", 0.50, 0.65, where)
    cat[f"{prefix} | underdog 3-35c"] = pick("underdog", 0.03, 0.35, where)
    cat[f"{prefix} | slight underdog 35-50c"] = pick("underdog", 0.35, 0.50, where)
    for label, hrs in (("under 2h to go", (0, 2)), ("2-24h to go", (2, 24)), ("over 24h to go", (24, 1e9))):
        cat[f"{prefix} | favorite 85-99c, {label}"] = pick("favorite", 0.85, 0.99, where, hrs)


def short_plays(prefix, where, cat):
    cat[f"{prefix} | NO on everything"] = pick("no", 0.02, 0.99, where)
    cat[f"{prefix} | YES on everything"] = pick("yes", 0.02, 0.99, where)
    cat[f"{prefix} | favorite 65-99c"] = pick("favorite", 0.65, 0.99, where)
    cat[f"{prefix} | heavy favorite 90-99c"] = pick("favorite", 0.90, 0.99, where)
    cat[f"{prefix} | underdog 3-35c"] = pick("underdog", 0.03, 0.35, where)
    cat[f"{prefix} | close 35-65c, buy NO"] = pick("no", 0.35, 0.65, where)
    cat[f"{prefix} | close 35-65c, buy YES"] = pick("yes", 0.35, 0.65, where)


def catalogue(rows, min_markets=300):
    """Specialist bots: each one trades a single sport, a single market type within a
    sport, or a single league, with one rule. Plus generalist bots for comparison."""
    cat = {}
    plays("ALL SPORTS", None, cat)
    for name, strat in STRATEGIES.items():
        cat[f"ALL SPORTS | lab: {name}"] = strat
    for sp, n in Counter(r["sport"] for r in rows).most_common():
        if n < min_markets:
            continue
        plays(f"{sp} bot", (lambda r, sp=sp: r["sport"] == sp), cat)
    for (sp, mt), n in Counter((r["sport"], r["mtype"]) for r in rows).most_common():
        if n >= min_markets:
            short_plays(f"{sp} / {mt} bot", (lambda r, sp=sp, mt=mt: r["sport"] == sp and r["mtype"] == mt), cat)
    for (st, title), n in Counter((r["series"], r["league"]) for r in rows).most_common(60):
        if n >= min_markets:
            short_plays(f"League: {title} bot", (lambda r, st=st: r["series"] == st), cat)
    return cat


def account(trades, cash=5000.0, risk=0.02):
    """Run the trades through one account. Returns summary + per-month rows."""
    trades = sorted(trades, key=lambda t: (t["ts"], zlib.crc32((t["ticker"] or "").encode())))
    start, locked, open_pos = cash, 0.0, []
    months = defaultdict(lambda: dict(trades=0, wins=0, staked=0.0, pnl=0.0, skipped=0))
    taken = []
    peak, max_dd = cash, 0.0
    import heapq
    for i, t in enumerate(trades):
        while open_pos and open_pos[0][0] <= t["ts"]:
            _, _, payout, cost = heapq.heappop(open_pos)
            cash += payout
            locked -= cost
        equity = cash + locked
        peak = max(peak, equity)
        max_dd = max(max_dd, peak - equity)
        m = months[datetime.fromtimestamp(t["ts"], timezone.utc).strftime("%Y-%m")]
        n = math.floor(equity * risk / t["price"])
        if n < 1 or n * t["price"] > cash:
            m["skipped"] += 1
            continue
        cost = math.ceil(n * t["price"] * 10000 - 1e-6) / 10000
        payout = n * (t["pnl"] + t["price"])
        cash -= cost
        locked += cost
        heapq.heappush(open_pos, (t["close_ts"], i, payout, cost))
        m["trades"] += 1
        m["wins"] += t["pnl"] > 0
        m["staked"] += cost
        m["pnl"] += payout - cost
        taken.append(t)
    end = cash + sum(x[2] for x in open_pos)
    return dict(start=start, end=end, max_dd=max_dd, taken=taken, months=dict(sorted(months.items())))


def describe(taken, rows_by_ticker):
    sports, types, series = Counter(), Counter(), Counter()
    for t in taken:
        r = rows_by_ticker.get(t["ticker"], {})
        sports[r.get("sport", "?")] += 1
        types[r.get("mtype", "?")] += 1
        series[r.get("series_title") or t.get("series") or "?"] += 1
    top = lambda c, k: ", ".join(f"{name} {n * 100 // max(len(taken), 1)}%" for name, n in c.most_common(k))
    hold = sorted((t["close_ts"] - t["ts"]) / 3600 for t in taken)
    med = hold[len(hold) // 2] if hold else 0
    return top(sports, 4), top(types, 3), top(series, 4), (f"{med:.1f} hours" if med < 48 else f"{med / 24:.0f} days")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data", default="data/sports_2026.jsonl")
    ap.add_argument("--series-meta", default="data/sports_series.json")
    ap.add_argument("--out", default="results/sports_2026.md")
    ap.add_argument("--cash", type=float, default=5000.0)
    ap.add_argument("--risk", type=float, default=0.01)
    ap.add_argument("--title", default="Sports strategies on Kalshi")
    a = ap.parse_args()
    rows, seen = [], set()
    for path in sorted(glob.glob(a.data)):
        for r in load(path):
            if r["ticker"] not in seen and r["result"] in ("yes", "no"):
                seen.add(r["ticker"])
                rows.append(r)
    meta = json.load(open(a.series_meta)) if os.path.exists(a.series_meta) else {}
    annotate(rows, meta)
    by_ticker = {r["ticker"]: r for r in rows}
    cat = catalogue(rows)
    results = []
    for name, strat in cat.items():
        trades = [t for t in (strat(r) for r in rows) if t]
        if len(trades) < 30:
            continue
        s = stats(trades)
        acc = account(trades, a.cash, a.risk)
        ms = [d["pnl"] for d in acc["months"].values() if d["trades"]]
        acc["months_up"], acc["months_traded"] = sum(x > 0 for x in ms), len(ms)
        cut = sorted(t["ts"] for t in trades)[len(trades) * 2 // 3]
        early, late = stats([t for t in trades if t["ts"] < cut]), stats([t for t in trades if t["ts"] >= cut])
        acc["early"], acc["late"] = early.get("roi_pct", 0.0), late.get("roi_pct", 0.0)
        acc["verdict"] = ("WORKS" if s["t"] > 2 and s["n"] >= 150 and s["events"] >= 60 and acc["early"] > 0 and acc["late"] > 0
                          and acc["months_up"] * 3 >= acc["months_traded"] * 2 else
                          "loses" if s["t"] < -2 else "no edge")
        results.append((name, s, acc))
        print(f"{name:<48} n={s['n']:>6} roi={s['roi_pct']:+6.2f}% t={s['t']:+5.1f} end=${acc['end']:>9,.0f}", flush=True)
    results.sort(key=lambda x: -x[1]["t"])  # by evidence, not by final balance (which a few longshot hits can inflate)
    months_all = sorted({m for _, _, acc in results for m in acc["months"]})
    cm = Counter(datetime.fromtimestamp(r["close_ts"], timezone.utc).strftime("%Y-%m") for r in rows)
    L = [f"# {a.title}", "",
         f"{len(rows):,} real settled markets, {min(cm)} to {max(cm)}. Each strategy is its own account: "
         f"${a.cash:,.0f} to start, {a.risk * 100:.0f}% of the balance per trade, whole contracts, bought at the "
         "displayed ask plus Kalshi's taker fee, held to settlement unless the strategy says otherwise.", "",
         "Markets per month: " + ", ".join(f"{m} {cm[m]:,}" for m in sorted(cm)), "",
         "## Ranking", "",
         "| # | Bot (specialty and rule) | Trades available | Win rate | Return on stake | t | First 2/3 | Last 1/3 "
         "| Months up | Final balance | Verdict |",
         "|---|---|---|---|---|---|---|---|---|---|---|"]
    for i, (name, s, acc) in enumerate(results, 1):
        L.append(f"| {i} | {name} | {s['n']:,} | {s['win'] * 100:.1f}% | {s['roi_pct']:+.2f}% | {s['t']:+.1f} | "
                 f"{acc['early']:+.1f}% | {acc['late']:+.1f}% | {acc['months_up']}/{acc['months_traded']} | "
                 f"${acc['end']:,.0f} | {acc['verdict']} |")
    works = [r for r in results if r[2]["verdict"] == "WORKS"]
    L += ["", f"**{len(works)} of {len(results)} bots pass** (150+ trades over 60+ events, significant overall, profitable in both the first two "
          "thirds and the last third of their trades, and up in at least two months out of three). "
          f"With {len(results)} bots tested, about {len(results) * 0.023:.0f} would look significant by luck alone, "
          "which is why the split-period and monthly checks matter more than the final balance.", "",
          "## Month by month", ""]
    for name, s, acc in results:
        sp, ty, se, hold = describe(acc["taken"], by_ticker)
        avg_p = sum(t["price"] for t in acc["taken"]) / max(len(acc["taken"]), 1)
        L += [f"### {name}", "",
              f"- **Result:** ${acc['start']:,.0f} -> ${acc['end']:,.0f} ({(acc['end'] / acc['start'] - 1) * 100:+.1f}%), "
              f"worst drop from a peak ${acc['max_dd']:,.0f}",
              f"- **What it traded:** {len(acc['taken']):,} trades; sports: {sp}; market types: {ty}",
              f"- **Most traded:** {se}",
              f"- **How:** average cost {avg_p * 100:.0f}c per contract, typical wait {hold}", "",
              "| Month | Trades | Skipped (no cash) | Won | Staked | Profit | Balance |", "|---|---|---|---|---|---|---|"]
        bal = acc["start"]
        for m in months_all:
            d = acc["months"].get(m)
            if not d:
                L.append(f"| {m} | 0 | 0 | - | $0 | $0 | ${bal:,.0f} |")
                continue
            bal += d["pnl"]
            won = f"{d['wins'] * 100 // d['trades']}%" if d["trades"] else "-"
            L.append(f"| {m} | {d['trades']:,} | {d['skipped']:,} | {won} | ${d['staked']:,.0f} | {d['pnl']:+,.0f} | ${bal:,.0f} |")
        L.append("")
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    open(a.out, "w").write("\n".join(L) + "\n")
    print(f"\n{len(results)} strategies -> {a.out}")


if __name__ == "__main__":
    main()
