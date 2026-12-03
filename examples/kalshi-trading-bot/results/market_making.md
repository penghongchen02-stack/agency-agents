# Market making on Kalshi sports, replayed on the real trade tape

2,500 complete games (every side of each game), 5,585 markets, 15,854,504 real trades, 134 markets with only their most recent trades. Bot quotes 1 contract per side each minute, holds at most 3.

| Strategy | Events | Fills | Profit per fill | Total profit | Return on money tied up | Events profitable | t | Verdict |
|---|---|---|---|---|---|---|---|---|
| FAST bot: join best bid and ask, front of queue (best case) | 2,393 | 466,474 | -0.29c | $-1,358.95 | -11.99% | 33% | -18.4 | loses |
| FAST bot: join best bid and ask, back of queue (worst case) | 2,386 | 233,702 | -1.54c | $-3,599.79 | -33.61% | 11% | -46.6 | loses |
| FAST bot: quote 1c inside the spread | 2,362 | 212,656 | -1.14c | $-2,415.96 | -24.29% | 21% | -32.5 | loses |
| FAST bot: inside, spread 4c or wider | 2,334 | 159,300 | -1.03c | $-1,645.74 | -17.67% | 26% | -23.9 | loses |
| FAST bot: front of queue, spread 2c or wider | 2,378 | 271,808 | -0.40c | $-1,086.56 | -10.21% | 35% | -15.5 | loses |
| FAST bot: front of queue, pre-game only | 1,160 | 52,467 | +0.10c | $53.20 | +2.15% | 52% | +1.3 | no edge |
| FAST bot: front of queue, in-game only | 2,360 | 416,512 | -0.34c | $-1,434.34 | -12.87% | 32% | -21.8 | loses |
| FAST bot: front of queue, prices 20-80c | 2,129 | 296,909 | -0.43c | $-1,270.39 | -15.15% | 28% | -20.5 | loses |
| FAST bot: front of queue, hold at most 1 | 2,393 | 435,368 | -0.25c | $-1,068.78 | -23.23% | 29% | -18.7 | loses |
| FAST bot: front of queue, buy side only | 2,385 | 15,359 | -0.92c | $-141.15 | -1.30% | 41% | -8.4 | loses |
| FAST bot: front of queue, sell side only | 2,377 | 15,521 | -0.31c | $-47.76 | -0.39% | 54% | -3.2 | loses |
| SLOW bot: join the best bid and ask, front of queue (best case) | 2,373 | 167,325 | -1.80c | $-3,007.54 | -56.88% | 20% | -46.4 | loses |
| SLOW bot: join the best bid and ask, back of queue (worst case) | 2,361 | 105,753 | -3.35c | $-3,537.80 | -70.21% | 12% | -52.5 | loses |
| SLOW bot: quote 1c inside the spread (first in line) | 2,100 | 24,966 | -4.29c | $-1,070.47 | -31.55% | 34% | -24.6 | loses |
| SLOW bot: inside, only when spread is 4c or wider | 1,848 | 15,699 | -4.83c | $-758.43 | -28.19% | 36% | -19.2 | loses |
| SLOW bot: inside, only when spread is 6c or wider | 1,267 | 6,915 | -5.94c | $-410.67 | -24.63% | 38% | -12.9 | loses |
| SLOW bot: inside, prices 20-80c only | 1,789 | 17,807 | -4.96c | $-883.40 | -34.16% | 32% | -22.4 | loses |
| SLOW bot: inside, more than 3h before close (pre-game) | 441 | 1,628 | -2.10c | $-34.23 | -5.75% | 56% | -1.7 | no edge |
| SLOW bot: inside, last 3h (in-game) | 2,085 | 23,966 | -4.55c | $-1,089.28 | -33.06% | 33% | -25.3 | loses |
| SLOW bot: inside, buy side only | 1,828 | 4,471 | +4.99c | $222.93 | +7.98% | 49% | +4.6 | WORKS |
| SLOW bot: inside, sell side only | 2,004 | 5,359 | -11.87c | $-635.99 | -16.36% | 47% | -11.6 | loses |
| SLOW bot: inside, hold at most 1 contract | 2,100 | 20,050 | -3.24c | $-650.07 | -42.52% | 25% | -32.5 | loses |
| SLOW bot: join front of queue, spread 2c or wider | 2,301 | 40,519 | -3.09c | $-1,251.19 | -28.95% | 35% | -26.0 | loses |
| SLOW bot: join front of queue, pre-game only | 1,724 | 14,332 | -1.58c | $-227.15 | -8.37% | 53% | -4.7 | loses |
| SLOW bot: join front of queue, in-game only | 2,362 | 156,908 | -1.91c | $-2,999.17 | -57.31% | 19% | -47.0 | loses |
| SLOW bot: join front of queue, prices 20-80c only | 2,075 | 108,353 | -2.23c | $-2,416.12 | -60.56% | 17% | -45.3 | loses |
| SLOW bot: join back of queue, pre-game only | 836 | 4,225 | -1.87c | $-79.22 | -7.96% | 51% | -3.0 | loses |

## By league: FAST bot: join best bid and ask, front of queue (best case)

