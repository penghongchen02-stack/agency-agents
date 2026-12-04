"""Same game, two exchanges: Kalshi versus Polymarket US.

    python -m kalshi_bot.crossvenue match     # find the same games on Polymarket US, download its minute prices
    python -m kalshi_bot.crossvenue test      # look for moments when both sides together cost under $1

If Kalshi sells "Team A wins" for 40c and Polymarket sells "Team B wins" for 55c, buying both
costs 95c and one of them must pay $1. That needs no prediction at all.

Prices: Kalshi 1-minute bid/ask (data/minute.jsonl); Polymarket US 1-minute display prices
(longPrice = ask of the first team, shortPrice = ask of the other team). Both taker fees are
charged. A gap only counts if the Kalshi quote is at most 10 minutes old.

Clock alignment matters. The two feeds label the same minute 60 seconds apart; compared
naively, every score change looks like a 10-40c free gap for one minute. --shift 60 lines
them up (it is the setting that minimises gaps, i.e. the honest one).
"""
from __future__ import annotations

import argparse
import bisect
import json
import re
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

import requests

GW = "https://gateway.polymarket.us"
LEAGUE = {"KXNBAGAME": "nba", "KXNHLGAME": "nhl", "KXNFLGAME": "nfl", "KXNCAAFGAME": "cfb",
          "KXNCAAMBGAME": "cbb", "KXNCAAWBGAME": "wcbb"}
