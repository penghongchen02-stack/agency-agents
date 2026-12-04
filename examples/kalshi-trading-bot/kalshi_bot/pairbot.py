"""Rebuild the "buy both sides for under $1" maker bot and replay it on the real tape.

    python -m kalshi_bot.pairbot fetch --trader x-MoneyForWhiskas --markets 800
    python -m kalshi_bot.pairbot study --trader x-MoneyForWhiskas     # where does the real bot quote?
    python -m kalshi_bot.pairbot replay --trader x-MoneyForWhiskas    # run our copy, compare with the real one

Markets: Polymarket "Bitcoin Up or Down" 5-minute markets. One of Up/Down pays $1.
The tape is every taker fill in the market (who hit what, at what price, second by second).
"""
from __future__ import annotations

import argparse
import json
import math
import os
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

from .trader_lab import load, walk, get

TAPES = "data/tapes"


def one(args):
    slug, cond = args
    path = f"{TAPES}/{slug}.json"
    if os.path.exists(path):
        return
    rows = walk("/trades", 60000, condition=cond, limit=1000, taker_only="true")
    res = (get("/resolutions", condition=cond) or {}).get("data") or [{}]
    pay = res[0].get("payouts") or []
    win = 0 if pay and pay[0] > 0 else 1 if pay else None
    tape = sorted([[r["timestamp"], r["outcome_index"], 1 if r["side"] == "BUY" else 0, r["size"], r["price"]] for r in rows])
    json.dump(dict(slug=slug, cond=cond, winner=win, tape=tape), open(path, "w"))


def fetch(trader, n):
    os.makedirs(TAPES, exist_ok=True)
    conds = {}
    for t in load(trader):
        if t["slug"].startswith("btc-updown-5m-"):
            conds[t["slug"]] = t["condition_id"]
    todo = sorted(conds.items(), key=lambda kv: -int(kv[0].split("-")[-1]))[:n]
    with ThreadPoolExecutor(3) as ex:
        for i, _ in enumerate(ex.map(one, todo)):
            if i % 50 == 0:
                print(f"  {i}/{len(todo)}", flush=True)
    print("done")


def tapes():
    for f in sorted(os.listdir(TAPES)):
        d = json.load(open(f"{TAPES}/{f}"))
        if d["winner"] is not None and d["tape"]:
            d["start"] = int(d["slug"].split("-")[-1])
            yield d


def fair_series(tape):
    """Up price implied by each print (a Down print at q implies Up at 1-q); returns [(ts, up_price, size)]."""
    return [(ts, p if o == 0 else 1 - p, s) for ts, o, _b, s, p in tape]


def reduce(tape):
    """-> [(ts, u, lift, size)]: u = price in Up terms; lift=1 when the taker bought Up-ness
    (BUY Up or SELL Down: this hits resting Down bids), 0 when the taker sold Up-ness (hits Up bids)."""
    out = []
    for ts, o, b, s, p in tape:
        u = p if o == 0 else 1 - p
        lift = 1 if (o == 0) == (b == 1) else 0
        out.append((ts, u, lift, s))
    return out


def mids(red):
    """Per-second mid from the last lift print (ask side) and last hit print (bid side) seen so far."""
    out, ask, bid = {}, None, None
    for ts, u, lift, _s in red:
        if lift:
            ask = u
        else:
            bid = u
        if ask is not None and bid is not None:
            out[ts] = (min(bid, ask), max(bid, ask))
    return out


def mid_before(m, ts, back=30):
    for t in range(ts - 1, ts - back, -1):
        if t in m:
            return m[t]
    return None


_BTC = None


def btc():
    global _BTC
    if _BTC is None:
        _BTC = {int(k): v for k, v in json.load(open("data/btc_1s.json")).items()}
    return _BTC


def spot(ts):
    b = btc()
    for t in range(ts, ts - 5, -1):
        if t in b:
            return b[t]
    return None


def sigma(ts, window=900):
    """Per-second volatility of log returns over the previous 15 minutes."""
    b = btc()
    xs = [b[t] for t in range(ts - window, ts, 5) if t in b]
    if len(xs) < 50:
        return None
    r = [math.log(xs[i + 1] / xs[i]) for i in range(len(xs) - 1)]
    return math.sqrt(sum(x * x for x in r) / len(r) / 5)


