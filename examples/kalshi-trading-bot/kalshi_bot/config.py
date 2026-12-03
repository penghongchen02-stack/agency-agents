"""The rule the bot trades. Tuned on real settled-market data (see README)."""
from .strategy import Rule

RULE = Rule()

# Risk limits (dollars unless noted).
LIMITS = {
    "stake": 20.0,               # max cost per position
    "max_per_event": 20.0,       # legs of one event are correlated: cap them together
    "max_total_exposure": 0.5,   # fraction of equity that may be at risk at once
    "max_positions": 60,
    "min_volume": 10_000,        # contracts traded; matches the backtest universe
}