MONTHS = {m: i + 1 for i, m in enumerate("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split())}
PM_FILE, HIST_FILE = "data/pm_markets.jsonl", "data/pm_history.jsonl"
K_FEE = 0.07
PM_FEE = 0.0695            # API taker coefficient; 70% is rebated until 31 Dec 2026


def get(path, **params):
    for attempt in range(8):
        try:
            r = requests.get(GW + path, params=params, timeout=60)
            if r.status_code == 200:
                return r.json()
            if r.status_code == 404:
                return None
        except requests.RequestException:
            pass
        time.sleep(1 + attempt)
    return None


def _ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def list_pm(start: str, end: str):
    """Every finished Polymarket US game-winner market between two dates."""
    out, day = [], datetime.fromisoformat(start).replace(tzinfo=timezone.utc)
    stop = datetime.fromisoformat(end).replace(tzinfo=timezone.utc)
    seen = set()
    while day < stop:
        nxt = day + timedelta(days=1)
        off = 0
        while True:
            d = get("/v1/events", limit=100, offset=off, closed="true",
                    startDateMin=day.strftime("%Y-%m-%dT%H:%M:%SZ"), startDateMax=nxt.strftime("%Y-%m-%dT%H:%M:%SZ"))
            evs = (d or {}).get("events") or []
            for e in evs:
                for m in e.get("markets") or []:
                    if m.get("sportsMarketTypeV2") != "SPORTS_MARKET_TYPE_MONEYLINE" or m["slug"] in seen:
                        continue
                    sides = m.get("marketSides") or []
                    if len(sides) != 2 or not m.get("gameStartTime"):
                        continue
                    lng = next((s for s in sides if s.get("long")), None)
                    sht = next((s for s in sides if not s.get("long")), None)
                    if not lng or not sht:
                        continue
                    seen.add(m["slug"])
                    out.append(dict(slug=m["slug"], league=e["slug"].split("-")[0], start=_ts(m["gameStartTime"]),
                                    long=(lng.get("team") or {}).get("abbreviation", "").upper(),
                                    short=(sht.get("team") or {}).get("abbreviation", "").upper(),
                                    long_won=str(lng.get("price")) in ("1", "1.0", "1.0000")))
            if len(evs) < 100:
                break
            off += 100
        print(f"  {day.date()}: {len(out)} game markets so far", flush=True)
        day = nxt
    with open(PM_FILE, "w") as fh:
        for m in out:
            fh.write(json.dumps(m) + "\n")
    return out


def kalshi_games(minute_path):
    for l in open(minute_path):
        r = json.loads(l)
        lg = LEAGUE.get(r["series"])
        m = re.match(r"-?(\d\d)([A-Z]{3})(\d\d)(\d{4})?([A-Z0-9]+)$", r["event_ticker"].split("-", 1)[1])
        if not lg or not m:
            continue
        yy, mon, dd, _hm, pair = m.groups()
        r["league"], r["pair"] = lg, pair
        r["date"] = datetime(2000 + int(yy), MONTHS[mon], int(dd), tzinfo=timezone.utc)
        r["team"] = r["ticker"].rsplit("-", 1)[-1]
        yield r


def match(minute_path, start, end):
    pm = list_pm(start, end)
    by_key = defaultdict(list)
    for m in pm:
        by_key[(m["league"], m["long"] + m["short"])].append(m)
        by_key[(m["league"], m["short"] + m["long"])].append(m)
    n = hit = 0
    with open(HIST_FILE, "w") as fh:
        for r in kalshi_games(minute_path):
            n += 1
            cands = [m for m in by_key.get((r["league"], r["pair"]), [])
                     if abs(m["start"] - r["date"].timestamp() - 43200) < 36 * 3600 and r["team"] in (m["long"], m["short"])]
            if len(cands) != 1:
                continue
            m = cands[0]
            h = get("/v1/price-history", symbol=m["slug"], fidelity=1,
                    **{"timestamp.startTimestamp": int(m["start"] - 20 * 3600), "timestamp.endTimestamp": int(m["start"] + 4 * 3600)})
            pts = [[p["timestamp"], p.get("longPrice"), p.get("shortPrice")] for p in (h or {}).get("history") or []]
            if not pts:
                continue
            hit += 1
            fh.write(json.dumps(dict(ticker=r["ticker"], slug=m["slug"], start=m["start"], long=m["long"], short=m["short"],
                                     long_won=m["long_won"], history=pts)) + "\n")
            if hit % 50 == 0:
                print(f"  matched {hit} of {n} Kalshi games", flush=True)
    print(f"done: matched {hit} of {n} Kalshi games in these leagues")


def fee(p, coef):
    return coef * p * (1 - p)


def test(minute_path, out, pm_coef, max_stale=600, shift=0):
    krows = {r["ticker"]: r for r in kalshi_games(minute_path)}
    L = ["# Kalshi vs Polymarket US: same game, two prices", ""]
    stats = Counter()
    found = []
    best_gaps = []
    for l in open(HIST_FILE):
        h = json.loads(l)
        r = krows.get(h["ticker"])
        if not r or not r["candles"]:
            continue
        k_yes = r["result"] == "yes"
        team_is_long = r["team"] == h["long"]
        if (k_yes == team_is_long) != h["long_won"]:
            stats["results disagree (skipped)"] += 1
            continue
        stats["games"] += 1
        stats[f"games {r['league']}"] += 1
        kt = [c[0] for c in r["candles"]]
        run = {1: 0, 2: 0}
        best = None
        game = dict(ticker=h["ticker"], slug=h["slug"], league=r["league"], minutes=0, pre=0, live=0, longest=0, best=0.0, first=None)
        for ts, lp, sp in h["history"]:
            if lp is None or sp is None or not (0 < lp < 1 and 0 < sp < 1) or ts >= r["close_ts"]:
                continue
            i = bisect.bisect_right(kt, ts + shift) - 1
            if i < 0 or ts + shift - kt[i] > max_stale:
                continue
            _t, bid, ask, _l, _v = r["candles"][i]
            if bid is None or ask is None or not (0 < bid < ask < 1):
                continue
            stats["minutes compared"] += 1
            pm_yes, pm_no = (lp, sp) if team_is_long else (sp, lp)     # ask for our team / against our team
            c1 = ask + fee(ask, K_FEE) + pm_no + fee(pm_no, pm_coef)            # Kalshi YES + Polymarket other team
            c2 = (1 - bid) + fee(1 - bid, K_FEE) + pm_yes + fee(pm_yes, pm_coef)  # Kalshi NO + Polymarket our team
            for which, c in ((1, c1), (2, c2)):
                gap = 1 - c
                if best is None or gap > best:
                    best = gap
                if gap > 0.002:
                    run[which] += 1
                    game["minutes"] += 1
                    game["pre" if ts < h["start"] else "live"] += 1
                    game["longest"] = max(game["longest"], run[which])
                    if gap > game["best"]:
                        game["best"] = gap
                    game["first"] = game["first"] or ts
                    stats["gap minutes"] += 1
                    stats["gap minutes before the game" if ts < h["start"] else "gap minutes during the game"] += 1
                else:
                    run[which] = 0
        if best is not None:
            best_gaps.append(best)
        if game["minutes"]:
            found.append(game)
    best_gaps.sort()
    med = best_gaps[len(best_gaps) // 2] if best_gaps else 0
    lasting = [g for g in found if g["longest"] >= 3]
    pre = [g for g in found if g["pre"] >= 3]
    L += [f"Polymarket taker fee coefficient used: {pm_coef:.4f}. Kalshi: {K_FEE}.", "",
          f"- Games found on both exchanges: {stats['games']:,} "
          f"({', '.join(k[6:] + ' ' + str(v) for k, v in sorted(stats.items()) if k.startswith('games '))})",
          f"- Minutes compared: {stats['minutes compared']:,}",
          f"- Minutes where both sides together cost under $1 after fees: {stats['gap minutes']:,} "
          f"({stats['gap minutes'] / max(stats['minutes compared'], 1) * 100:.2f}%) - "
          f"{stats['gap minutes before the game']:,} before the game, {stats['gap minutes during the game']:,} during it",
          f"- Games with at least one such minute: {len(found):,}; with a gap lasting 3+ minutes in a row: {len(lasting):,}; "
          f"with 3+ minutes before the game started: {len(pre):,}",
          f"- Typical best moment per game: {med * 100:+.1f}c (negative = buying both sides loses money)",
          f"- Results disagreeing between exchanges (skipped): {stats['results disagree (skipped)']}", ""]
    for line in L[2:]:
        print(line)
    if found:
        L += ["## Games with gaps", "", "| League | Kalshi market | Polymarket market | Gap minutes | Before game | During game | Longest run | Best gap |",
              "|---|---|---|---|---|---|---|---|"]
        for g in sorted(found, key=lambda g: -g["minutes"])[:60]:
            L.append(f"| {g['league']} | {g['ticker']} | {g['slug']} | {g['minutes']} | {g['pre']} | {g['live']} | {g['longest']} | {g['best']*100:.1f}c |")
    if out:
        open(out, "w").write("\n".join(L) + "\n")
        print("->", out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=("match", "test"))
    ap.add_argument("--minute", default="data/minute.jsonl")
    ap.add_argument("--start", default="2026-11-20")
    ap.add_argument("--end", default="2026-12-04")
    ap.add_argument("--pm-fee", type=float, default=PM_FEE * 0.3, help="Polymarket taker coefficient after rebate")
    ap.add_argument("--out", default="results/kalshi_vs_polymarket.md")
    ap.add_argument("--shift", type=int, default=60, help="seconds to add to Polymarket timestamps before reading the Kalshi quote")
    a = ap.parse_args()
    if a.cmd == "match":
        match(a.minute, a.start, a.end)
    else:
        test(a.minute, a.out, a.pm_fee, shift=a.shift)


if __name__ == "__main__":
    main()