def fair_up(start, ts, sig, lag=1):
    """Chance that Bitcoin ends the 5-minute window at or above where it started, seen `lag` seconds ago."""
    s0, st = spot(start), spot(ts - lag)
    left = start + 300 - (ts - lag)
    if not s0 or not st or not sig or left <= 0:
        return None
    z = math.log(st / s0) / (sig * math.sqrt(left))
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def study_fair(trader):
    """Does the real bot buy below the Bitcoin-implied fair price? Does the market lag Bitcoin?"""
    mine = defaultdict(list)
    for t in load(trader):
        if not t["taker"] and t["side"] == "BUY":
            mine[t["slug"]].append(t)
    their, tape_all, calib = [], [], defaultdict(lambda: [0, 0])
    for d in tapes():
        sig = sigma(d["start"])
        if not sig:
            continue
        for sec in (60, 150, 240):
            f = fair_up(d["start"], d["start"] + sec, sig)
            if f is not None:
                c = calib[min(int(f * 5), 4)]
                c[0] += 1; c[1] += d["winner"] == 0
        for t in mine.get(d["slug"], []):
            f = fair_up(d["start"], t["timestamp"], sig)
            if f is None:
                continue
            fs = f if t["outcome_index"] == 0 else 1 - f
            their.append((fs - t["price"], t["size"]))
        for ts, u, lift, size in reduce(d["tape"])[::7]:
            f = fair_up(d["start"], ts, sig)
            if f is not None and 20 <= ts - d["start"] <= 260:
                # a maker resting on the other side of this print bought Up at u (if not lift) or Down at 1-u
                tape_all.append(((f - u) if not lift else (u - f), size))
    w = lambda v: sum(x * s for x, s in v) / sum(s for _, s in v) * 100
    L = ["## Is the secret the live Bitcoin price?", "",
         "Fair price = chance Bitcoin finishes the window above its start, from the Binance price one second earlier.", "",
         "- Fair-price check against real outcomes (fair said -> Up actually won): "
         + ", ".join(f"{k*20}-{k*20+20}% -> {v[1]/v[0]*100:.0f}%" for k, v in sorted(calib.items()) if v[0]),
         f"- The real bot's fills: bought {w(their):+.2f}c below fair on average ({len(their):,} fills); "
         f"{sum(x > 0 for x, _ in their)/len(their)*100:.0f}% of fills were below fair",
         f"- A resting order hit by an average print in these markets: {w(tape_all):+.2f}c versus fair"]
    print("\n".join(L))
    return L


def simulate_fair(d, m, cap, lot, t0, t1, lo, hi, strict, lag=1):
    """Copy 2: rest an Up bid at fair-m and a Down bid at (1-fair)-m, fair from Bitcoin `lag` seconds ago."""
    sig = sigma(d["start"])
    up = dn = cost_up = cost_dn = 0.0
    fills = []
    cur, quote, used = None, None, [0.0, 0.0]
    for ts, u, lift, size in reduce(d["tape"]):
        sec = ts - d["start"]
        if sec < t0 or sec > t1 or not sig:
            continue
        if ts != cur:
            cur, used = ts, [0.0, 0.0]
            f = fair_up(d["start"], ts, sig, lag)
            quote = (round(f - m, 2), round(1 - f - m, 2)) if f is not None and lo <= f <= hi else None
        if not quote:
            continue
        ub, db = quote
        if not lift and up - dn < cap and used[0] < lot and ub > 0.01:
            if (u < ub - 1e-9) if strict else (u <= ub + 1e-9):
                f_ = min(size, lot - used[0])
                up += f_; cost_up += f_ * ub; used[0] += f_
                fills.append((ts, 0, ub, f_))
        elif lift and dn - up < cap and used[1] < lot and db > 0.01:
            if (1 - u < db - 1e-9) if strict else (1 - u <= db + 1e-9):
                f_ = min(size, lot - used[1])
                dn += f_; cost_dn += f_ * db; used[1] += f_
                fills.append((ts, 1, db, f_))
    pay = up if d["winner"] == 0 else dn
    pairs = min(up, dn)
    locked = pairs * (1 - (cost_up / up + cost_dn / dn)) if pairs > 0 else 0.0
    return dict(cost=cost_up + cost_dn, pnl=pay - cost_up - cost_dn, fills=fills, pairs=pairs, locked=locked)


