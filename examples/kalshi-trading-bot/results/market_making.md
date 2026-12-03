# Market making on Kalshi sports, replayed on the real trade tape

2,500 game markets, 8,330,552 real trades, 84 markets with only their most recent trades. Bot quotes 1 contract per side each minute, holds at most 3.

| Strategy | Events | Fills | Profit per fill | Total profit | Return on money tied up | Events profitable | t | Verdict |
|---|---|---|---|---|---|---|---|---|
| FAST bot: join best bid and ask, front of queue (best case) | 2,379 | 222,449 | -0.39c | $-859.29 | -16.59% | 44% | -14.9 | loses |
| FAST bot: join best bid and ask, back of queue (worst case) | 2,363 | 115,278 | -1.74c | $-2,001.29 | -39.87% | 29% | -34.2 | loses |
| FAST bot: quote 1c inside the spread | 2,337 | 105,067 | -1.29c | $-1,350.83 | -28.89% | 32% | -26.9 | loses |
| FAST bot: inside, spread 4c or wider | 2,298 | 78,598 | -1.21c | $-952.86 | -21.56% | 37% | -19.9 | loses |
| FAST bot: front of queue, spread 2c or wider | 2,358 | 133,830 | -0.53c | $-711.64 | -14.38% | 43% | -13.6 | loses |
| FAST bot: front of queue, pre-game only | 897 | 21,586 | +0.18c | $38.60 | +3.22% | 55% | +1.2 | no edge |
| FAST bot: front of queue, in-game only | 2,351 | 202,022 | -0.44c | $-896.13 | -17.61% | 43% | -16.0 | loses |
| FAST bot: front of queue, prices 20-80c | 2,053 | 143,010 | -0.58c | $-833.97 | -21.96% | 38% | -16.2 | loses |
| FAST bot: front of queue, hold at most 1 | 2,379 | 208,379 | -0.25c | $-519.75 | -25.13% | 35% | -17.5 | loses |
| FAST bot: front of queue, buy side only | 2,352 | 6,922 | +5.84c | $404.05 | +8.29% | 48% | +6.4 | WORKS |
| FAST bot: front of queue, sell side only | 2,357 | 6,980 | -7.39c | $-516.16 | -9.14% | 52% | -8.0 | loses |
| join the best bid and ask, front of queue (best case) | 2,373 | 167,325 | -1.80c | $-3,007.54 | -56.88% | 20% | -46.4 | loses |
| join the best bid and ask, back of queue (worst case) | 2,361 | 105,753 | -3.35c | $-3,537.80 | -70.21% | 12% | -52.5 | loses |
| quote 1c inside the spread (first in line) | 2,100 | 24,966 | -4.29c | $-1,070.47 | -31.55% | 34% | -24.6 | loses |
| inside, only when spread is 4c or wider | 1,848 | 15,699 | -4.83c | $-758.43 | -28.19% | 36% | -19.2 | loses |
| inside, only when spread is 6c or wider | 1,267 | 6,915 | -5.94c | $-410.67 | -24.63% | 38% | -12.9 | loses |
| inside, prices 20-80c only | 1,789 | 17,807 | -4.96c | $-883.40 | -34.16% | 32% | -22.4 | loses |
| inside, more than 3h before close (pre-game) | 441 | 1,628 | -2.10c | $-34.23 | -5.75% | 56% | -1.7 | no edge |
| inside, last 3h (in-game) | 2,085 | 23,966 | -4.55c | $-1,089.28 | -33.06% | 33% | -25.3 | loses |
| inside, buy side only | 1,828 | 4,471 | +4.99c | $222.93 | +7.98% | 49% | +4.6 | WORKS |
| inside, sell side only | 2,004 | 5,359 | -11.87c | $-635.99 | -16.36% | 47% | -11.6 | loses |
| inside, hold at most 1 contract | 2,100 | 20,050 | -3.24c | $-650.07 | -42.52% | 25% | -32.5 | loses |
| join front of queue, spread 2c or wider | 2,301 | 40,519 | -3.09c | $-1,251.19 | -28.95% | 35% | -26.0 | loses |
| join front of queue, pre-game only | 1,724 | 14,332 | -1.58c | $-227.15 | -8.37% | 53% | -4.7 | loses |
| join front of queue, in-game only | 2,362 | 156,908 | -1.91c | $-2,999.17 | -57.31% | 19% | -47.0 | loses |
| join front of queue, prices 20-80c only | 2,075 | 108,353 | -2.23c | $-2,416.12 | -60.56% | 17% | -45.3 | loses |
| join back of queue, pre-game only | 836 | 4,225 | -1.87c | $-79.22 | -7.96% | 51% | -3.0 | loses |

## By league: FAST bot: join best bid and ask, front of queue (best case)

