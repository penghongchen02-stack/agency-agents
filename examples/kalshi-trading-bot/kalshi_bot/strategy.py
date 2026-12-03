"""Entry rule shared by the backtester and the live/paper bot.

The rule is a pure function of a quote snapshot, so the exact same code decides
trades on historical candles and on the live order book.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .fees import taker_fee_per_contract


@dataclass
class Rule:
    """Buy the side whose ask sits inside [lo, hi] and hold to settlement."""
    lo: float = 0.90
    hi: float = 0.97
    max_spread: float = 0.03
    categories: tuple[str, ...] = ()          # empty = all categories
    exclude_series: tuple[str, ...] = ()
    min_hours_to_close: float = 0.0           # uses the *scheduled* close, known in advance
    max_hours_to_close: float = 1e9
    sides: tuple[str, ...] = ("yes", "no")
    name: str = field(default="favorite", compare=False)


@dataclass
class Signal:
    side: str        # 'yes' or 'no'
    price: float     # ask we would pay, dollars
    fee: float       # per-contract taker fee, dollars


def decide(rule: Rule, yes_bid: float | None, yes_ask: float | None, *, category: str | None = None,
           series: str | None = None, hours_to_close: float | None = None,
           fee_multiplier: float = 1.0) -> Signal | None:
    """Return a Signal if this quote satisfies the rule, else None."""
    if yes_bid is None or yes_ask is None or not (0 < yes_bid < yes_ask < 1):
        return None
    if rule.categories and category not in rule.categories:
        return None
    if series in rule.exclude_series:
        return None
    if hours_to_close is not None and not (rule.min_hours_to_close <= hours_to_close <= rule.max_hours_to_close):
        return None
    if yes_ask - yes_bid > rule.max_spread + 1e-9:
        return None
    # Buying NO costs 1 - yes_bid. At most one side can be a favorite.
    for side, ask in (("yes", yes_ask), ("no", round(1 - yes_bid, 4))):
        if side in rule.sides and rule.lo - 1e-9 <= ask <= rule.hi + 1e-9:
            return Signal(side, ask, taker_fee_per_contract(ask, fee_multiplier or 1.0))
    return None
