"""11,520 variations of resting-order strategies on Kalshi, hunted on half the games and checked on the other half.

    python -m kalshi_bot.variations10k

Each variation = WHO x GAME TYPE x WHEN x ENTRY x EXIT x STOP, all decided from the price at
the moment the orders go in:
  WHO        favourite or underdog
  GAME TYPE  any game / close game (favourite 50-60c) / clear favourite (60-75c) / heavy favourite (75-92c)
  WHEN       orders placed at the start, 30 minutes in, or 60 minutes in
  ENTRY      resting buy 2,3,5,8,10,15,20,25,30,40c under the price, or at a fixed 5,10,...,50c
  EXIT       hold to the end, or resting sell 3/5/10/20c higher, back at the starting price, at double, or at 90c
  STOP       none, or sell out (hitting the bid, taker fee, 1c slippage) if it falls 10c or 20c below the entry
Fills come from Kalshi's real trade tape. Front = first in line at our price; back = the
market has to trade a full cent through us. Maker fee where charged. One contract per order.

With 170,000 tries, luck alone makes hundreds look good on one half. A variation only counts
if it is strongly reliable (t > 2.5, front and back) on the hunt half AND on the check half.
"""
from __future__ import annotations

import math
import zlib
from collections import defaultdict
from multiprocessing import Pool

import numpy as np

from . import pair_maker as pm
from .fees import taker_fee_per_contract
from .mm import maker_fee
from .pregame_pairs import hours

WHO = ("favourite", "underdog")
TYPE = (("any game", 0.0, 1.01), ("close game (fav 50-60c)", 0.50, 0.60), ("clear favourite (60-75c)", 0.60, 0.75), ("heavy favourite (75-92c)", 0.75, 0.92))
WHEN = (("at the start", 0), ("30 min in", 1800), ("60 min in", 3600))
ENTRY = [("rel", d) for d in (2, 3, 5, 8, 10, 15, 20, 25, 30, 40)] + [("abs", x) for x in (5, 10, 15, 20, 25, 30, 35, 40, 45, 50)]
EXIT = ("hold", "+3", "+5", "+10", "+20", "start", "double", "90")
STOP = (0, 10, 20)
NV = len(WHO) * len(TYPE) * len(WHEN) * len(ENTRY) * len(EXIT) * len(STOP)


def vid(w, ty, wh, en, ex, st):
    return ((((w * len(TYPE) + ty) * len(WHEN) + wh) * len(ENTRY) + en) * len(EXIT) + ex) * len(STOP) + st


def label(v):
    st = v % len(STOP); v //= len(STOP)
    ex = v % len(EXIT); v //= len(EXIT)
    en = v % len(ENTRY); v //= len(ENTRY)
    wh = v % len(WHEN); v //= len(WHEN)
    ty = v % len(TYPE); w = v // len(TYPE)
    k, x = ENTRY[en]
    e = f"buy {x}c under the price" if k == "rel" else f"buy at {x}c"
    xs = {"hold": "hold to end", "+3": "sell 3c higher", "+5": "sell 5c higher", "+10": "sell 10c higher", "+20": "sell 20c higher",
          "start": "sell back at the starting price", "double": "sell at double", "90": "sell at 90c"}[EXIT[ex]]
    return f"{WHO[w]}, {TYPE[ty][0]}, {WHEN[wh][0]}: {e}, {xs}" + (f", stop {STOP[st]}c below" if STOP[st] else "")


