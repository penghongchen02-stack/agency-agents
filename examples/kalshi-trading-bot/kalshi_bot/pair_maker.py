"""RandomGameBet's method on Kalshi: rest buy orders on EVERY side of a game, a few cents
under the market, and collect complete sets for less than $1.

    python -m kalshi_bot.pair_maker

He never hits an order and never sells. He bids for both teams below the going price; when
both bids fill he owns a pair that pays $1 and cost him about 97c. His risk is the leftover:
bids that filled on one team only, usually the team that then lost.

Replay on Kalshi's real trade tape:
  - in each market of a game we rest one bid `d` cents under that market's mid (never above
    the best bid). The mid we use is one second old, so the bot is not faster than a real one;
  - the bid fills when a real taker sells at our price (front of queue) or through it (back);
  - one contract per market per minute; a side stops bidding once it is `CAP` contracts
    ahead of the thinnest side of the game;
  - maker fee paid where the series charges one; everything is held to settlement.

The bot searches by itself: for every sport it tries each `d` on half the games, keeps the
best, and that one setting is then scored on the other half. Only the second half counts.
"""
from __future__ import annotations

import bisect
import json
import math
import os
import zlib
from collections import defaultdict
from multiprocessing import Pool

from .fees import MAKER_RATE
from .mm import maker_fee

CAP = 5
DS = (0.0, 0.01, 0.02, 0.03, 0.05)
LAGS = (0.0, 1.0)
ESPORT = {"KXCS2": "Esports: Counter-Strike", "KXLOL": "Esports: League of Legends", "KXDOTA2": "Esports: Dota 2", "KXVALORANT": "Esports: Valorant",
          "KXEBASKETBALL": "eBasketball (video game)", "KXESOCCER": "eSoccer (video game)"}
EVENTS = {}


def load():
    tag, rate = {}, {}
    for l in open("data/sports_2026_list.jsonl"):
        m = json.loads(l)
        s = m["series"]
        if s not in tag:
            tag[s] = (m.get("tags") or ["Other"])[0]
            rate[s] = MAKER_RATE * float(m.get("fee_multiplier") or 1) if "maker" in (m.get("fee_type") or "") else 0.0
    meta = {}
    for p in ("data/minute.jsonl", "data/sib_meta.jsonl"):
        for l in open(p):
            r = json.loads(l)
            if r.get("ticker"):
                meta[r["ticker"]] = dict(event=r["event_ticker"], series=r["series"], result=r["result"], close_ts=r["close_ts"])
    for l in open("data/es_kalshi.jsonl"):
        for k in json.loads(l)["kalshi"]:
            meta[k["ticker"]] = dict(event=k["event"], series=k["series"], result=k["result"], close_ts=k["close_ts"])
    tape = {}
    for p in ("data/trades.jsonl", "data/trades_sib.jsonl", "data/es_trades.jsonl", "data/cs2_trades.jsonl"):
        if not os.path.exists(p):
            continue
        for l in open(p):
            try:
                t = json.loads(l)
            except json.JSONDecodeError:
                continue
            if t["ticker"] in meta and len(t["trades"]) >= 20 and not t.get("truncated"):
                tape[t["ticker"]] = t["trades"]
    by = defaultdict(list)
    for tk in tape:
        by[meta[tk]["event"]].append(tk)
    n_all = defaultdict(int)
    for tk, m in meta.items():
        n_all[m["event"]] += 1
    for e, tks in by.items():
        s = meta[tks[0]]["series"]
        yes = sum(meta[t]["result"] == "yes" for t in tks)
        if len(tks) < 2 or yes != 1 or len(tks) != n_all[e]:          # need every side of the game, exactly one winner
            continue
        sport = next((v for k, v in ESPORT.items() if s.startswith(k)), tag.get(s, "Other"))
        if sport.startswith("Esports"):
            sport += " (single map)" if s.endswith("MAP") else " (whole match)"
        EVENTS[e] = dict(sport=sport, series=s, rate=rate.get(s, 0.0), mk=[(meta[t]["result"] == "yes", meta[t]["close_ts"], tape[t]) for t in tks])


