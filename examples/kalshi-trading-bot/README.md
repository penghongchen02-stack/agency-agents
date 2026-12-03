# Kalshi trading bot

A research-first trading bot for [Kalshi](https://kalshi.com) built on real exchange data:
a collector for settled markets, backtesters for ~65 strategy variants, a live arbitrage
scanner, and a trading loop that paper trades by default.

**Read this first:** on the data tested, almost nothing beats Kalshi's fee and spread.
One narrow rule (weather favorites) looks positive and is the bot's default so it can be
paper traded. Nothing here is proof of future profit.

## Quick start

```bash
pip install -r requirements.txt
python -m kalshi_bot.collect --days 12 --min-volume 10000   # real settled markets + hourly quotes
python -m kalshi_bot.lab --by-category                      # ~40 strategy variants
python -m kalshi_bot.ingame collect && python -m kalshi_bot.ingame test   # 25 in-game plans, 1-minute quotes
python -m kalshi_bot.arb                                    # live multi-outcome arbitrage scan
python -m kalshi_bot.backtest run                           # the bot's configured rule
python -m kalshi_bot.bot                                    # paper trade on live data
python -m pytest -q tests
```

Market data needs no account. The collector is slow (Kalshi settles 100k+ markets a day);
run several windows in parallel with `--end-days-ago` and concatenate the files.

## What the data says

76,653 settled markets (21 Nov - 2 Dec 2026, 10k+ contracts traded each), entries at the
displayed ask on hourly snapshots, taker fee included, held to settlement.

| Strategy | Per contract | Return on stake |
|---|---|---|
| Underdog 2-5c | -1.3c | -39.8% |
| Underdog 5-15c | -1.5c | -15.6% |
| Underdog 15-30c | -2.0c | -8.5% |
| Toss-up 45-55c | -2.7c | -5.4% |
| Favorite 70-85c | -1.5c | -1.9% |
| Favorite 92-97c | -0.8c | -0.9% |
| Favorite 97-99c | -0.25c | -0.25% |
| Buy both sides of one market | -3.7c | -3.5% |
| Buy both outcomes of a 2-market event | -4.2c | -4.1% |
| Follow a 10c hourly move | -2.5c | -3.6% |
| Fade a 10c hourly move | -1.4c | -4.1% |

The pattern is the classic favorite-longshot bias: the cheaper the contract, the worse the
bet. Stops, take-profits and resting-order variants were all worse than simply holding.

**In-game "back both sides, add to the leader"** (4,495 games, 1-minute quotes): all 25
staking plans lose 1.5-11% of money staked. A team first reaching 70c wins 68.3% of the
time but costs 73.1c with the fee, so adding to the leader buys a fairly priced bet plus
costs. Adding to the *loser* was the least bad (-1.6%, not distinguishable from zero).

**Arbitrage** (`kalshi_bot.arb`, 11,488 mutually exclusive events): zero risk-free
buy-all-NO opportunities. Events where every YES together costs under $1 exist, but their
outcome lists are not exhaustive, so they are not arbitrage.

**The one lead:** weather favorites at 90-98c with a 1c spread: +4.0c per contract (+4.2%),
178 wins in 179 trades across 57 events, positive in both halves. Politics favorites show a
similar but thinner result (88-95 trades). These were found after roughly 400
strategy-by-category tests, so some lucky hits are expected; one losing trade costs about
24 winners. Paper trade it before risking money.

## Method notes

- Volume filters use contracts traded *up to the entry*, not the final total. Filtering on
  final volume leaks outcomes (upsets attract trading) and produced a fake +60% return on
  longshots in an early run.
- Standard errors are clustered by event, and every strategy is checked in both halves of
  the period.
- Fill assumptions: taker orders at the displayed quote, no size limit. The maker tests use
  a pessimistic fill model and are a lower bound.
- About 12 days of data. Seasonal effects are not covered.

## Trading

`python -m kalshi_bot.bot` scans every open market (about 150k, ~40s), applies the rule in
`kalshi_bot/config.py`, re-checks the live order book, and records simulated fills at the
real ask capped by displayed size. State is kept in `data/paper_state.json`. Risk limits
(stake, per-event cap, total exposure) are in `config.py`.

`--live` sends real fill-or-kill limit orders and needs `KALSHI_API_KEY_ID` and
`KALSHI_PRIVATE_KEY_PATH`. **The live order path has not been run against a real account**;
try it with `--demo` and small size first. Never commit your key (`*.pem` is git-ignored).

This is research code, not financial advice. Check that event-contract trading is legal
where you live.