| League | Events | Fills | Profit per fill | Total profit | t |
|---|---|---|---|---|---|
| KXNBAGAME | 40 | 6,589 | +0.18c | $11.95 | +2.4 |
| KXNHLGAME | 45 | 7,629 | +0.08c | $5.87 | +0.7 |
| KXWT20MATCH | 30 | 2,815 | -0.05c | $-1.49 | -0.3 |
| KXT20MATCH | 21 | 3,157 | -0.17c | $-5.34 | -0.8 |
| KXATPCHALLENGERMATCH | 209 | 26,219 | -0.06c | $-15.05 | -0.9 |
| KXESOCCERGAME | 47 | 402 | -1.80c | $-7.23 | -1.1 |
| KXNCAAFGAME | 88 | 13,575 | -0.09c | $-12.65 | -1.2 |
| KXDOTA2GAME | 21 | 1,642 | -0.38c | $-6.21 | -1.4 |
| KXEFLL1GAME | 20 | 918 | -1.34c | $-12.31 | -2.3 |
| KXLIGAPROMATCH | 74 | 897 | -2.47c | $-22.20 | -2.4 |
| KXWTACHALLENGERMATCH | 26 | 3,140 | -0.43c | $-13.39 | -2.4 |
| KXNCAAWBGAME | 176 | 9,900 | -0.37c | $-36.20 | -2.7 |
| KXCS2GAME | 98 | 9,222 | -0.55c | $-50.98 | -3.8 |
| KXITFMATCH | 250 | 28,610 | -0.46c | $-132.94 | -6.5 |
| KXNCAAMBGAME | 234 | 29,538 | -0.42c | $-125.21 | -6.8 |
| KXITFWMATCH | 247 | 21,925 | -0.68c | $-148.38 | -8.2 |
| KXEBASKETBALLGAME | 136 | 3,154 | -3.13c | $-98.68 | -8.5 |

## By league: FAST bot: join best bid and ask, back of queue (worst case)

| League | Events | Fills | Profit per fill | Total profit | t |
|---|---|---|---|---|---|
| KXESOCCERGAME | 47 | 304 | -3.68c | $-11.20 | -1.8 |
| KXEFLL1GAME | 20 | 405 | -3.23c | $-13.09 | -2.2 |
| KXNHLGAME | 45 | 1,911 | -1.00c | $-19.18 | -2.4 |
| KXT20MATCH | 21 | 1,648 | -1.05c | $-17.35 | -2.6 |
| KXWT20MATCH | 30 | 1,624 | -0.85c | $-13.76 | -2.7 |
| KXNBAGAME | 40 | 2,638 | -0.78c | $-20.49 | -2.9 |
| KXLIGAPROMATCH | 74 | 643 | -4.82c | $-30.97 | -3.3 |
| KXDOTA2GAME | 21 | 912 | -1.62c | $-14.75 | -3.3 |
| KXWTACHALLENGERMATCH | 25 | 1,900 | -1.63c | $-30.89 | -5.1 |
| KXNCAAWBGAME | 174 | 6,275 | -1.53c | $-95.85 | -6.6 |
| KXNCAAFGAME | 88 | 5,668 | -1.34c | $-75.71 | -7.0 |
| KXCS2GAME | 98 | 5,522 | -2.28c | $-125.86 | -10.0 |
| KXATPCHALLENGERMATCH | 207 | 14,928 | -1.16c | $-173.85 | -10.1 |
| KXEBASKETBALLGAME | 136 | 2,202 | -5.80c | $-127.75 | -10.6 |
| KXITFWMATCH | 244 | 14,715 | -1.67c | $-246.43 | -11.8 |
| KXITFMATCH | 250 | 18,056 | -1.50c | $-270.49 | -12.7 |
| KXNCAAMBGAME | 231 | 15,918 | -1.79c | $-285.42 | -15.6 |

## By league: FAST bot: quote 1c inside the spread

| League | Events | Fills | Profit per fill | Total profit | t |
|---|---|---|---|---|---|
| KXESOCCERGAME | 47 | 365 | -1.29c | $-4.71 | -0.7 |
| KXNHLGAME | 45 | 1,518 | -0.32c | $-4.90 | -0.9 |
| KXWT20MATCH | 30 | 1,663 | -0.41c | $-6.86 | -1.6 |
| KXDOTA2GAME | 21 | 910 | -0.75c | $-6.87 | -1.6 |
| KXT20MATCH | 21 | 1,470 | -0.71c | $-10.41 | -2.0 |
| KXEFLL1GAME | 20 | 353 | -3.50c | $-12.35 | -2.3 |
| KXNBAGAME | 40 | 1,543 | -0.86c | $-13.20 | -2.3 |
| KXLIGAPROMATCH | 74 | 777 | -2.94c | $-22.87 | -2.5 |
| KXNCAAFGAME | 88 | 5,256 | -0.77c | $-40.70 | -4.2 |
| KXNCAAWBGAME | 171 | 7,085 | -0.80c | $-56.73 | -4.8 |
| KXWTACHALLENGERMATCH | 25 | 1,606 | -1.54c | $-24.67 | -5.2 |
| KXCS2GAME | 98 | 6,441 | -1.33c | $-85.45 | -8.0 |
| KXATPCHALLENGERMATCH | 207 | 12,717 | -1.03c | $-131.12 | -9.1 |
| KXEBASKETBALLGAME | 136 | 2,770 | -3.42c | $-94.66 | -9.2 |
| KXITFWMATCH | 236 | 13,246 | -1.52c | $-200.68 | -11.2 |
| KXITFMATCH | 243 | 16,069 | -1.31c | $-210.60 | -11.9 |
| KXNCAAMBGAME | 225 | 13,045 | -1.41c | $-183.86 | -11.9 |