def one(e):
    ev = pm.EVENTS[e]
    if len(ev["mk"]) != 2:
        return e, None
    H = hours(ev["sport"]) * 3600
    pnl = np.zeros((2, NV), dtype=np.float32)
    used = False
    S = []
    for won, close, tr in ev["mk"]:
        a = np.array(tr, dtype=float)
        a = a[a[:, 0] < close - 30]
        if len(a) < 20:
            return e, None
        ts, pr, ty = a[:, 0], a[:, 1], a[:, 3] > 0.5
        sc = np.where(ty, 999, np.ceil(pr * 100 - 1e-6)).astype(int)      # sells: cent a bid must be at to fill
        bc = np.where(ty, np.floor(pr * 100 + 1e-6), -1).astype(int)      # buys: cent an offer may be at to fill
        sells_le = [np.nonzero(sc <= c)[0] for c in range(101)]
        buys_ge = [np.nonzero(bc >= c)[0] for c in range(101)]
        S.append((won, close, ts, pr, sells_le, buys_ge))
    n0 = [len(s[2]) for s in S]
    for wh, (_n, off) in enumerate(WHEN):
        p0s, ks = [], []
        for won, close, ts, pr, _a, _b in S:
            t0 = close - H + off
            k = int(np.searchsorted(ts, t0))
            if k == 0 or k >= len(ts) or t0 - ts[k - 1] > (12 * 3600 if off == 0 else 900):
                p0s = None
                break
            p0s.append(float(pr[k - 1])); ks.append(k)
        if not p0s or abs(p0s[0] + p0s[1] - 1) > 0.08:
            continue
        fav = 0 if p0s[0] >= p0s[1] else 1
        fp = p0s[fav]
        types = [i for i, (_n2, lo, hi) in enumerate(TYPE) if lo <= fp < hi]
        for si, (won, close, ts, pr, sells_le, buys_ge) in enumerate(S):
            w = 0 if si == fav else 1
            p0c = int(round(p0s[si] * 100)); k = ks[si]; n = n0[si]
            pay = 1.0 if won else 0.0
            for en, (kind, x) in enumerate(ENTRY):
                lv = p0c - x if kind == "rel" else x
                if lv < 2 or lv > p0c - 2:
                    continue
                for q in (0, 1):
                    lc = lv - q
                    arr = sells_le[lc]
                    j = int(np.searchsorted(arr, k))
                    if j >= len(arr):
                        continue                                   # never filled: pnl 0
                    i = int(arr[j])
                    c = lv / 100 + maker_fee(lv / 100, ev["rate"])
                    stops = []
                    for s in STOP:
                        if s == 0:
                            stops.append((n + 1, 0.0))
                        elif lv - s < 2:
                            stops.append(None)
                        else:
                            arr2 = sells_le[lv - s]
                            j2 = int(np.searchsorted(arr2, i + 1))
                            px = (lv - s - 1) / 100
                            stops.append((int(arr2[j2]) if j2 < len(arr2) else n + 1, px - taker_fee_per_contract(px, 1.0) - c))
                    for ex, name in enumerate(EXIT):
                        tgt = {"hold": None, "+3": lv + 3, "+5": lv + 5, "+10": lv + 10, "+20": lv + 20, "start": p0c, "double": min(2 * lv, 95), "90": 90}[name]
                        if tgt is None:
                            jt, gain = n + 1, 0.0
                        elif tgt <= lv or tgt > 98:
                            continue
                        else:
                            arr3 = buys_ge[min(tgt + q, 100)]
                            j3 = int(np.searchsorted(arr3, i + 1))
                            jt = int(arr3[j3]) if j3 < len(arr3) else n + 1
                            gain = tgt / 100 - maker_fee(tgt / 100, ev["rate"]) - c
                        for st, sv in enumerate(stops):
                            if sv is None:
                                continue
                            js, loss = sv
                            if jt > n and js > n:
                                r = pay - c
                            elif jt <= js:
                                r = gain
                            else:
                                r = loss
                            for ty_ in types:
                                pnl[q, vid(w, ty_, wh, en, ex, st)] += r
                            used = True
    return e, (pnl if used else None)


