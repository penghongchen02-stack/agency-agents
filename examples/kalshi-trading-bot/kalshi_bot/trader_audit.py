"""Check the Polymarket traders written up at polyresearchrobotics.com against Polymarket's own records.

    python -m kalshi_bot.trader_audit

For each trader report we take the wallet address, the dates the report covered and the
profit it claimed (data/prr_wallets.json), then ask Polymarket's public data API for that
wallet's daily profit history. Three questions:

  1. Did the wallet really make what the report says, in the report's dates?
  2. What happened AFTER the report's dates? That is the real test: the report could not
     have been tuned to it.
  3. How big is the profit next to the money traded?

Profit is Polymarket's "economic PnL": realised profit plus the current value of open positions.
"""
from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone

import requests

API = "https://data-api.polymarket.com/v2"


def get(path, **params):
    for attempt in range(8):
        try:
            r = requests.get(API + path, params=params, timeout=60)
            if r.status_code == 200:
                return r.json().get("data")
            if r.status_code in (429, 503):
                time.sleep(float(r.headers.get("Retry-After", 2 + attempt)))
                continue
            return None
        except requests.RequestException:
            time.sleep(2 + attempt)
    return None


def money(s):
    if not s:
        return None
    m = re.match(r"([+\-−])?\$([\d,.]+)([KM])?", s)
    if not m:
        return None
    v = float(m.group(2).replace(",", "")) * {"K": 1e3, "M": 1e6, None: 1}[m.group(3)]
    return -v if m.group(1) in ("-", "−") else v


def window(s):
    d = re.findall(r"\d{4}-\d{2}-\d{2}", s or "")
    if len(d) < 2:
        return None
    return tuple(datetime.fromisoformat(x).replace(tzinfo=timezone.utc).timestamp() for x in d[:2])


def at(points, ts):
    """Cumulative profit at the last point on or before ts (0 before the first point)."""
    v = 0.0
    for p in points:
        if p["timestamp"] > ts:
            break
        v = p.get("economic_pnl") if p.get("economic_pnl") is not None else v
    return v


def main():
    wallets = json.load(open("data/prr_wallets.json"))
    seen, rows = set(), []
    for name, w in sorted(wallets.items()):
        if not w["addrs"] or w["addrs"][0] in seen:
            continue
        addr = w["addrs"][0]
        seen.add(addr)
        win = window(w.get("window"))
        series = get("/user-pnl", user=addr, interval="all", fidelity="1d") or {}
        pts = sorted(series.get("points") or [], key=lambda p: p["timestamp"])
        board = get("/leaderboard", user=addr, time_period="all") or {}
        if not pts:
            print(f"{name}: no history")
            continue
        last = pts[-1]
        total = last.get("economic_pnl") or 0.0
        row = dict(name=name, addr=addr, claimed=money(w.get("pnl")), total=total, volume=board.get("volume") or 0.0,
                   user=board.get("user_name") or name, in_window=None, after=None, days_after=None, weeks=None, dd=None)
        if win:
            a, b = win
            b += 86400
            row["in_window"] = at(pts, b) - at(pts, a)
            row["after"] = total - at(pts, b)
            row["days_after"] = (last["timestamp"] - b) / 86400
            wk, up, t = 0, 0, b
            while t + 7 * 86400 <= last["timestamp"]:
                d = at(pts, t + 7 * 86400) - at(pts, t)
                if abs(d) > 1:
                    wk += 1
                    up += d > 0
                t += 7 * 86400
            row["weeks"] = (up, wk)
            peak, dd = at(pts, b), 0.0
            for p in pts:
                if p["timestamp"] > b and p.get("economic_pnl") is not None:
                    peak = max(peak, p["economic_pnl"])
                    dd = max(dd, peak - p["economic_pnl"])
            row["dd"] = dd
        rows.append(row)
        print(f"{name:<24} claimed={row['claimed']} window={row['in_window']} after={row['after']} total={total:,.0f} vol={row['volume']:,.0f}", flush=True)
        time.sleep(0.3)
    f = lambda v: "-" if v is None else f"{'+' if v >= 0 else '-'}${abs(v):,.0f}"
    L = ["# Audit of the Polymarket trader reports", "",
         "Source of truth: Polymarket's public data API (profit history of each wallet), read on "
         + datetime.now(timezone.utc).strftime("%Y-%m-%d") + ". Reports: polyresearchrobotics.com/reports.", "",
         "| Trader | Report claimed | Polymarket says, same dates | After the report | Days since | Weeks up since | Worst drop since | All-time profit | All-time volume | Profit per $100 traded |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for r in sorted(rows, key=lambda r: -(r["after"] if r["after"] is not None else -1e18)):
        wk = f"{r['weeks'][0]}/{r['weeks'][1]}" if r["weeks"] else "-"
        per = f"{r['total'] / r['volume'] * 100:+.2f}" if r["volume"] else "-"
        days = f"{r['days_after']:.0f}" if r["days_after"] is not None else "-"
        L.append(f"| {r['user']} | {f(r['claimed'])} | {f(r['in_window'])} | {f(r['after'])} | {days} | {wk} | {f(-r['dd']) if r['dd'] else '-'} | "
                 f"{f(r['total'])} | ${r['volume']:,.0f} | {per} |")
    w = [r for r in rows if r["after"] is not None]
    kept = sum(r["after"] > 0 for r in w)
    match = [r for r in w if r["claimed"] and r["in_window"] is not None]
    close = sum(abs(r["in_window"] - r["claimed"]) <= max(0.25 * abs(r["claimed"]), 2000) for r in match)
    L += ["", f"- Traders checked: {len(rows)} wallets.",
          f"- Report profit matches Polymarket's record within 25%: {close} of {len(match)}.",
          f"- Still made money after their report ended: {kept} of {len(w)}.",
          f"- Combined profit after the reports: {f(sum(r['after'] for r in w))}; median trader: "
          f"{f(sorted(r['after'] for r in w)[len(w)//2])}.",
          f"- Profitable all-time: {sum(r['total'] > 0 for r in rows)} of {len(rows)}."]
    open("results/trader_audit.md", "w").write("\n".join(L) + "\n")
    print("\n".join(L[-5:]))
    json.dump(rows, open("data/trader_audit.json", "w"))


if __name__ == "__main__":
    main()
