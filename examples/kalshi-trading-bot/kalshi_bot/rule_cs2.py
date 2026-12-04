"""Can a price-only rule on Kalshi do what aaaa298 does, without watching him?

    python -m kalshi_bot.rule_cs2

Rule: a team's Kalshi price moved by `move` over the last `look` seconds -> buy that team
(follow) or the other team (fade) at the ask, pay the taker fee, hold to the end. One trade
per market per 5 minutes. Half the matches to tune, half to check.
"""
from __future__ import annotations

import bisect
import json
import zlib
from collections import defaultdict

from .copy_cs2 import MKTS, TAPE, stat
from .fees import taker_fee_per_contract as fee
from .mm_guard import quote_series


def main():
    pairs = [json.loads(l)["kalshi"] for l in open(MKTS)]
    tape = {}
    for l in open(TAPE):
        t = json.loads(l)
        tape[t["ticker"]] = t["trades"]
    L = ["# Price-only rules on Kalshi Counter-Strike", "",
         f"{len(pairs)} Kalshi match and map markets, 5 Oct - 4 Dec, real trade tape, taker fee paid.", "",
         "| Rule | Markets | Sample | Trades | Win rate | Avg paid | Profit per trade | Return | t | Verdict |", "|---|---|---|---|---|---|---|---|---|---|"]
    prepared = []
    for a, b in pairs:
        if a["ticker"] not in tape or b["ticker"] not in tape:
            continue
        qa, qb = quote_series(tape[a["ticker"]]), quote_series(tape[b["ticker"]])
        if len(qa) < 50:
            continue
        match = a["event"].rsplit("-", 1)[0] if a["series"] == "KXCS2MAP" else a["event"]
        prepared.append((a, b, qa, [x[0] for x in qa], qb, [x[0] for x in qb], match))
    for kind in ("KXCS2MAP", "KXCS2GAME", None):
        for look in (10, 60, 300):
            for move in (0.02, 0.05, 0.10):
                for mode in ("follow", "fade"):
                    res = {0: [defaultdict(float), 0, 0, 0.0, 0.0], 1: [defaultdict(float), 0, 0, 0.0, 0.0]}
                    for a, b, qa, ta, qb, tb, match in prepared:
                        if kind and a["series"] != kind:
                            continue
                        part = res[zlib.crc32(match.encode()) & 1]
                        last = -1e18
                        for i in range(len(qa)):
                            ts, bid, ask = qa[i]
                            if ts - last < 300 or ts > a["close_ts"] - 120:
                                continue
                            j = bisect.bisect_right(ta, ts - look) - 1
                            if j < 0 or ts - look - ta[j] > 120:
                                continue
                            d = (bid + ask) / 2 - (qa[j][1] + qa[j][2]) / 2
                            if abs(d) < move:
                                continue
                            up = d > 0
                            buy_a = up if mode == "follow" else not up
                            if buy_a:
                                p, win = ask, a["result"] == "yes"
                            else:
                                k = bisect.bisect_right(tb, ts) - 1
                                p = min(1 - bid + 0.01, qb[k][2]) if k >= 0 and ts - tb[k] < 60 else 1 - bid + 0.01
                                win = a["result"] != "yes"
                            if not 0.05 <= p <= 0.95:
                                continue
                            last = ts
                            c = p + fee(p, 1.0)
                            pnl = (1.0 if win else 0.0) - c
                            part[0][match] += pnl; part[1] += 1; part[2] += win; part[3] += c; part[4] += pnl
                    t0, t1 = stat(list(res[0][0].values())), stat(list(res[1][0].values()))
                    v = "WORKS" if t0 > 2 and t1 > 2 else "loses" if t1 < -2 else "no edge"
                    for lab, r, t in (("tune", res[0], t0), ("CHECK", res[1], t1)):
                        if r[1]:
                            L.append(f"| {mode}: moved {move*100:.0f}c in {look}s | {'maps' if kind == 'KXCS2MAP' else 'matches' if kind else 'all'} | {lab} | {r[1]:,} | "
                                     f"{r[2] / r[1] * 100:.0f}% | {r[3] / r[1] * 100:.0f}c | {r[4] / r[1] * 100:+.2f}c | {r[4] / r[3] * 100:+.2f}% | {t:+.1f} | {v if lab == 'CHECK' else ''} |")
                    print(L[-2]); print(L[-1], flush=True)
    open("results/rule_cs2.md", "w").write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
