"""Kalshi fee model, following Kalshi's published rules.

Model fee (fee schedule, confirmed by the worked example in the API docs' "Fee
Rounding" page):   fee = rate * multiplier * contracts * P * (1 - P)
    taker rate 0.07; maker rate 0.0175 on 'quadratic_with_maker_fees' series
    (0.035 on 'quadratic_with_combo_maker_fees'), otherwise makers pay nothing.
    `multiplier` is the series' `fee_multiplier` from GET /series/{ticker}.

Rounding (docs.kalshi.com/getting_started/fee_rounding):
    trade fee = model fee rounded UP to $0.000001;
    the balance change (cost + fee) is then rounded against the user to the
    account's precision: $0.0001 for direct members (accounts opened on
    kalshi.com / the app), $0.01 for accounts cleared through an FCM.
There is no fee on settlement.
"""
import math

TAKER_RATE = 0.07
MAKER_RATE = 0.0175
MAKER_RATES = {"quadratic_with_maker_fees": 0.0175, "quadratic_with_combo_maker_fees": 0.035}
DIRECT_PRECISION = 0.0001
FCM_PRECISION = 0.01


def _ceil(x: float, step: float) -> float:
    return math.ceil(round(x / step, 6) - 1e-9) * step


def taker_fee_per_contract(price: float, multiplier: float = 1.0) -> float:
    """Unrounded per-contract model fee (use for per-contract expectancy)."""
    return TAKER_RATE * multiplier * price * (1.0 - price)


def buy_cost(price: float, contracts: float, multiplier: float = 1.0, precision: float = DIRECT_PRECISION,
             rate: float = TAKER_RATE) -> float:
    """Exact dollars debited for one fill buying `contracts` at `price`, fee included."""
    trade_fee = _ceil(rate * multiplier * contracts * price * (1.0 - price), 1e-6)
    return round(_ceil(contracts * price + trade_fee, precision), 6)


def sell_proceeds(price: float, contracts: float, multiplier: float = 1.0, precision: float = DIRECT_PRECISION,
                  rate: float = TAKER_RATE) -> float:
    """Exact dollars credited for one fill selling `contracts` at `price`, net of fee."""
    trade_fee = _ceil(rate * multiplier * contracts * price * (1.0 - price), 1e-6)
    return round(math.floor(round((contracts * price - trade_fee) / precision, 6) + 1e-9) * precision, 6)


def taker_fee(price: float, contracts: float = 1.0, multiplier: float = 1.0,
              precision: float = DIRECT_PRECISION) -> float:
    """Net fee paid on a taker buy: exact debit minus the contracts' cost."""
    return round(buy_cost(price, contracts, multiplier, precision) - contracts * price, 6)
