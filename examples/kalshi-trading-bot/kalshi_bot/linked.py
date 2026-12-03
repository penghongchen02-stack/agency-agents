"""Mismatches between linked markets.

Some markets are tied together by logic, whatever happens in the game:

  ladder     "over 42.5 points" can never be less likely than "over 45.5 points".
             If YES on the easy rung costs less than you can sell YES on the hard rung for,
             buy YES easy + NO hard: it costs under $1 and always pays at least $1.
  opposite   "Dallas wins by over 4.5" and "Utah wins by over 2.5" cannot both happen.
             If both NOs together cost under $1, buying both always pays at least $1.
  cross      "Dallas wins" can never be less likely than "Dallas wins by over 1.5",
             and a golfer's top-5 price can never exceed their top-10 price.

    python -m kalshi_bot.linked hist                 # replay on hourly history
    python -m kalshi_bot.linked live --max-events 4000   # scan open markets with real order-book size

Prices are the displayed ask/bid at the same hourly snapshot, plus the taker fee on both legs.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import zlib
from collections import Counter, defaultdict

from .fees import taker_fee_per_contract

SUFFIX = re.compile(r"^(.*?)-?(\d+(?:\.\d+)?)$")
GAME = re.compile(r"-(\d{2}[A-Z]{3}\d{2}\d{0,4}[A-Z0-9]+)$")


NOT_LADDERS = ("SCORE", "EXACT", "ROUND", "ELIM", "MARGIN", "RANGE")   # exact outcomes, not "over X" rungs


def rung(row):
    """(group, strike) for a ladder market, or None. KXNBASPREAD-...-DAL18 -> ('DAL', 18)."""
    if any(w in row["series"] for w in NOT_LADDERS):
        return None
    suffix = row["ticker"][len(row["event_ticker"]) + 1:]
    if "-" in suffix:
        g, _, n = suffix.rpartition("-")
        return (g, float(n)) if re.fullmatch(r"\d+(\.\d+)?", n) else None
    m = SUFFIX.match(suffix)
    return (m.group(1), float(m.group(2))) if m else None


def quotes(row):
    """{hour_ts: (yes_bid, yes_ask)} from hourly candles."""
    return {c[0]: (c[1], c[2]) for c in row["candles"] if c[1] is not None and c[2] is not None and 0 < c[2] <= 1}


def fee(p, row):
    return taker_fee_per_contract(p, float(row.get("fee_multiplier") or 1))


def scan_pair(easy, hard, kind, out, near):
    """easy must be at least as likely as hard. Arb: buy YES easy at ask, NO hard at 1 - bid."""
    qe, qh = quotes(easy), quotes(hard)
    first = None
    hours = 0
    best_gap = None
    for ts in sorted(qe.keys() & qh.keys()):
        if ts >= min(easy["close_ts"], hard["close_ts"]):
            continue
        ask_e, bid_h = qe[ts][1], qh[ts][0]
        if not (0 < ask_e < 1 and 0 < bid_h < 1):
            continue
        cost = ask_e + (1 - bid_h) + fee(ask_e, easy) + fee(1 - bid_h, hard)
        gap = 1 - cost                       # guaranteed profit per pair if > 0
        if best_gap is None or gap > best_gap:
            best_gap = gap
        if gap > 1e-9:
            hours += 1
            if first is None:
                first = (ts, ask_e, bid_h, cost)
        if ask_e <= bid_h + 0.01 and (easy["ticker"], hard["ticker"]) not in near:
            near[(easy["ticker"], hard["ticker"])] = (ts, ask_e, bid_h)
    if best_gap is not None:
        out["pairs"][kind] += 1
        out["gaps"][kind].append(best_gap)
    if first:
        ts, ask_e, bid_h, cost = first
        ye, yh = easy["result"] == "yes", hard["result"] == "yes"
        payout = (1.0 if ye else 0.0) + (0.0 if yh else 1.0)
        out["arbs"].append(dict(kind=kind, ts=ts, easy=easy["ticker"], hard=hard["ticker"], ask_easy=ask_e,
                                bid_hard=bid_h, cost=cost, payout=payout, hours=hours,
                                event=easy["event_ticker"], series=easy["series"],
                                vol=min(float(easy.get("volume_fp") or 0), float(hard.get("volume_fp") or 0))))


def scan_exclusive(a, b, kind, out):
    """a and b cannot both be YES. Arb: buy NO on both for under $1."""
    qa, qb = quotes(a), quotes(b)
    first, hours, best = None, 0, None
    for ts in sorted(qa.keys() & qb.keys()):
        if ts >= min(a["close_ts"], b["close_ts"]):
            continue
        ba, bb = qa[ts][0], qb[ts][0]
        if not (0 < ba < 1 and 0 < bb < 1):
            continue
        cost = (1 - ba) + (1 - bb) + fee(1 - ba, a) + fee(1 - bb, b)
        gap = 1 - cost
        best = gap if best is None or gap > best else best
        if gap > 1e-9:
            hours += 1
            first = first or (ts, ba, bb, cost)
    if best is not None:
        out["pairs"][kind] += 1
        out["gaps"][kind].append(best)
    if first:
        ts, ba, bb, cost = first
        payout = (a["result"] != "yes") + (b["result"] != "yes")
        out["arbs"].append(dict(kind=kind, ts=ts, easy=a["ticker"], hard=b["ticker"], ask_easy=1 - ba, bid_hard=bb,
                                cost=cost, payout=float(payout), hours=hours, event=a["event_ticker"], series=a["series"],
                                vol=min(float(a.get("volume_fp") or 0), float(b.get("volume_fp") or 0))))


def game_code(event_ticker):
    m = GAME.search(event_ticker)
    return m.group(1) if m else None


def analyse(rows):
    out = dict(pairs=Counter(), gaps=defaultdict(list), arbs=[])
    near = {}
    events = defaultdict(list)
    for r in rows:
        events[r["event_ticker"]].append(r)
    # 1) ladders and opposite-side spreads inside one event
    for ev, ms in events.items():
        groups = defaultdict(list)
        for m in ms:
            rg = rung(m)
            if rg:
                groups[rg[0]].append((rg[1], m))
        for g, lst in groups.items():
            lst.sort(key=lambda x: x[0])
            # direction check: results must not go no -> yes as the strike rises
            res = [m["result"] == "yes" for _, m in lst]
            if any(not res[i] and res[i + 1] for i in range(len(res) - 1)):
                out["pairs"]["ladder (skipped: not an 'over' ladder)"] += 1
                continue
            for i in range(len(lst)):
                for j in range(i + 1, len(lst)):
                    if lst[i][0] < lst[j][0]:
                        scan_pair(lst[i][1], lst[j][1], "ladder", out, near)
        named = [g for g in groups if g and g.isalpha()]
        if "SPREAD" in ms[0]["series"] and len(named) == 2:
            for _, a in groups[named[0]]:
                for _, b in groups[named[1]]:
                    scan_exclusive(a, b, "opposite spreads", out)
    # 2) cross-event: winner vs spread, golf finishing positions
    by_game = defaultdict(dict)
    for ev, ms in events.items():
        code = game_code(ev)
        if code:
            by_game[code][ms[0]["series"]] = ms
    for code, d in by_game.items():
        games = [s for s in d if s.endswith("GAME") or s.endswith("MATCH")]
        spreads = [s for s in d if s.endswith("SPREAD") and "1H" not in s and "2H" not in s and "F5" not in s]
        for gs in games:
            for ss in spreads:
                if gs[:-4] != ss[:-6]:
                    continue
                for w in d[gs]:
                    team = w["ticker"].rsplit("-", 1)[-1]
                    for sp in d[ss]:
                        rg = rung(sp)
                        if rg and rg[0] == team:
                            scan_pair(w, sp, "winner vs spread", out, near)
    golf = defaultdict(dict)
    order = {"KXPGATOUR": 1, "KXPGATOP5": 5, "KXPGATOP10": 10, "KXPGATOP20": 20, "KXPGAMAKECUT": 99}
    for ev, ms in events.items():
        s = ms[0]["series"]
        if s in order:
            tour = ev.split("-", 1)[1]
            for m in ms:
                golf[(tour, m["ticker"].rsplit("-", 1)[-1])][order[s]] = m
    for key, d in golf.items():
        ks = sorted(d)
        for i in range(len(ks)):
            for j in range(i + 1, len(ks)):
                scan_pair(d[ks[j]], d[ks[i]], "golf finishing position", out, near)   # top-20 is easier than top-5
    out["near"] = near
    return out


def hist(paths, out_path):
    import glob
    rows, seen = [], set()
    for p in paths:
        for f in sorted(glob.glob(p)):
            for l in open(f):
                r = json.loads(l)
                if r["ticker"] in seen or r.get("result") not in ("yes", "no") or not r.get("candles"):
                    continue
                seen.add(r["ticker"])
                if "close_ts" not in r:
                    from .collect import _iso  # noqa
                    from datetime import datetime
                    r["close_ts"] = datetime.fromisoformat(r["close_time"].replace("Z", "+00:00")).timestamp()
                r.setdefault("series", r["ticker"].split("-")[0])
                rows.append(r)
    res = analyse(rows)
    by_ticker = {r["ticker"]: r for r in rows}
    L = ["# Linked-market mismatches on Kalshi sports", "",
         f"{len(rows):,} settled markets with hourly quotes. A mismatch is counted only if buying both legs at the "
         "displayed prices, fees included, costs less than the guaranteed $1 payout.", "",
         "| Link | Pairs checked | Pairs that ever showed a free profit | Share | Median best gap | ",
         "|---|---|---|---|---|"]
    for kind in sorted(res["pairs"]):
        n = res["pairs"][kind]
        a = [x for x in res["arbs"] if x["kind"] == kind]
        g = sorted(res["gaps"].get(kind, []))
        med = f"{g[len(g)//2]*100:+.1f}c" if g else "-"
        L.append(f"| {kind} | {n:,} | {len(a):,} | {len(a)/n*100:.2f}% | {med} |")
        print(f"{kind:<45} pairs={n:>7} arbs={len(a):>5} median best gap={med}")
    arbs = res["arbs"]
    if arbs:
        prof = [x["payout"] - x["cost"] for x in arbs]
        one_hour = sum(x["hours"] == 1 for x in arbs)
        thin = sum(x["vol"] < 1000 for x in arbs)
        ev = len({x["event"] for x in arbs})
        L += ["", "## The mismatches found", "",
              f"- {len(arbs):,} pairs across {ev:,} events; average locked-in profit {sum(1-x['cost'] for x in arbs)/len(arbs)*100:.1f}c per pair, "
              f"average actual profit {sum(prof)/len(prof)*100:.1f}c (pays $2 when the result lands between the two rungs).",
              f"- {one_hour:,} ({one_hour/len(arbs)*100:.0f}%) appeared in a single hourly snapshot only.",
              f"- {thin:,} ({thin/len(arbs)*100:.0f}%) had a leg that traded under 1,000 contracts in its whole life.",
              f"- Losing pairs: {sum(p < 0 for p in prof)} (should be 0; anything else means the link is not really guaranteed).", "",
              "| Link | Series | Buy YES | Buy NO | YES ask | NO-leg bid | Cost with fees | Paid | Hours visible | Thinner leg volume |",
              "|---|---|---|---|---|---|---|---|---|---|"]
        for x in sorted(arbs, key=lambda x: x["cost"])[:60]:
            L.append(f"| {x['kind']} | {x['series']} | {x['easy']} | {x['hard']} | {x['ask_easy']*100:.0f}c | {x['bid_hard']*100:.0f}c | "
                     f"{x['cost']*100:.1f}c | ${x['payout']:.0f} | {x['hours']} | {x['vol']:,.0f} |")
        by_series = Counter(x["series"] for x in arbs)
        L += ["", "By series: " + ", ".join(f"{s} {n}" for s, n in by_series.most_common(15))]
    # soft version: legs within 1c of crossing - does buying the cheap easy rung alone pay?
    pnl_e, pnl_h, n = 0.0, 0.0, 0
    cost_e = cost_h = 0.0
    evs = defaultdict(float)
    for (te, th), (ts, ask_e, bid_h) in res["near"].items():
        e, h = by_ticker[te], by_ticker[th]
        ce = ask_e + fee(ask_e, e)
        ch = (1 - bid_h) + fee(1 - bid_h, h)
        pe = (1.0 if e["result"] == "yes" else 0.0) - ce
        ph = (0.0 if h["result"] == "yes" else 1.0) - ch
        pnl_e += pe; pnl_h += ph; cost_e += ce; cost_h += ch; n += 1
        evs[e["event_ticker"]] += pe + ph
    if n:
        v = list(evs.values()); m = sum(v) / len(v)
        sd = math.sqrt(sum((x - m) ** 2 for x in v) / max(len(v) - 1, 1))
        t = m / (sd / math.sqrt(len(v))) if sd else 0
        L += ["", "## Near-mismatches (legs within 1c of crossing), each leg bought on its own", "",
              f"- {n:,} pairs in {len(evs):,} events.",
              f"- Buy YES on the cheap easy rung only: {pnl_e/cost_e*100:+.2f}% return on stake.",
              f"- Buy NO on the rich hard rung only: {pnl_h/cost_h*100:+.2f}% return on stake.",
              f"- Both legs together: {(pnl_e+pnl_h)/(cost_e+cost_h)*100:+.2f}% (t = {t:+.1f}, clustered by event)."]
        print(f"near pairs={n} easy-only {pnl_e/cost_e*100:+.2f}% hard-only {pnl_h/cost_h*100:+.2f}% both {(pnl_e+pnl_h)/(cost_e+cost_h)*100:+.2f}% t={t:+.1f}")
    if arbs:
        print(f"arbs={len(arbs)} events={ev} one-hour={one_hour} thin={thin} avg locked {sum(1-x['cost'] for x in arbs)/len(arbs)*100:.1f}c losing={sum(p<0 for p in prof)}")
    if out_path:
        open(out_path, "w").write("\n".join(L) + "\n")
        print("->", out_path)
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    h = sub.add_parser("hist")
    h.add_argument("--data", nargs="+", default=["data/sports_2026.jsonl"])
    h.add_argument("--out", default="results/linked_markets.md")
    a = ap.parse_args()
    if a.cmd == "hist":
        hist(a.data, a.out)


if __name__ == "__main__":
    main()