def simulate_guard(d, h, m, cap, lot, t0, t1, lo, hi, strict, lag=1):
    """Copy 3: sit h under the market like copy 1, but never bid above the Bitcoin fair price minus m.
    When Bitcoin moves, the fair price moves first and the bid is pulled before the market catches up."""
    sig = sigma(d["start"])
    red = reduce(d["tape"])
    mm = mids(red)
    up = dn = cost_up = cost_dn = 0.0
    fills = []
    cur, quote, used = None, None, [0.0, 0.0]
    for ts, u, lift, size in red:
        sec = ts - d["start"]
        if sec < t0 or sec > t1 or not sig:
            continue
        if ts != cur:
            cur, used = ts, [0.0, 0.0]
            q = mid_before(mm, ts, back=10)
            f = fair_up(d["start"], ts, sig, lag)
            quote = None
            if q and f is not None and q[1] - q[0] <= 0.06:
                mid = (q[0] + q[1]) / 2
                if lo <= mid <= hi:
                    quote = (round(min(mid - h, f - m), 2), round(min(1 - mid - h, 1 - f - m), 2))
        if not quote:
            continue
        ub, db = quote
        if not lift and up - dn < cap and used[0] < lot and ub > 0.01:
            if (u < ub - 1e-9) if strict else (u <= ub + 1e-9):
                f_ = min(size, lot - used[0])
                up += f_; cost_up += f_ * ub; used[0] += f_
                fills.append((ts, 0, ub, f_))
        elif lift and dn - up < cap and used[1] < lot and db > 0.01:
            if (1 - u < db - 1e-9) if strict else (1 - u <= db + 1e-9):
                f_ = min(size, lot - used[1])
                dn += f_; cost_dn += f_ * db; used[1] += f_
                fills.append((ts, 1, db, f_))
    pay = up if d["winner"] == 0 else dn
    pairs = min(up, dn)
    locked = pairs * (1 - (cost_up / up + cost_dn / dn)) if pairs > 0 else 0.0
    return dict(cost=cost_up + cost_dn, pnl=pay - cost_up - cost_dn, fills=fills, pairs=pairs, locked=locked)


