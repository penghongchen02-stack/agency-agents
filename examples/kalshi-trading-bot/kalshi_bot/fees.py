"""Kalshi fee model.

Taker fee = ceil_to_cent(0.07 * multiplier * contracts * P * (1 - P)).
Series with fee_type 'quadratic_with_maker_fees' also charge makers (0.0175).
"""
import math

TAKER_RATE = 0.07
MAKER_RATE = 0.0175


def taker_fee(price: float, contracts: float = 1.0, multiplier: float = 1.0) -> float:
    """Total taker fee in dollars for `contracts` bought at `price` (0-1)."""
    raw = TAKER_RATE * multiplier * contracts * price * (1.0 - price)
    return math.ceil(raw * 100 - 1e-9) / 100


def taker_fee_per_contract(price: float, multiplier: float = 1.0) -> float:
    """Unrounded per-contract fee: the right number for large-order expectancy."""
    return TAKER_RATE * multiplier * price * (1.0 - price)