def one(e):
    ev = EVENTS[e]
    n = len(ev["mk"])
    qs, qts, merged = [], [], []
    for i, (_w, close, tr) in enumerate(ev["mk"]):
        q, tb, ta = [], None, None
        for ts, price, _c, ty in tr:
            if ty:
                ta = price
            else:
                tb = price
            if tb is not None and ta is not None:
                q.append((ts, min(tb, ta), max(tb, ta)))
            if ts < close - 60:
                merged.append((ts, i, price, ty))
        qs.append(q); qts.append([x[0] for x in q])
    merged.sort()
    win = next(i for i, m in enumerate(ev["mk"]) if m[0])
    out = {}
    for lag in LAGS:
        ptr = [bisect.bisect_right(qts[i], ts - lag) - 1 for ts, i, _p, _y in merged]
        for side in ("buy", "sell"):
            want = 0 if side == "buy" else 1
            for d in DS:
                for strict in (False, True):
                    pos, cash, fills, last = [0] * n, 0.0, 0, [-1] * n
                    for (ts, i, price, ty), j in zip(merged, ptr):
                        if ty != want or j < 0 or ts - qts[i][j] > 600:
                            continue
                        _t, bid, ask = qs[i][j]
                        mid = (bid + ask) / 2
                        if side == "buy":
                            my = min(bid, math.floor((mid - d) * 100 + 1e-6) / 100)
                            hit = (price < my - 1e-9) if strict else (price <= my + 1e-9)
                        else:
                            my = max(ask, math.ceil((mid + d) * 100 - 1e-6) / 100)
                            hit = (price > my + 1e-9) if strict else (price >= my - 1e-9)
                        if not hit or not 0.05 <= my <= 0.97:
                            continue
                        minute = int(ts // 60)
                        if minute == last[i] or pos[i] - min(pos) >= CAP:
                            continue
                        last[i] = minute; pos[i] += 1; fills += 1
                        f = maker_fee(my, ev["rate"])
                        cash += (my + f) if side == "buy" else (1 - my + f)      # money put up: price of YES, or of NO
                    sets = min(pos)
                    payout = pos[win] if side == "buy" else sum(pos) - pos[win]   # NO pays on every side that lost
                    out[(side, lag, d, strict)] = (payout - cash, fills, cash, sets, sum(pos) - n * sets)
    return e, out


def tstat(xs):
    n = len(xs)
    if n < 2:
        return 0.0
    mu = sum(xs) / n
    sd = math.sqrt(sum((x - mu) ** 2 for x in xs) / (n - 1))
    return mu / (sd / math.sqrt(n)) if sd else 0.0


def agg(res, evs, key):
    v = [res[e][key] for e in evs]
    pnl = [x[0] for x in v]
    fills = sum(x[1] for x in v); cost = sum(x[2] for x in v)
    return dict(n=len(v), pnl=sum(pnl), fills=fills, ret=sum(pnl) / cost * 100 if cost else 0.0, per=sum(pnl) / fills * 100 if fills else 0.0,
                t=tstat(pnl), win=sum(p > 0 for p in pnl) / max(len(v), 1) * 100, sets=sum(x[3] for x in v), left=sum(x[4] for x in v))


def main():
    load()
    print(f"{len(EVENTS):,} complete games", flush=True)
    with Pool(4) as p:
        res = dict(p.imap_unordered(one, list(EVENTS), chunksize=20))
    groups = defaultdict(list)
    for e, ev in EVENTS.items():
        groups[ev["sport"]].append(e)
        groups["ALL SPORTS"].append(e)
    L = ["# RandomGameBet's method on Kalshi, sport by sport", "",
         f"{len(EVENTS):,} complete Kalshi games with every trade (sports: 21 Nov - 2 Dec; esports: 5 Oct - 4 Dec).", "",
         "Two versions. BUY: rest bids for every team (his exact method). SELL: rest offers against every team (the mirror: on Kalshi that is buying NO on every team; "
         "the set pays $1 for a two-way game). The bot picks version, distance and nothing else on half the games (tune); the table shows that pick on the other half (CHECK), "
         "with our quote one second old.", "",
         "Front = first in line at our price. Back = last in line. Real life is in between. **WORKS = reliable profit (t > 2) on the check half even at the back of the line.**", "",
         "| Sport | Games (check) | Bot's pick | Queue | Fills | Profit per fill | Return on money put up | Total | Games profitable | t | Complete sets / leftovers | Verdict |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    board = []
    LAG = 1.0
    for sport, evs in groups.items():
        evs = sorted(evs, key=lambda e: zlib.crc32(e.encode()))
        tune, check = evs[::2], evs[1::2]
        if len(check) < 15:
            continue
        side, d = max(((sd, d) for sd in ("buy", "sell") for d in DS),
                      key=lambda k: agg(res, tune, (k[0], LAG, k[1], False))["t"] + agg(res, tune, (k[0], LAG, k[1], True))["t"])
        tf, tb = agg(res, tune, (side, LAG, d, False)), agg(res, tune, (side, LAG, d, True))
        cf, cb = agg(res, check, (side, LAG, d, False)), agg(res, check, (side, LAG, d, True))
        if cb["t"] > 2 and cf["t"] > 2 and tb["t"] > 0:
            verdict = "WORKS"
        elif cf["t"] > 2 and tf["t"] > 0:
            verdict = "only if first in line"
        elif cf["t"] < -2:
            verdict = "loses"
        else:
            verdict = "no edge"
        board.append((-(cf["t"] + cb["t"]), sport, side, d, cf, cb, tf, tb, verdict))
    for _s, sport, side, d, cf, cb, tf, tb, verdict in sorted(board):
        for qn, c in (("front", cf), ("back", cb)):
            L.append(f"| {sport} | {c['n']} | {side.upper()} {d*100:.0f}c away | {qn} | {c['fills']:,} | {c['per']:+.2f}c | {c['ret']:+.2f}% | ${c['pnl']:,.2f} | "
                     f"{c['win']:.0f}% | {c['t']:+.1f} | {c['sets']:,} / {c['left']:,} | {verdict if qn == 'front' else ''} |")
        print(f"{sport:<42} {side:<4} d={d*100:.0f}c tune t f/b {tf['t']:+.1f}/{tb['t']:+.1f} | check n={cf['n']:>4} front {cf['per']:+.2f}c t={cf['t']:+.1f} "
              f"back {cb['per']:+.2f}c t={cb['t']:+.1f} fills {cf['fills']}/{cb['fills']} {verdict}", flush=True)
    L += ["", "## Every setting, all games together (no picking)", "",
          "Instant = our quote already equals the price of the trade that fills us. No bot can do that; it is what the average real maker got, an upper limit. "
          "There is no back-of-line fill in that case by construction.", "", "| Version | Quote age | Distance | Queue | Fills | Profit per fill | Return | Total | t |", "|---|---|---|---|---|---|---|---|---|"]
    for side in ("buy", "sell"):
        for lag in LAGS:
            for d in DS:
                for strict in (False, True):
                    a = agg(res, list(EVENTS), (side, lag, d, strict))
                    L.append(f"| {side.upper()} | {'instant (upper limit)' if lag == 0 else f'{lag:.0f}s old'} | {d*100:.0f}c | {'back' if strict else 'front'} | {a['fills']:,} | {a['per']:+.2f}c | {a['ret']:+.2f}% | ${a['pnl']:,.2f} | {a['t']:+.1f} |")
    open("results/kalshi_pair_maker.md", "w").write("\n".join(L) + "\n")
    json.dump({e: {"|".join(map(str, k)): v for k, v in r.items()} for e, r in res.items()}, open("data/pair_maker_res.json", "w"))


if __name__ == "__main__":
    main()
