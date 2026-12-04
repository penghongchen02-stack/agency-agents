"""100 variations of parked orders on Kalshi, hunted on half the games and checked on the other half.

    python -m kalshi_bot.variations

Every variation is decided before the game from the pre-game price only:
  WHO     favourite, underdog, or both teams
  ENTRY   a resting buy order: N cents under the team's pre-game price, or at a fixed price
  EXIT    hold to the end, or a resting sell order: +3c, +5c, +10c, back to the pre-game
          price, or double the entry price (if it never fills, hold to the end)
Fills come from Kalshi's real trade tape after the orders go in (about the start of the
game): a buy fills on the first real sale at our price, a sell on the first real purchase at
our price ("front": we were in line first) or only through our price ("back"). Maker fee on
both legs where charged. One contract per order.

Honest scoring: 100 variations x 15 sport groups is 1,500 tries. By luck alone about 2% look
good on any half. So a variation only counts if it is reliable (t > 2) on the hunt half AND
on the check half, at the front AND at the back of the line.
"""
from __future__ import annotations

import zlib
from collections import defaultdict
from multiprocessing import Pool

import numpy as np

from . import pair_maker as pm
from .mm import maker_fee
from .pregame_pairs import hours

VARS = []
for who in ("favourite", "underdog"):
    for d in (0.03, 0.05, 0.10, 0.15, 0.20, 0.30):
        for ex in ("hold", "+3c", "+5c", "+10c", "pregame"):
            VARS.append((who, "rel", d, ex))
    for lv in (0.05, 0.10, 0.15, 0.20, 0.25, 0.30, 0.40, 0.50):
        for ex in ("hold", "double"):
            VARS.append((who, "abs", lv, ex))
for d in (0.02, 0.03, 0.05, 0.08, 0.10, 0.15, 0.20, 0.25):
    VARS.append(("both", "rel", d, "hold"))


def label(v):
    who, kind, x, ex = v
    entry = f"buy {x*100:.0f}c under pre-game price" if kind == "rel" else f"buy at {x*100:.0f}c"
    exit_ = {"hold": "hold to end", "+3c": "sell 3c higher", "+5c": "sell 5c higher", "+10c": "sell 10c higher",
             "pregame": "sell back at pre-game price", "double": "sell at double"}[ex]
    return f"{who}: {entry}, {exit_}"


def one(e):
    ev = pm.EVENTS[e]
    if len(ev["mk"]) != 2:
        return e, None
    H = hours(ev["sport"]) * 3600
    sides = []
    for won, close, tr in ev["mk"]:
        t0 = close - H
        a = np.array(tr, dtype=float)
        pre = a[a[:, 0] < t0]
        post = a[(a[:, 0] >= t0) & (a[:, 0] < close - 30)]
        if len(pre) == 0 or t0 - pre[-1, 0] > 12 * 3600 or len(post) == 0:
            return e, None
        sides.append((won, float(pre[-1, 1]), post[:, 1], post[:, 3] > 0.5))
    if abs(sides[0][1] + sides[1][1] - 1) > 0.08:
        return e, None
    fav = 0 if sides[0][1] >= sides[1][1] else 1
    out = {}
    for vi, (who, kind, x, ex) in enumerate(VARS):
        for strict in (False, True):
            pnl = cost = 0.0
            n = 0
            for si, (won, p0, price, ty) in enumerate(sides):
                if who == "favourite" and si != fav or who == "underdog" and si == fav:
                    continue
                lv = round(p0 - x, 2) if kind == "rel" else x
                if lv < 0.02 or lv > p0 - 0.02:
                    continue
                n += 1
                hit = (~ty) & ((price < lv - 1e-9) if strict else (price <= lv + 1e-9))
                if not hit.any():
                    continue
                i = int(np.argmax(hit))
                c = lv + maker_fee(lv, ev["rate"])
                cost += c
                tgt = {"hold": None, "+3c": lv + 0.03, "+5c": lv + 0.05, "+10c": lv + 0.10, "pregame": p0, "double": min(2 * lv, 0.95)}[ex]
                sold = False
                if tgt is not None and tgt <= 0.98:
                    tgt = round(tgt, 2)
                    h2 = ty[i + 1:] & ((price[i + 1:] > tgt + 1e-9) if strict else (price[i + 1:] >= tgt - 1e-9))
                    if h2.any():
                        pnl += tgt - maker_fee(tgt, ev["rate"]) - c
                        sold = True
                if not sold:
                    pnl += (1.0 if won else 0.0) - c
            out[(vi, strict)] = (pnl, cost, n)
    return e, out