def main():
    pm.load()
    evs = [e for e, ev in pm.EVENTS.items() if len(ev["mk"]) == 2]
    stats = defaultdict(lambda: np.zeros((2, 2, 3, NV)))        # group -> [half][queue][sum, sumsq, n_nonzero]
    ngames = defaultdict(lambda: [0, 0])
    done = 0
    with Pool(4) as p:
        for e, r in p.imap_unordered(one, evs, chunksize=8):
            done += 1
            if done % 500 == 0:
                print(f"  {done}/{len(evs)}", flush=True)
            if r is None:
                continue
            half = zlib.crc32(e.encode()) & 1
            for g in (pm.EVENTS[e]["sport"], "ALL SPORTS"):
                s = stats[g][half]
                s[:, 0] += r; s[:, 1] += r.astype(np.float64) ** 2; s[:, 2] += r != 0
                ngames[g][half] += 1
    def tstat(s, n):
        mu = s[0] / n
        var = (s[1] - n * mu * mu) / max(n - 1, 1)
        with np.errstate(divide="ignore", invalid="ignore"):
            return np.where(var > 0, mu / np.sqrt(var / n), 0.0)
    tries = looked = 0
    held, near = [], []
    T = 2.5
    for g, s in stats.items():
        nh, nc = ngames[g]
        if nh < 30 or nc < 30:
            continue
        th = [tstat(s[0][q], nh) for q in (0, 1)]
        tc = [tstat(s[1][q], nc) for q in (0, 1)]
        active = (s[0][0][2] >= 25) & (s[1][0][2] >= 25)
        tries += int(active.sum())
        good = active & (th[0] > T) & (th[1] > T)
        looked += int(good.sum())
        for v in np.nonzero(good)[0]:
            rec = (g, int(v), nh, nc, th[0][v], th[1][v], tc[0][v], tc[1][v], s[0][0][0][v] / nh * 100, s[1][0][0][v] / nc * 100, s[1][1][0][v] / nc * 100,
                   int(s[0][0][2][v]), int(s[1][0][2][v]))
            (held if tc[0][v] > T and tc[1][v] > T else near).append(rec)
    L = ["# 11,520 variations of resting-order strategies on Kalshi", "",
         f"{sum(ngames['ALL SPORTS']):,} two-team Kalshi games, {NV:,} variations, {len([g for g in stats if min(ngames[g]) >= 30])} sport groups.", "",
         f"- Tries (variation x sport with at least 25 filled games in each half): {tries:,}",
         f"- Strongly good on the hunt half (t > {T}, front and back of line): {looked:,}",
         f"- Expected on the hunt half by luck alone: about {tries * 0.0062:,.0f}",
         f"- **Also strongly good on the check half: {len(held)}** (expected by luck alone: about {looked * 0.0062:.1f})", "",
         "## Held on both halves", "",
         "| Sport | Variation | Games hunt / check | Games with a fill hunt / check | Hunt t front / back | Check t front / back | Profit per game: hunt | check front | check back |", "|---|---|---|---|---|---|---|---|---|"]
    fmt = lambda r: f"| {r[0]} | {label(r[1])} | {r[2]} / {r[3]} | {r[11]} / {r[12]} | {r[4]:+.1f} / {r[5]:+.1f} | {r[6]:+.1f} / {r[7]:+.1f} | {r[8]:+.2f}c | {r[9]:+.2f}c | {r[10]:+.2f}c |"
    for r in sorted(held, key=lambda r: -(r[6] + r[7])):
        L.append(fmt(r))
    L += ["", "## Best 40 on the hunt half that failed the check", "", L[11], L[12]]
    for r in sorted(near, key=lambda r: -(r[4] + r[5]))[:40]:
        L.append(fmt(r))
    open("results/kalshi_10k_variations.md", "w").write("\n".join(L) + "\n")
    print("\n".join(L[:9]))
    for r in sorted(held, key=lambda r: -(r[6] + r[7]))[:40]:
        print(fmt(r))
    from collections import Counter
    print("held by sport:", Counter(r[0] for r in held).most_common())
    print("looked by sport:", Counter(r[0] for r in near + held).most_common())


if __name__ == "__main__":
    main()