| League | Events | Fills | Profit per fill | Total profit | t |
|---|---|---|---|---|---|
| KXNBAGAME | 40 | 19,806 | +0.08c | $15.54 | +2.0 |
| KXEFLL1GAME | 20 | 1,937 | -0.06c | $-1.20 | -0.1 |
| KXESOCCERGAME | 47 | 1,124 | -0.16c | $-1.80 | -0.3 |
| KXWT20MATCH | 30 | 5,403 | -0.11c | $-6.17 | -1.4 |
| KXNCAAFGAME | 88 | 28,345 | -0.09c | $-24.80 | -1.9 |
| KXT20MATCH | 21 | 6,169 | -0.20c | $-12.28 | -2.6 |
| KXLIGAPROMATCH | 74 | 1,626 | -1.78c | $-28.91 | -3.1 |
| KXNHLGAME | 45 | 14,608 | -0.10c | $-14.31 | -3.5 |
| KXATPCHALLENGERMATCH | 210 | 50,071 | -0.18c | $-87.73 | -4.5 |
| KXDOTA2GAME | 22 | 3,179 | -0.64c | $-20.30 | -4.6 |
| KXCS2GAME | 98 | 18,103 | -0.36c | $-65.06 | -5.0 |
| KXNCAAWBGAME | 179 | 17,700 | -0.41c | $-72.83 | -5.1 |
| KXWTACHALLENGERMATCH | 26 | 6,130 | -0.47c | $-28.66 | -5.3 |
| KXEBASKETBALLGAME | 136 | 6,378 | -1.32c | $-84.30 | -7.2 |
| KXITFMATCH | 252 | 53,651 | -0.56c | $-297.83 | -11.1 |
| KXITFWMATCH | 250 | 41,699 | -0.68c | $-284.90 | -12.8 |
| KXNCAAMBGAME | 234 | 57,645 | -0.53c | $-305.52 | -16.6 |

## By league: FAST bot: join best bid and ask, back of queue (worst case)

| League | Events | Fills | Profit per fill | Total profit | t |
|---|---|---|---|---|---|
| KXEFLL1GAME | 20 | 883 | -0.94c | $-8.33 | -1.1 |
| KXESOCCERGAME | 47 | 832 | -0.81c | $-6.77 | -1.1 |
| KXLIGAPROMATCH | 74 | 1,203 | -3.45c | $-41.55 | -5.1 |
| KXWT20MATCH | 30 | 3,050 | -1.01c | $-30.90 | -6.1 |
| KXT20MATCH | 21 | 3,199 | -1.31c | $-41.77 | -6.3 |
| KXWTACHALLENGERMATCH | 25 | 3,746 | -1.69c | $-63.39 | -6.5 |
| KXNBAGAME | 40 | 6,194 | -1.18c | $-72.93 | -7.5 |
| KXDOTA2GAME | 21 | 1,727 | -2.27c | $-39.25 | -7.7 |
| KXNHLGAME | 45 | 3,570 | -1.58c | $-56.26 | -8.6 |
| KXNCAAFGAME | 88 | 11,031 | -1.37c | $-151.00 | -9.9 |
| KXNCAAWBGAME | 179 | 11,269 | -1.48c | $-166.57 | -10.3 |
| KXEBASKETBALLGAME | 136 | 4,539 | -2.89c | $-131.15 | -13.3 |
| KXATPCHALLENGERMATCH | 210 | 28,758 | -1.32c | $-379.64 | -15.9 |
| KXCS2GAME | 98 | 10,947 | -1.70c | $-185.59 | -15.9 |
| KXITFWMATCH | 248 | 27,974 | -1.69c | $-473.96 | -16.4 |
| KXITFMATCH | 252 | 34,130 | -1.60c | $-545.09 | -17.7 |
| KXNCAAMBGAME | 232 | 31,110 | -1.87c | $-580.72 | -23.1 |

## By league: FAST bot: quote 1c inside the spread

| League | Events | Fills | Profit per fill | Total profit | t |
|---|---|---|---|---|---|
| KXESOCCERGAME | 47 | 990 | +0.04c | $0.42 | +0.1 |
| KXEFLL1GAME | 20 | 791 | -0.69c | $-5.45 | -0.6 |
| KXWT20MATCH | 30 | 3,093 | -0.53c | $-16.32 | -2.8 |
| KXLIGAPROMATCH | 74 | 1,392 | -2.32c | $-32.30 | -3.6 |
| KXT20MATCH | 21 | 2,872 | -0.85c | $-24.42 | -3.9 |
| KXNHLGAME | 45 | 2,920 | -1.06c | $-31.07 | -4.3 |
| KXNBAGAME | 40 | 3,627 | -1.08c | $-39.33 | -5.4 |
| KXWTACHALLENGERMATCH | 25 | 3,194 | -1.65c | $-52.74 | -5.9 |
| KXNCAAFGAME | 88 | 10,214 | -0.78c | $-80.09 | -6.5 |
| KXDOTA2GAME | 21 | 1,753 | -1.51c | $-26.52 | -7.4 |
| KXNCAAWBGAME | 175 | 12,546 | -0.95c | $-119.45 | -8.1 |
| KXEBASKETBALLGAME | 136 | 5,555 | -1.83c | $-101.39 | -8.3 |
| KXCS2GAME | 98 | 12,648 | -1.07c | $-135.87 | -10.3 |
| KXATPCHALLENGERMATCH | 208 | 24,643 | -1.20c | $-294.58 | -13.4 |
| KXITFWMATCH | 241 | 25,476 | -1.55c | $-394.41 | -15.2 |
| KXITFMATCH | 246 | 30,500 | -1.43c | $-436.97 | -15.7 |
| KXNCAAMBGAME | 226 | 25,642 | -1.55c | $-397.97 | -18.5 |
