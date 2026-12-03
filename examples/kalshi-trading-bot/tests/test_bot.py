import json

from kalshi_bot.backtest import simulate, stats
from kalshi_bot.broker import PaperBroker
from kalshi_bot.fees import buy_cost, sell_proceeds, taker_fee, taker_fee_per_contract
from kalshi_bot.strategy import Rule, decide


def test_fee_matches_kalshi_docs_example():
    # docs.kalshi.com fee_rounding: 1 contract at $0.055 -> model fee $0.00363825,
    # trade fee $0.003639; an FCM (1c) account is debited $0.06, a direct one $0.0587.
    assert abs(taker_fee_per_contract(0.055) - 0.00363825) < 1e-12
    assert buy_cost(0.055, 1, precision=0.01) == 0.06
    assert buy_cost(0.055, 1) == 0.0587
    assert buy_cost(0.50, 100) == 51.75                    # 50 + 0.07*100*.25
    assert sell_proceeds(0.50, 100) == 48.25
    assert abs(taker_fee(0.50, 1) - 0.0175) < 1e-9         # direct members: no cent round-up
    assert abs(taker_fee(0.50, 1, precision=0.01) - 0.02) < 1e-9


def test_decide_picks_favorite_side():
    rule = Rule(lo=0.90, hi=0.97, max_spread=0.03)
    assert decide(rule, 0.92, 0.94).side == "yes"
    s = decide(rule, 0.05, 0.07)                 # NO costs 1 - 0.05 = 0.95
    assert s.side == "no" and abs(s.price - 0.95) < 1e-9
    assert decide(rule, 0.50, 0.52) is None      # no favorite
    assert decide(rule, 0.88, 0.94) is None      # spread too wide
    assert decide(rule, None, 0.94) is None
    assert decide(rule, 0.0, 0.94) is None       # empty bid side


def test_decide_filters():
    rule = Rule(categories=("Sports",), exclude_series=("KXBAD",), max_hours_to_close=24)
    assert decide(rule, 0.92, 0.94, category="Crypto") is None
    assert decide(rule, 0.92, 0.94, category="Sports", series="KXBAD") is None
    assert decide(rule, 0.92, 0.94, category="Sports", hours_to_close=48) is None
    assert decide(rule, 0.92, 0.94, category="Sports", hours_to_close=2) is not None


def _row(result, candles, close_ts=10_000):
    return {"ticker": "T", "event_ticker": "E", "series": "S", "category": "Sports", "result": result,
            "close_ts": close_ts, "sched_ts": close_ts, "fee_multiplier": 1, "candles": candles}


def test_simulate_first_touch_and_no_lookahead():
    rule = Rule(lo=0.90, hi=0.97, max_spread=0.03)
    t = simulate(_row("yes", [[1000, 0.5, 0.52, None, 20000], [2000, 0.92, 0.94, None, 0], [3000, 0.95, 0.96, None, 0]]), rule)
    assert t["ts"] == 2000 and t["win"] and abs(t["pnl"] - (1 - 0.94 - 0.07 * 0.94 * 0.06)) < 1e-9
    # A qualifying quote at/after the close must not be traded.
    assert simulate(_row("yes", [[10_000, 0.92, 0.94, None, 20000]]), rule) is None
    lose = simulate(_row("no", [[2000, 0.92, 0.94, None, 20000]]), rule)
    assert not lose["win"] and lose["pnl"] < -0.94


def test_simulate_volume_filter_is_point_in_time():
    rule = Rule(lo=0.90, hi=0.97, max_spread=0.03)
    # Volume arrives only after the qualifying quote: must not trade on the early one.
    row = _row("yes", [[1000, 0.92, 0.94, None, 50], [2000, 0.5, 0.52, None, 50000], [3000, 0.93, 0.95, None, 0]])
    assert simulate(row, rule)["ts"] == 3000


def test_stats_clusters_by_event():
    trades = [{"event": "A", "pnl": 0.05, "win": True, "price": 0.94, "fee": 0.004},
              {"event": "A", "pnl": 0.05, "win": True, "price": 0.94, "fee": 0.004},
              {"event": "B", "pnl": -0.95, "win": False, "price": 0.94, "fee": 0.004}]
    s = stats(trades)
    assert s["n"] == 3 and s["events"] == 2 and s["se_c"] > 0


def test_paper_broker_roundtrip(tmp_path):
    path = str(tmp_path / "state.json")
    b = PaperBroker(path, 100.0)
    assert b.buy("T", "yes", 10, 0.94, {"event": "E"}) == 10
    assert abs(b.cash - (100 - 9.4395)) < 1e-9             # 9.4 + fee 0.03948 -> $0.0001 grid
    assert b.buy("U", "yes", 1000, 0.94, {"event": "E"}) == 0   # cannot afford
    pnl = PaperBroker(path).settle("T", "yes")                 # state survives a restart
    assert abs(pnl - (10 - 9.4395)) < 1e-9
    assert json.load(open(path))["positions"] == {}
