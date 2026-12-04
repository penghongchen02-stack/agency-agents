# Copy of the both-sides maker bot, replayed on the real tape

800 Bitcoin 5-minute markets. First 400 to tune the copy, last 400 to check it.

## x-MoneyForWhiskas: where its resting orders sit (7,467 fills matched to the tape)

- discount to market just before fill: +1.57c per share
- profit at settlement per share: +0.51c per share
- value 30s later minus price paid: +0.66c per share
- profit per share by minute of the 5-minute window: min 1: +0.0c, min 2: -2.3c, min 3: -1.1c, min 4: +1.8c, min 5: +4.1c

## Tuning (first half)

| Bid this far under market | Max one-sided shares | Queue | Fills | Spent | Profit | Return | Pair cost | Their fills we also got |
|---|---|---|---|---|---|---|---|---|
| 6c | 20 | front | 17,721 | $38,708 | $-1,994 | -5.15% | 100.0c | 14% |
| 6c | 20 | back | 14,556 | $32,988 | $-2,067 | -6.27% | 100.7c | 11% |
| 6c | 150 | back | 22,307 | $45,355 | $-2,312 | -5.10% | 94.8c | 16% |
| 6c | 150 | front | 27,239 | $53,352 | $-2,611 | -4.89% | 93.9c | 20% |
| 6c | 60 | back | 20,063 | $42,533 | $-2,673 | -6.29% | 97.2c | 14% |
| 6c | 60 | front | 24,415 | $49,973 | $-2,791 | -5.58% | 96.5c | 18% |
| 4c | 20 | front | 30,542 | $71,138 | $-3,407 | -4.79% | 101.2c | 24% |
| 4c | 20 | back | 25,136 | $59,590 | $-3,686 | -6.19% | 102.2c | 20% |
| 3c | 20 | front | 39,765 | $98,420 | $-4,374 | -4.44% | 101.8c | 33% |
| 3c | 20 | back | 33,023 | $81,164 | $-4,626 | -5.70% | 102.6c | 27% |
| 4c | 60 | front | 41,719 | $92,286 | $-4,882 | -5.29% | 98.5c | 30% |
| 4c | 150 | front | 48,775 | $100,688 | $-5,095 | -5.06% | 95.2c | 35% |
| 4c | 60 | back | 34,654 | $77,421 | $-5,226 | -6.75% | 99.3c | 25% |
| 4c | 150 | back | 40,065 | $83,844 | $-5,529 | -6.59% | 96.2c | 29% |
| 2c | 20 | front | 52,014 | $141,002 | $-5,854 | -4.15% | 102.3c | 44% |
| 2c | 20 | back | 43,403 | $114,532 | $-6,185 | -5.40% | 103.3c | 36% |
| 3c | 60 | front | 54,208 | $127,474 | $-6,417 | -5.03% | 99.7c | 41% |
| 3c | 60 | back | 45,245 | $105,257 | $-6,627 | -6.30% | 100.1c | 33% |
| 3c | 150 | back | 53,146 | $115,133 | $-7,412 | -6.44% | 96.8c | 39% |
| 3c | 150 | front | 63,790 | $139,697 | $-7,583 | -5.43% | 96.4c | 48% |
| 1c | 20 | front | 73,215 | $219,830 | $-7,661 | -3.48% | 102.4c | 58% |
| 1c | 20 | back | 57,753 | $164,419 | $-8,439 | -5.13% | 103.6c | 45% |
| 2c | 60 | front | 69,779 | $179,726 | $-8,580 | -4.77% | 100.9c | 50% |
| 2c | 60 | back | 58,777 | $147,015 | $-8,880 | -6.04% | 101.4c | 43% |
| 2c | 150 | front | 81,607 | $196,856 | $-10,087 | -5.12% | 98.0c | 57% |
| 2c | 150 | back | 69,471 | $161,279 | $-10,483 | -6.50% | 98.1c | 50% |
| 1c | 60 | front | 94,407 | $270,743 | $-11,153 | -4.12% | 101.7c | 63% |
| 1c | 60 | back | 76,625 | $207,738 | $-11,994 | -5.77% | 102.5c | 52% |
| 1c | 150 | front | 107,265 | $291,369 | $-13,079 | -4.49% | 99.7c | 67% |
| 1c | 150 | back | 88,957 | $226,139 | $-13,939 | -6.16% | 99.8c | 58% |

## Check (second half, settings frozen)

