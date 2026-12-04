# Digging into aaaa298: what is his edge?

21,425 buys, $8,769,761. Real start and map-end times from Polymarket.

## 1. When he bets, and where the profit comes from

Profit is split in two: what the price did in the first 5 minutes after his buy (news he had early), and what happened after that until the end (being right about the game).

| When | Buys | Share of money | Avg price | Return | Profit | t | of which first 5 min | of which after 5 min |
|---|---|---|---|---|---|---|---|---|
| 1 before the match starts | 305 | 4% | 53c | -6.8% | $-23,673 | -0.7 | $10,327 | $-34,000 |
| 2 map market, earlier map still playing | 2,795 | 12% | 52c | +13.4% | $139,451 | +2.3 | $64,982 | $74,469 |
| 3 map market, this map playing | 8,735 | 39% | 52c | +10.2% | $352,340 | +4.7 | $197,499 | $154,841 |
| 4 match market, a map playing | 8,699 | 40% | 53c | +4.4% | $155,053 | +2.4 | $143,610 | $11,443 |
| 6 match market, break between maps | 891 | 5% | 55c | -10.6% | $-42,692 | -1.3 | $9,151 | $-51,844 |
| ALL | 21,425 | 100% | 53c | +6.6% | $580,478 | +4.7 | $425,569 | $154,909 |

## 2. Kalshi price of his team around each buy (cents, 0 = two seconds before he buys)

| When | -120s | -60s | -30s | -10s | -5s | +0s | +2s | +5s | +10s | +30s | +60s | +120s | +300s | +900s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 before the match starts | -0.6 | -0.8 | -0.8 | -0.8 | -0.8 | +0.4 | +0.7 | +1.1 | +1.6 | +1.7 | +2.1 | +3.0 | +2.2 | -0.9 |
| 2 map market, earlier map still playing | -0.8 | -0.6 | -0.5 | -0.5 | -0.4 | +0.4 | +0.7 | +1.0 | +1.2 | +2.1 | +2.8 | +3.5 | +3.1 | +2.3 |
| 3 map market, this map playing | -2.3 | -1.6 | -1.4 | -1.0 | -0.8 | +0.6 | +0.9 | +1.4 | +1.9 | +3.1 | +3.8 | +4.6 | +4.9 | +3.0 |
| 4 match market, a map playing | -2.0 | -1.2 | -0.9 | -0.8 | -0.5 | +0.6 | +1.0 | +1.3 | +1.6 | +2.3 | +2.6 | +2.8 | +3.0 | +2.0 |
| 6 match market, break between maps | -1.2 | -0.8 | -0.8 | -0.5 | -0.5 | +0.5 | +0.9 | +1.1 | +1.5 | +2.3 | +2.7 | +2.8 | +1.9 | +2.6 |
| ALL | -1.9 | -1.3 | -1.0 | -0.8 | -0.6 | +0.6 | +0.9 | +1.3 | +1.7 | +2.6 | +3.1 | +3.6 | +3.7 | +2.3 |

(Weighted by dollars. A rise before 0 means the market was already moving; a rise after 0 means he was early.)

## 3. Rhythm inside one market

Time between one buy and the next: same second 0%, 1-10s 18%, 10-60s 29%, 1-3 min 29%, 3-10 min 19%, 10 min+ 5%

## 4. When he switches to the other team

| | Switches | Old team's price change since his last buy of it | New team: win rate | New team: return |
|---|---|---|---|---|
| old team fell 10c+ | 361 (6%) | -17.5c | 70% | +2.8% |
| old team fell 3-10c | 594 (10%) | -5.9c | 59% | -8.1% |
| about flat | 2,434 (40%) | +0.3c | 54% | +11.5% |
| old team rose 3-10c | 1,670 (28%) | +5.9c | 47% | +11.2% |
| old team rose 10c+ | 996 (16%) | +17.3c | 41% | +10.2% |

## 5. Where his money ends up in each market

- Markets: 766. Profitable: 489 (64%).
- Average win $2,621; average loss $-2,532.
- Shares held on the winner vs the loser at the end: 1.29 to 1.

## 6. The crowd on Polymarket (his last 160 map markets, every taker trade)

- He is typically 6% of all taker volume in a market.
- His price vs the last trade in the 30s before him: typical +1.0c (paid 2c+ more than the last trade 29% of the time, 2c+ less 0%).

Other wallets trading the same direction within 10 seconds of his 43 bursts:

| Wallet | Total taker volume in these markets | Times with him | Same direction | Usually before him | Same second | After him |
|---|---|---|---|---|---|---|
| BackTestNeverAgain | $527 | 68 | 60% | 2 | 3 | 5 |
| 0x2a9557920e08d132cd8bBFBCac8eB78F1ab42D3e-1775325101698 | $24 | 21 | 95% | 0 | 0 | 17 |
| 0x1E3bB7DEf89B002D45FD86D37F35918c2618e232-1747406253166 | $692 | 19 | 100% | 0 | 0 | 17 |
| 0xD9E0AACa471f48F91A26E8669A805f2 | $17,154 | 17 | 88% | 3 | 2 | 6 |
| 0xB8eE94bD599A92D4747DdA5f3bc6D2B243349e81-1765943326811 | $230 | 15 | 73% | 0 | 4 | 4 |
| TommyLeePeeca | $2,943 | 14 | 86% | 3 | 4 | 1 |
| Absing | $300 | 14 | 79% | 0 | 2 | 9 |
| MaxFomo | $300 | 14 | 79% | 0 | 2 | 9 |
| Donkoo | $286 | 13 | 85% | 0 | 3 | 7 |
| 0xf4fa5f83 | $57 | 13 | 23% | 0 | 0 | 3 |
| 9969639 | $12,448 | 13 | 31% | 0 | 2 | 2 |
| grandculp | $477 | 11 | 100% | 0 | 4 | 2 |
| PLEASEGOGOGO | $1,277 | 10 | 60% | 2 | 0 | 3 |
| yanchao544 | $80 | 9 | 33% | 0 | 0 | 1 |
| rookie3 | $8,952 | 8 | 25% | 1 | 0 | 1 |