def agg(res, evs, vi, strict):
    v = [res[e][(vi, strict)] for e in evs]
    pnl = [x[0] for x in v if x[2]]
    cost = sum(x[1] for x in v)
    return dict(n=len(pnl), pnl=sum(pnl), ret=sum(pnl) / cost * 100 if cost else 0.0, t=pm.tstat(pnl), per=sum(pnl) / max(len(pnl), 1) * 100)


def main():
    pm.load()
    with Pool(4) as p:
        res = {e: r for e, r in p.imap_unordered(one, list(pm.EVENTS), chunksize=20) if r is not None}
    groups = defaultdict(list)
    for e in res:
        groups[pm.EVENTS[e]["sport"]].append(e)
        groups["ALL SPORTS"].append(e)
    print(f"{len(res):,} games, {len(VARS)} variations", flush=True)
    L = ["# 100 variations of parked orders on Kalshi", "",
         f"{len(res):,} two-team Kalshi games. {len(VARS)} variations. Hunt on half the games, check on the other half.", ""]
    tries = looked = held = 0
    winners, near = [], []
    table = {}
    for sport, evs in groups.items():
        evs = sorted(evs, key=lambda e: zlib.crc32(e.encode()))
        hunt, check = evs[::2], evs[1::2]
        if len(check) < 20:
            continue
        for vi, v in enumerate(VARS):
            hf, hb = agg(res, hunt, vi, False), agg(res, hunt, vi, True)
            if hf["n"] < 20:
                continue
            tries += 1
            cf, cb = agg(res, check, vi, False), agg(res, check, vi, True)
            table[(sport, vi)] = (hf, hb, cf, cb)
            if hf["t"] > 2 and hb["t"] > 2:
                looked += 1
                if cf["t"] > 2 and cb["t"] > 2:
                    held += 1
                    winners.append((sport, vi, hf, hb, cf, cb))
                else:
                    near.append((sport, vi, hf, hb, cf, cb))
    L += [f"- Tries (variation x sport with enough games): {tries:,}",
          f"- Looked good on the hunt half (t > 2 at front and back): {looked}",
          f"- Expected by luck alone: about {tries * 0.012:.0f}",
          f"- **Also held on the check half: {held}**", ""]
    hdr = ["| Sport | Variation | Hunt: games | Hunt: return front / back | Hunt: t front / back | Check: games | Check: return front / back | Check: t front / back |", "|---|---|---|---|---|---|---|---|"]
    row = lambda s, vi, hf, hb, cf, cb: (f"| {s} | {label(VARS[vi])} | {hf['n']} | {hf['ret']:+.1f}% / {hb['ret']:+.1f}% | {hf['t']:+.1f} / {hb['t']:+.1f} | "
                                         f"{cf['n']} | {cf['ret']:+.1f}% / {cb['ret']:+.1f}% | {cf['t']:+.1f} / {cb['t']:+.1f} |")
    L += ["## Held on both halves", ""] + hdr + [row(*w) for w in sorted(winners, key=lambda w: -(w[4]["t"] + w[5]["t"]))] + [""]
    L += ["## Looked good in the hunt, failed the check", ""] + hdr + [row(*w) for w in sorted(near, key=lambda w: -(w[2]["t"] + w[3]["t"]))] + [""]
    L += ["## All 100 variations, all sports together (every game)", "", "| # | Variation | Orders placed | Return: front | t: front | Return: back | t: back |", "|---|---|---|---|---|---|---|"]
    allv = groups["ALL SPORTS"]
    rows = []
    for vi, v in enumerate(VARS):
        f, b = agg(res, allv, vi, False), agg(res, allv, vi, True)
        rows.append((-(f["t"] + b["t"]), f"{label(v)} | {f['n']:,} | {f['ret']:+.2f}% | {f['t']:+.1f} | {b['ret']:+.2f}% | {b['t']:+.1f} |"))
    for i, (_k, r) in enumerate(sorted(rows)):
        L.append(f"| {i + 1} | {r}")
    open("results/kalshi_100_variations.md", "w").write("\n".join(L) + "\n")
    print("\n".join(L[:9]))
    for w in winners:
        print("HELD", row(*w))
    for w in sorted(near, key=lambda w: -(w[4]["t"] + w[5]["t"]))[:12]:
        print("near", row(*w))
    print("\n".join(L[L.index("## All 100 variations, all sports together (every game)"):][:16]))
    print("\n".join(L[-6:]))


if __name__ == "__main__":
    main()