| Bot | Fills | Spent | Profit | Return | t | Pair cost | Their fills we also got |
|---|---|---|---|---|---|---|---|
| The real x-MoneyForWhiskas | 3,896 | $28,497 | $120 | +0.42% | | | |
| Our copy, front of queue (best case): 6c under, cap 20 | 17,300 | $47,466 | $-1,747 | -3.68% | -11.1 | 99.0c | 16% |
| Our copy, back of queue (worst case): 6c under, cap 20 | 14,272 | $39,075 | $-1,864 | -4.77% | -12.3 | 99.6c | 13% |

## Is the secret the live Bitcoin price?

Fair price = chance Bitcoin finishes the window above its start, from the Binance price one second earlier.

- Fair-price check against real outcomes (fair said -> Up actually won): 0-20% -> 7%, 20-40% -> 29%, 40-60% -> 45%, 60-80% -> 68%, 80-100% -> 94%
- The real bot's fills: bought +2.82c below fair on average (7,467 fills); 60% of fills were below fair
- A resting order hit by an average print in these markets: +0.76c versus fair

## Copy 2: quote off the Bitcoin fair price

| Sample | Bid this far under fair | Sees Bitcoin with delay | Queue | Fills | Spent | Profit | Return | t | Pair cost | Their fills we also got |
|---|---|---|---|---|---|---|---|---|---|---|
| tune | 6c | 1s | front | 9,586 | $20,913 | $-1,025 | -4.90% | -1.8 | 77.3c | 7% |
| CHECK | 6c | 1s | front | 11,658 | $26,482 | $836 | +3.16% | +1.4 | 78.0c | 9% |
| tune | 6c | 1s | back | 8,952 | $19,535 | $-1,094 | -5.60% | -2.0 | 77.0c | 7% |
| CHECK | 6c | 1s | back | 10,938 | $24,862 | $631 | +2.54% | +1.1 | 78.2c | 8% |
| tune | 6c | 3s | front | 10,560 | $22,034 | $-2,347 | -10.65% | -4.4 | 81.1c | 7% |
| CHECK | 6c | 3s | front | 10,124 | $21,855 | $-596 | -2.73% | -1.1 | 75.9c | 7% |
| tune | 6c | 3s | back | 9,833 | $20,428 | $-2,457 | -12.03% | -4.6 | 80.3c | 7% |
| CHECK | 6c | 3s | back | 9,620 | $20,559 | $-714 | -3.47% | -1.3 | 75.3c | 6% |

## Copy 3: sit under the market, but pull the bid when Bitcoin moves

| Sample | Under market | Under fair | Bitcoin delay | Queue | Fills | Spent | Profit | Return | t | Pair cost | Their fills we also got |
|---|---|---|---|---|---|---|---|---|---|---|---|
| tune | 1c | 3c | 1s | front | 11,580 | $25,708 | $-835 | -3.25% | -1.5 | 82.4c | 12% |
| CHECK | 1c | 3c | 1s | front | 12,651 | $30,710 | $1,172 | +3.82% | +2.1 | 82.0c | 11% |
| tune | 1c | 3c | 1s | back | 9,884 | $21,247 | $-1,324 | -6.23% | -2.5 | 80.8c | 10% |
| CHECK | 1c | 3c | 1s | back | 10,923 | $25,668 | $796 | +3.10% | +1.4 | 80.1c | 11% |
| tune | 1c | 3c | 2s | front | 11,864 | $26,450 | $-1,433 | -5.42% | -2.7 | 84.0c | 11% |
| CHECK | 1c | 3c | 2s | front | 11,423 | $27,424 | $433 | +1.58% | +0.8 | 80.4c | 10% |
| tune | 2c | 3c | 2s | back | 9,814 | $20,089 | $-1,812 | -9.02% | -3.6 | 81.4c | 10% |
| CHECK | 2c | 3c | 2s | back | 9,488 | $21,376 | $191 | +0.89% | +0.4 | 77.5c | 10% |
| tune | 1c | 3c | 3s | front | 14,097 | $31,429 | $-2,043 | -6.50% | -3.9 | 88.1c | 14% |
| CHECK | 1c | 3c | 3s | front | 12,711 | $30,888 | $-412 | -1.33% | -0.8 | 83.9c | 10% |
| tune | 2c | 3c | 3s | back | 12,104 | $24,937 | $-2,340 | -9.38% | -4.6 | 86.3c | 11% |
| CHECK | 2c | 3c | 3s | back | 10,870 | $24,550 | $-549 | -2.24% | -1.0 | 81.2c | 10% |
