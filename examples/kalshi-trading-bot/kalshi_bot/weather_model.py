"""Weather forecasts versus Kalshi's daily-high temperature markets.

    python -m kalshi_bot.weather_model fetch     # one-day-old forecasts for every city, all of 2026
    python -m kalshi_bot.weather_model test      # fit on Jan-Jun, trade Jul onward

Idea: Kalshi asks "will today's high in New York be 52-53?". A weather model gives a
forecast high. If the forecast says a bucket is clearly more (or less) likely than its
price, buy it.

No peeking:
  - The forecast used is the one issued at least 24 hours before each hour of the day
    (Open-Meteo "previous day 1" archive), using local hours 06:00-18:00 only.
  - The trade is placed at the first hourly quote at or after 12:00 UTC on the day itself,
    by which time that forecast had long been public.
  - How wrong forecasts tend to be (bias and spread, per city) is learned from January-June
    outcomes only, then frozen. July onward is the test.
"""
from __future__ import annotations

import argparse
import json
import math
import re
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import requests

from .backtest import load
from .fees import taker_fee_per_contract as fee

# series suffix -> (name, lat, lon, timezone) of the airport / park station Kalshi settles on
CITIES = {
    "NY": ("New York", 40.779, -73.969, "America/New_York"),
    "LAX": ("Los Angeles", 33.938, -118.389, "America/Los_Angeles"),
    "MIA": ("Miami", 25.788, -80.317, "America/New_York"),
    "CHI": ("Chicago", 41.786, -87.752, "America/Chicago"),
    "AUS": ("Austin", 30.183, -97.680, "America/Chicago"),
    "DEN": ("Denver", 39.847, -104.656, "America/Denver"),
    "PHIL": ("Philadelphia", 39.873, -75.227, "America/New_York"),
    "TSFO": ("San Francisco", 37.620, -122.365, "America/Los_Angeles"),
    "TPHX": ("Phoenix", 33.428, -112.004, "America/Phoenix"),
    "TATL": ("Atlanta", 33.640, -84.427, "America/New_York"),
    "TSEA": ("Seattle", 47.444, -122.314, "America/Los_Angeles"),
    "TDAL": ("Dallas", 32.897, -97.022, "America/Chicago"),
    "TBOS": ("Boston", 42.361, -71.010, "America/New_York"),
    "TLV": ("Las Vegas", 36.072, -115.163, "America/Los_Angeles"),
    "THOU": ("Houston", 29.638, -95.282, "America/Chicago"),
    "TDC": ("Washington DC", 38.848, -77.034, "America/New_York"),
    "TMIN": ("Minneapolis", 44.883, -93.229, "America/Chicago"),
    "TOKC": ("Oklahoma City", 35.389, -97.600, "America/Chicago"),
    "TSATX": ("San Antonio", 29.544, -98.484, "America/Chicago"),
    "TNOLA": ("New Orleans", 29.993, -90.251, "America/Chicago"),
}
MONTHS = {m: i + 1 for i, m in enumerate("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split())}
FORECASTS = "data/weather_forecasts.json"


def fetch(start: str, end: str):
    out = {}
    import time
    d0, d1 = datetime.fromisoformat(start), datetime.fromisoformat(end)
    for key, (name, lat, lon, tz) in CITIES.items():
        h = {"time": [], "temperature_2m_previous_day1": [], "temperature_2m_previous_day2": []}
        a = d0
        while a <= d1:                                   # one month per request, with retries
            b = min(a + timedelta(days=30), d1)
            for attempt in range(8):
                try:
                    r = requests.get("https://previous-runs-api.open-meteo.com/v1/forecast", timeout=120, params=dict(
                        latitude=lat, longitude=lon, start_date=a.date().isoformat(), end_date=b.date().isoformat(), timezone=tz,
                        temperature_unit="fahrenheit", hourly="temperature_2m_previous_day1,temperature_2m_previous_day2"))
                    r.raise_for_status()
                    part = r.json()["hourly"]
                    break
                except (requests.RequestException, KeyError, ValueError) as exc:
                    if attempt == 7:
                        raise
                    time.sleep(3 + 3 * attempt)
            for k in h:
                h[k] += part[k]
            a = b + timedelta(days=1)
            time.sleep(0.5)
        day = defaultdict(lambda: [[], []])
        for t, a, b in zip(h["time"], h["temperature_2m_previous_day1"], h["temperature_2m_previous_day2"]):
            if 6 <= int(t[11:13]) <= 18:
                if a is not None:
                    day[t[:10]][0].append(a)
                if b is not None:
                    day[t[:10]][1].append(b)
        out[key] = {d: [max(v[0]) if len(v[0]) >= 10 else None, max(v[1]) if len(v[1]) >= 10 else None] for d, v in day.items()}
        print(f"  {name}: {sum(v[0] is not None for v in out[key].values())} days", flush=True)
    json.dump(out, open(FORECASTS, "w"))


def parse(row):
    """-> (city key, 'YYYY-MM-DD', lo, hi): YES means lo < true high < hi (continuous bounds)."""
    m = re.match(r"KXHIGH([A-Z]+)-(\d\d)([A-Z]{3})(\d\d)-([BT])([\d.]+)$", row["ticker"])
    if not m or m.group(1) not in CITIES:
        return None
    city, yy, mon, dd, kind, x = m.groups()
    date = f"20{yy}-{MONTHS[mon]:02d}-{dd}"
    x = float(x)
    if kind == "B":                      # B52.5 -> 52 or 53
        return city, date, x - 1.0, x + 1.0
    title = row.get("title") or ""
    if "<" in title:                     # <67 -> 66 or lower
        return city, date, -1e9, x - 0.5
    if ">" in title:                     # >69 -> 70 or higher
        return city, date, x + 0.5, 1e9
    return None


def cdf(z):
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def prob(fc, lo, hi, bias, sigma):
    mu = fc + bias
    return max(1e-4, min(1 - 1e-4, cdf((hi - mu) / sigma) - cdf((lo - mu) / sigma)))


def quote_at(row, ts):
    """First hourly quote at or after ts and before close, with at least 10,000 contracts traded by then."""
    cum = 0.0
    for t, bid, ask, _last, vol in row["candles"]:
        cum += vol or 0.0
        if t >= row["close_ts"]:
            return None
        if t >= ts:
            if t > ts + 6 * 3600:
                return None
            if bid is None or ask is None or not (0 <= bid < ask <= 1) or cum < 10000:   # the data only holds markets that ended above 10,000, so require it up front
                continue
            return t, bid, ask
    return None


def test(data, cut, out, lead):
    fcs = json.load(open(FORECASTS))
    rows = []
    for r in load(data):
        p = parse(r)
        if not p or r.get("result") not in ("yes", "no"):
            continue
        city, date, lo, hi = p
        fc = (fcs.get(city, {}).get(date) or [None, None])[lead - 1]
        if fc is None:
            continue
        rows.append(dict(r=r, city=city, date=date, lo=lo, hi=hi, fc=fc, yes=r["result"] == "yes"))
    train = [x for x in rows if x["date"] < cut]
    valid = [x for x in rows if x["date"] >= cut]
    # fit bias and spread per city on the training months only
    fit = {}
    for city in CITIES:
        tr = [x for x in train if x["city"] == city]
        if len(tr) < 100:
            continue
        best = None
        for b10 in range(-80, 81, 5):
            for s4 in range(4, 41):
                bias, sigma = b10 / 10, s4 / 4
                ll = sum(math.log(prob(x["fc"], x["lo"], x["hi"], bias, sigma) if x["yes"]
                                  else 1 - prob(x["fc"], x["lo"], x["hi"], bias, sigma)) for x in tr)
                if best is None or ll > best[0]:
                    best = (ll, bias, sigma)
        fit[city] = best[1:]
        print(f"  {CITIES[city][0]:<14} fitted on {len(tr):>5} markets: forecast runs {best[1]:+.1f} F off, spread {best[2]:.2f} F", flush=True)
    L = ["# Weather forecast model vs Kalshi daily-high markets", "",
         f"{len(rows):,} daily-high markets in {len(fit)} cities. Forecast: Open-Meteo, issued {lead} day(s) ahead. "
         f"Model fitted on dates before {cut}; everything below is traded on dates from {cut} on, at the first quote after 12:00 UTC "
         "on the day, at the displayed ask plus taker fee, held to settlement.", ""]

    def run(sample, margin, sides=("yes", "no"), pmin=0.0, pmax=1.0):
        trades = []
        for x in sample:
            if x["city"] not in fit:
                continue
            d = datetime.fromisoformat(x["date"]).replace(tzinfo=timezone.utc) + timedelta(hours=12)
            q = quote_at(x["r"], d.timestamp())
            if not q:
                continue
            _t, bid, ask = q
            p = prob(x["fc"], x["lo"], x["hi"], *fit[x["city"]])
            mult = float(x["r"].get("fee_multiplier") or 1)
            for side, price, pm, win in (("yes", ask, p, x["yes"]), ("no", round(1 - bid, 4), 1 - p, not x["yes"])):
                if side not in sides or not (0.02 <= price <= 0.98) or not (pmin <= price <= pmax):
                    continue
                cost = price + fee(price, mult)
                if pm - cost >= margin:
                    trades.append(dict(event=(x["city"], x["date"]), month=x["date"][:7], pnl=(1.0 if win else 0.0) - cost,
                                       cost=cost, side=side, city=x["city"], edge=pm - cost))
        return trades

    def summ(tr):
        ev = defaultdict(float)
        for t in tr:
            ev[t["event"]] += t["pnl"]
        k = len(ev)
        if k < 2:
            return dict(n=len(tr), k=k, roi=0, t=0, win=0, pnl=0)
        m = sum(ev.values()) / k
        var = sum((v - m) ** 2 for v in ev.values()) / (k - 1)
        return dict(n=len(tr), k=k, roi=sum(t["pnl"] for t in tr) / sum(t["cost"] for t in tr) * 100,
                    t=m / math.sqrt(var / k) if var else 0, win=sum(t["pnl"] > 0 for t in tr) / len(tr) * 100,
                    pnl=sum(t["pnl"] for t in tr))

    # does the model know anything the price does not? (calibration on unseen months)
    buckets = defaultdict(lambda: [0, 0, 0.0, 0.0])
    for x in valid:
        if x["city"] not in fit:
            continue
        d = datetime.fromisoformat(x["date"]).replace(tzinfo=timezone.utc) + timedelta(hours=12)
        q = quote_at(x["r"], d.timestamp())
        if not q:
            continue
        mid = (q[1] + q[2]) / 2
        p = prob(x["fc"], x["lo"], x["hi"], *fit[x["city"]])
        g = "model says much higher than price (+15c or more)" if p - mid >= 0.15 else \
            "model says higher (+5 to +15c)" if p - mid >= 0.05 else \
            "model agrees with price (within 5c)" if p - mid > -0.05 else \
            "model says lower (-5 to -15c)" if p - mid > -0.15 else "model says much lower (-15c or more)"
        b = buckets[g]
        b[0] += 1; b[1] += x["yes"]; b[2] += mid; b[3] += p
    L += ["## Who is right when the model and the price disagree? (unseen months)", "",
          "| Situation | Markets | Kalshi price | Model said | What actually happened |", "|---|---|---|---|---|"]
    for g in ("model says much higher than price (+15c or more)", "model says higher (+5 to +15c)", "model agrees with price (within 5c)",
              "model says lower (-5 to -15c)", "model says much lower (-15c or more)"):
        b = buckets.get(g)
        if b and b[0]:
            L.append(f"| {g} | {b[0]:,} | {b[2]/b[0]*100:.0f}% | {b[3]/b[0]*100:.0f}% | {b[1]/b[0]*100:.0f}% |")
            print(f"{g:<50} n={b[0]:>5} price={b[2]/b[0]*100:5.1f}% model={b[3]/b[0]*100:5.1f}% actual={b[1]/b[0]*100:5.1f}%")
    L += ["", "## Trading it", "",
          "| Rule | Period | Trades | Days x cities | Win rate | Return on stake | t | Verdict |", "|---|---|---|---|---|---|---|---|"]
    for name, kw in [("buy when model beats price by 5c+", dict(margin=0.05)),
                     ("buy when model beats price by 10c+", dict(margin=0.10)),
                     ("buy when model beats price by 15c+", dict(margin=0.15)),
                     ("buy when model beats price by 25c+", dict(margin=0.25)),
                     ("10c+, YES side only", dict(margin=0.10, sides=("yes",))),
                     ("10c+, NO side only", dict(margin=0.10, sides=("no",))),
                     ("10c+, price 20-80c only", dict(margin=0.10, pmin=0.20, pmax=0.80))]:
        for label, sample in (("fitted months", train), ("UNSEEN months", valid)):
            s = summ(run(sample, **kw))
            verdict = ""
            if label.startswith("UNSEEN"):
                verdict = "WORKS" if s["t"] > 2 and s["k"] >= 100 else "loses" if s["t"] < -2 else "no edge"
            L.append(f"| {name} | {label} | {s['n']:,} | {s['k']:,} | {s['win']:.1f}% | {s['roi']:+.2f}% | {s['t']:+.1f} | {verdict} |")
            print(f"{name:<36} {label:<14} n={s['n']:>5} days={s['k']:>5} win={s['win']:5.1f}% roi={s['roi']:+7.2f}% t={s['t']:+5.1f} {verdict}")
    if out:
        open(out, "w").write("\n".join(L) + "\n")
        print("->", out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=("fetch", "test"))
    ap.add_argument("--data", default="data/climate_and_weather_2026.jsonl")
    ap.add_argument("--start", default="2026-01-01")
    ap.add_argument("--end", default="2026-12-02")
    ap.add_argument("--cut", default="2026-07-01")
    ap.add_argument("--lead", type=int, default=1, choices=(1, 2))
    ap.add_argument("--out", default="results/weather_model.md")
    a = ap.parse_args()
    if a.cmd == "fetch":
        fetch(a.start, a.end)
    else:
        test(a.data, a.cut, a.out, a.lead)


if __name__ == "__main__":
    main()
