"""The rule the bot trades.

Of ~40 strategy variants tested in `kalshi_bot.lab`, none showed an edge across
all markets. The one lead worth forward-testing is below: weather favorites at
90-98c with a 1c spread (+4.4c/contract on 100 trades over 31 events, positive
in both halves of the sample). That is a small sample found after many tests,
so treat it as a hypothesis to paper trade, not as proof of profit.
"""
from .strategy import Rule

RULE = Rule(lo=0.90, hi=0.98, max_spread=0.01, categories=("Climate and Weather",),
            name="weather favorite 90-98c, 1c spread")

# Risk limits (dollars unless noted).
LIMITS = {
    "stake": 20.0,               # max cost per position
    "max_per_event": 20.0,       # legs of one event are correlated: cap them together
    "max_total_exposure": 0.5,   # fraction of equity that may be at risk at once
    "max_positions": 60,
    "min_volume": 10_000,        # contracts traded; matches the backtest universe
}