def study(trader):
    """Where do the real bot's resting orders sit relative to the market, and what happens next?"""
    mine = defaultdict(list)
    for t in load(trader):
        if not t["taker"] and t["side"] == "BUY":
            mine[t["slug"]].append(t)
    edge, n, win_edge = defaultdict(list), 0, []
    by_sec = defaultdict(list)
    for d in tapes():
        red = reduce(d["tape"])
        m = mids(red)
        for t in mine.get(d["slug"], []):
            q = mid_before(m, t["timestamp"])
            if not q:
                continue
            mid = (q[0] + q[1]) / 2
            mid_side = mid if t["outcome_index"] == 0 else 1 - mid       # market value of what they bought, just before
            disc = mid_side - t["price"]                                   # how far under the market they bought
            pay = 1.0 if d["winner"] == t["outcome_index"] else 0.0
            after = mid_before(m, t["timestamp"] + 31, back=31)
            later = None
            if after:
                am = (after[0] + after[1]) / 2
                later = (am if t["outcome_index"] == 0 else 1 - am) - t["price"]
            n += 1
            edge["discount to market just before fill"].append((disc, t["size"]))
            edge["profit at settlement per share"].append((pay - t["price"], t["size"]))
            if later is not None:
                edge["value 30s later minus price paid"].append((later, t["size"]))
            by_sec[min((t["timestamp"] - d["start"]) // 60, 4)].append((pay - t["price"], t["size"]))
    L = [f"## {trader}: where its resting orders sit ({n:,} fills matched to the tape)", ""]
    for k, v in edge.items():
        w = sum(s for _, s in v)
        L.append(f"- {k}: {sum(x * s for x, s in v) / w * 100:+.2f}c per share")
    L.append("- profit per share by minute of the 5-minute window: " + ", ".join(
        f"min {int(k)+1}: {sum(x*s for x, s in v)/sum(s for _, s in v)*100:+.1f}c" for k, v in sorted(by_sec.items())))
    print("\n".join(L))
    return L


def simulate(d, h, cap, lot, t0, t1, lo, hi, strict, their=None):
    """Our copy: each second rest an Up bid at mid-h and a Down bid at (1-mid)-h, using the mid from
    earlier seconds only. A print fills us when it reaches our price. Returns dict of results."""
    red = reduce(d["tape"])
    m = mids(red)
    up = dn = 0.0
    cost_up = cost_dn = 0.0
    fills = []
    cur, quote, used = None, None, [0.0, 0.0]
    for ts, u, lift, size in red:
        sec = ts - d["start"]
        if sec < t0 or sec > t1:
            continue
        if ts != cur:
            cur, used = ts, [0.0, 0.0]
            q = mid_before(m, ts, back=10)
            quote = None
            if q and q[1] - q[0] <= 0.06:
                mid = (q[0] + q[1]) / 2
                if lo <= mid <= hi:
                    quote = (round(mid - h, 2), round(1 - mid - h, 2))        # Up bid, Down bid
        if not quote:
            continue
        ub, db = quote
        if not lift and up - dn < cap and used[0] < lot and ub > 0.01:            # taker sold Up-ness at u
            if (u < ub - 1e-9) if strict else (u <= ub + 1e-9):
                f = min(size, lot - used[0])
                up += f; cost_up += f * ub; used[0] += f
                fills.append((ts, 0, ub, f))
        elif lift and dn - up < cap and used[1] < lot and db > 0.01:              # taker bought Up-ness at u
            if (1 - u < db - 1e-9) if strict else (1 - u <= db + 1e-9):
                f = min(size, lot - used[1])
                dn += f; cost_dn += f * db; used[1] += f
                fills.append((ts, 1, db, f))
    pay = up if d["winner"] == 0 else dn
    pairs = min(up, dn)
    locked = pairs * (1 - (cost_up / up + cost_dn / dn)) if pairs > 0 else 0.0
    return dict(cost=cost_up + cost_dn, pnl=pay - cost_up - cost_dn, fills=fills, pairs=pairs, locked=locked)


def replay(trader):
    mine = defaultdict(list)
    for t in load(trader):
        if t["side"] == "BUY":
            mine[t["slug"]].append(t)
    ds = list(tapes())
    half = len(ds) // 2
    fit, check = ds[:half], ds[half:]

    def their(sample):
        cost = pnl = 0.0
        n = 0
        for d in sample:
            for t in mine.get(d["slug"], []):
                cost += t["size"] * t["price"]
                pnl += t["size"] * ((1.0 if d["winner"] == t["outcome_index"] else 0.0) - t["price"])
                n += 1
        return n, cost, pnl

    def run(sample, sim=simulate, **kw):
        tot = dict(cost=0.0, pnl=0.0, fills=0, pairs=0.0, locked=0.0, per=[], match=0, theirs=0)
        for d in sample:
            r = sim(d, **kw)
            tot["cost"] += r["cost"]; tot["pnl"] += r["pnl"]; tot["fills"] += len(r["fills"])
            tot["pairs"] += r["pairs"]; tot["locked"] += r["locked"]; tot["per"].append(r["pnl"])
            ours = defaultdict(list)
            for ts, o, p, _f in r["fills"]:
                ours[o].append((ts, p))
            for t in mine.get(d["slug"], []):
                if t["taker"]:
                    continue
                tot["theirs"] += 1
                if any(abs(ts - t["timestamp"]) <= 5 and abs(p - t["price"]) <= 0.03 for ts, p in ours[t["outcome_index"]]):
                    tot["match"] += 1
        n = len(tot["per"])
        mu = tot["pnl"] / n
        sd = math.sqrt(sum((x - mu) ** 2 for x in tot["per"]) / (n - 1))
        tot["t"] = mu / (sd / math.sqrt(n)) if sd else 0
        return tot

    L = [f"# Copy of the both-sides maker bot, replayed on the real tape", "",
         f"{len(ds):,} Bitcoin 5-minute markets. First {len(fit)} to tune the copy, last {len(check)} to check it.", ""]
    L += study(trader) + [""]
    grid = []
    for h in (0.01, 0.02, 0.03, 0.04, 0.06):
        for cap in (20, 60, 150):
            for strict in (False, True):
                kw = dict(h=h, cap=cap, lot=20, t0=20, t1=260, lo=0.08, hi=0.92, strict=strict)
                r = run(fit, **kw)
                grid.append((r["pnl"], kw, r))
    L += ["## Tuning (first half)", "", "| Bid this far under market | Max one-sided shares | Queue | Fills | Spent | Profit | Return | Pair cost | Their fills we also got |",
          "|---|---|---|---|---|---|---|---|---|"]
    for pnl, kw, r in sorted(grid, key=lambda x: -x[0]):
        pc = (1 - r["locked"] / r["pairs"]) * 100 if r["pairs"] else 0
        L.append(f"| {kw['h']*100:.0f}c | {kw['cap']} | {'back' if kw['strict'] else 'front'} | {r['fills']:,} | ${r['cost']:,.0f} | ${r['pnl']:,.0f} | "
                 f"{r['pnl']/max(r['cost'],1)*100:+.2f}% | {pc:.1f}c | {r['match']/max(r['theirs'],1)*100:.0f}% |")
    best_front = max((g for g in grid if not g[1]["strict"]), key=lambda x: x[0])[1]
    best_back = max((g for g in grid if g[1]["strict"]), key=lambda x: x[0])[1]
    L += ["", "## Check (second half, settings frozen)", "",
          "| Bot | Fills | Spent | Profit | Return | t | Pair cost | Their fills we also got |", "|---|---|---|---|---|---|---|---|"]
    n, cost, pnl = their(check)
    L.append(f"| The real {trader} | {n:,} | ${cost:,.0f} | ${pnl:,.0f} | {pnl/max(cost,1)*100:+.2f}% | | | |")
    for label, kw in (("Our copy, front of queue (best case)", best_front), ("Our copy, back of queue (worst case)", best_back)):
        r = run(check, **kw)
        pc = (1 - r["locked"] / r["pairs"]) * 100 if r["pairs"] else 0
        L.append(f"| {label}: {kw['h']*100:.0f}c under, cap {kw['cap']} | {r['fills']:,} | ${r['cost']:,.0f} | ${r['pnl']:,.0f} | "
                 f"{r['pnl']/max(r['cost'],1)*100:+.2f}% | {r['t']:+.1f} | {pc:.1f}c | {r['match']/max(r['theirs'],1)*100:.0f}% |")
    # ---- copy 2: quotes off the live Bitcoin price ----
    if os.path.exists("data/btc_1s.json"):
        L += [""] + study_fair(trader) + ["", "## Copy 2: quote off the Bitcoin fair price", "",
              "| Sample | Bid this far under fair | Sees Bitcoin with delay | Queue | Fills | Spent | Profit | Return | t | Pair cost | Their fills we also got |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
        g2 = []
        for m in (0.01, 0.02, 0.03, 0.04, 0.06):
            for lag in (1, 3):
                for strict in (False, True):
                    kw = dict(m=m, cap=60, lot=20, t0=20, t1=260, lo=0.08, hi=0.92, strict=strict, lag=lag)
                    g2.append((run(fit, sim=simulate_fair, **kw), kw))
        for lag in (1, 3):
            for strict in (False, True):
                r, kw = max((g for g in g2 if g[1]["lag"] == lag and g[1]["strict"] == strict), key=lambda g: g[0]["pnl"])
                for label, sample in (("tune", None), ("CHECK", check)):
                    rr = r if sample is None else run(sample, sim=simulate_fair, **kw)
                    pc = (1 - rr["locked"] / rr["pairs"]) * 100 if rr["pairs"] else 0
                    L.append(f"| {label} | {kw['m']*100:.0f}c | {lag}s | {'back' if strict else 'front'} | {rr['fills']:,} | ${rr['cost']:,.0f} | "
                             f"${rr['pnl']:,.0f} | {rr['pnl']/max(rr['cost'],1)*100:+.2f}% | {rr['t']:+.1f} | {pc:.1f}c | "
                             f"{rr['match']/max(rr['theirs'],1)*100:.0f}% |")
        L += ["", "## Copy 3: sit under the market, but pull the bid when Bitcoin moves", "",
              "| Sample | Under market | Under fair | Bitcoin delay | Queue | Fills | Spent | Profit | Return | t | Pair cost | Their fills we also got |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        g3 = []
        for h in (0.01, 0.02):
            for m in (0.0, 0.01, 0.02, 0.03):
                for lag in (1, 2, 3):
                    for strict in (False, True):
                        kw = dict(h=h, m=m, cap=60, lot=20, t0=20, t1=260, lo=0.08, hi=0.92, strict=strict, lag=lag)
                        g3.append((run(fit, sim=simulate_guard, **kw), kw))
        for lag in (1, 2, 3):
            for strict in (False, True):
                r, kw = max((g for g in g3 if g[1]["lag"] == lag and g[1]["strict"] == strict), key=lambda g: g[0]["pnl"])
                for label, sample in (("tune", None), ("CHECK", check)):
                    rr = r if sample is None else run(sample, sim=simulate_guard, **kw)
                    pc = (1 - rr["locked"] / rr["pairs"]) * 100 if rr["pairs"] else 0
                    L.append(f"| {label} | {kw['h']*100:.0f}c | {kw['m']*100:.0f}c | {lag}s | {'back' if strict else 'front'} | {rr['fills']:,} | "
                             f"${rr['cost']:,.0f} | ${rr['pnl']:,.0f} | {rr['pnl']/max(rr['cost'],1)*100:+.2f}% | {rr['t']:+.1f} | {pc:.1f}c | "
                             f"{rr['match']/max(rr['theirs'],1)*100:.0f}% |")
    open("results/pairbot.md", "w").write("\n".join(L) + "\n")
    print("\n".join(L))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=("fetch", "study", "replay"))
    ap.add_argument("--trader", default="x-MoneyForWhiskas")
    ap.add_argument("--markets", type=int, default=800)
    a = ap.parse_args()
    if a.cmd == "fetch":
        fetch(a.trader, a.markets)
    elif a.cmd == "study":
        study(a.trader)
    else:
        replay(a.trader)


if __name__ == "__main__":
    main()
