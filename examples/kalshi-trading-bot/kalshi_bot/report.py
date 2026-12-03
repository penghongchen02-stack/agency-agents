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
        r["mtype"] = market_type(r["series"], r.get("series_title") or m.get("title") or "")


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


def catalogue(rows):
    cat = {}
    for side in ("yes", "no"):
        for lo, hi in BANDS:
            cat[f"Buy {side.upper()} priced {int(lo * 100)}-{int(hi * 100)}c"] = pick(side, lo, hi)
    cat["Buy YES on everything"] = pick("yes", 0.02, 0.99)
    cat["Buy NO on everything"] = pick("no", 0.02, 0.99)
    cat["Buy the favorite (any price)"] = pick("favorite", 0.50, 0.99)
    cat["Buy the underdog (any price)"] = pick("underdog", 0.02, 0.50)
    sports = [s for s, _ in Counter(r["sport"] for r in rows).most_common(9)]
    for sp in sports:
        w = (lambda r, sp=sp: r["sport"] == sp)
        cat[f"{sp}: favorite 65-99c"] = pick("favorite", 0.65, 0.99, w)
        cat[f"{sp}: underdog 3-35c"] = pick("underdog", 0.03, 0.35, w)
        cat[f"{sp}: close games 35-65c, buy NO"] = pick("no", 0.35, 0.65, w)
        cat[f"{sp}: close games 35-65c, buy YES"] = pick("yes", 0.35, 0.65, w)
        cat[f"{sp}: heavy favorite 90-99c"] = pick("favorite", 0.90, 0.99, w)
    for mt in ("Game winner", "Spread", "Total", "Props / other", "Futures"):
        w = (lambda r, mt=mt: r["mtype"] == mt)
        cat[f"{mt}: buy NO"] = pick("no", 0.02, 0.99, w)
        cat[f"{mt}: buy YES"] = pick("yes", 0.02, 0.99, w)
        cat[f"{mt}: favorite 65-99c"] = pick("favorite", 0.65, 0.99, w)
        cat[f"{mt}: underdog 3-35c"] = pick("underdog", 0.03, 0.35, w)
    for label, hrs in (("under 2h to go", (0, 2)), ("2-24h to go", (2, 24)), ("over 24h to go", (24, 1e9))):
        cat[f"Favorite 85-99c, {label}"] = pick("favorite", 0.85, 0.99, hours=hrs)
        cat[f"Underdog 3-35c, {label}"] = pick("underdog", 0.03, 0.35, hours=hrs)
    for name, strat in STRATEGIES.items():
        cat[f"Lab: {name}"] = strat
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
        results.append((name, s, acc))
        print(f"{name:<48} n={s['n']:>6} roi={s['roi_pct']:+6.2f}% t={s['t']:+5.1f} end=${acc['end']:>9,.0f}", flush=True)
    results.sort(key=lambda x: -x[2]["end"])
    months_all = sorted({m for _, _, acc in results for m in acc["months"]})
    cm = Counter(datetime.fromtimestamp(r["close_ts"], timezone.utc).strftime("%Y-%m") for r in rows)
    L = [f"# {a.title}", "",
         f"{len(rows):,} real settled markets, {min(cm)} to {max(cm)}. Each strategy is its own account: "
         f"${a.cash:,.0f} to start, {a.risk * 100:.0f}% of the balance per trade, whole contracts, bought at the "
         "displayed ask plus Kalshi's taker fee, held to settlement unless the strategy says otherwise.", "",
         "Markets per month: " + ", ".join(f"{m} {cm[m]:,}" for m in sorted(cm)), "",
         "## Ranking", "",
         "| # | Strategy | Trades available | Win rate | Per contract | Return on stake | t | Final balance |",
         "|---|---|---|---|---|---|---|---|"]
    for i, (name, s, acc) in enumerate(results, 1):
        L.append(f"| {i} | {name} | {s['n']:,} | {s['win'] * 100:.1f}% | {s['pnl_c']:+.2f}c | {s['roi_pct']:+.2f}% | "
                 f"{s['t']:+.1f} | ${acc['end']:,.0f} |")
    L += ["", "`t` above +2 with a profit in most months would suggest a real edge; between -2 and +2 is noise.", "",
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
