# Kalshi market making with a second-opinion guard

1,916 two-sided Kalshi games (21 Nov - 2 Dec), real trade tape. Half the games to tune, the other half to check.

| Bot | Queue | Sample | Fills | Profit per fill | Total | Return on money tied up | Games profitable | t | Verdict |
|---|---|---|---|---|---|---|---|---|---|
| No guard (the earlier test) | front | tune | 173,718 | -0.58c | $-999.45 | -25.98% | 18% | -21.5 |  |
| No guard (the earlier test) | front | CHECK | 164,380 | -0.64c | $-1,059.92 | -27.94% | 16% | -22.6 | loses |
| No guard (the earlier test) | back | tune | 104,423 | -1.71c | $-1,783.23 | -48.99% | 5% | -32.7 |  |
| No guard (the earlier test) | back | CHECK | 102,756 | -1.72c | $-1,764.15 | -48.76% | 6% | -32.2 | loses |
| Guard: other market 0.3s ago, tolerance 0c | front | tune | 141,823 | -0.40c | $-560.79 | -15.19% | 30% | -14.0 |  |
| Guard: other market 0.3s ago, tolerance 0c | front | CHECK | 135,850 | -0.43c | $-577.87 | -15.84% | 29% | -14.1 | loses |
| Guard: other market 0.3s ago, tolerance 0c | back | tune | 78,494 | -1.47c | $-1,152.53 | -33.24% | 13% | -26.2 |  |
| Guard: other market 0.3s ago, tolerance 0c | back | CHECK | 77,069 | -1.49c | $-1,145.22 | -33.00% | 13% | -25.8 | loses |
| Guard: other market 0.3s ago, tolerance 1c | front | tune | 152,530 | -0.49c | $-749.86 | -20.35% | 24% | -18.2 |  |
| Guard: other market 0.3s ago, tolerance 1c | front | CHECK | 146,618 | -0.53c | $-773.23 | -21.08% | 23% | -17.7 | loses |
| Guard: other market 0.3s ago, tolerance 1c | back | tune | 92,658 | -1.50c | $-1,393.05 | -39.73% | 9% | -27.9 |  |
| Guard: other market 0.3s ago, tolerance 1c | back | CHECK | 91,199 | -1.51c | $-1,380.26 | -39.48% | 10% | -27.7 | loses |
| Guard: other market 0.3s ago, tolerance 2c | front | tune | 156,183 | -0.54c | $-840.81 | -22.69% | 22% | -19.8 |  |
| Guard: other market 0.3s ago, tolerance 2c | front | CHECK | 150,104 | -0.59c | $-878.99 | -23.90% | 20% | -19.6 | loses |
| Guard: other market 0.3s ago, tolerance 2c | back | tune | 96,801 | -1.57c | $-1,517.53 | -43.18% | 8% | -29.1 |  |
| Guard: other market 0.3s ago, tolerance 2c | back | CHECK | 95,205 | -1.58c | $-1,507.75 | -43.06% | 9% | -28.8 | loses |
| Guard: other market 1s ago, tolerance 0c | front | tune | 141,635 | -0.40c | $-572.11 | -15.50% | 31% | -14.3 |  |
| Guard: other market 1s ago, tolerance 0c | front | CHECK | 135,686 | -0.44c | $-595.18 | -16.33% | 28% | -14.4 | loses |
| Guard: other market 1s ago, tolerance 0c | back | tune | 79,137 | -1.48c | $-1,172.12 | -33.78% | 12% | -26.5 |  |
| Guard: other market 1s ago, tolerance 0c | back | CHECK | 77,660 | -1.50c | $-1,162.86 | -33.43% | 13% | -26.0 | loses |
| Guard: other market 1s ago, tolerance 1c | front | tune | 152,367 | -0.49c | $-749.82 | -20.37% | 25% | -18.2 |  |
| Guard: other market 1s ago, tolerance 1c | front | CHECK | 146,417 | -0.54c | $-783.43 | -21.37% | 23% | -17.9 | loses |
| Guard: other market 1s ago, tolerance 1c | back | tune | 92,593 | -1.51c | $-1,399.21 | -39.90% | 9% | -28.1 |  |
| Guard: other market 1s ago, tolerance 1c | back | CHECK | 91,145 | -1.52c | $-1,384.62 | -39.58% | 10% | -27.8 | loses |
| Guard: other market 1s ago, tolerance 2c | front | tune | 156,036 | -0.54c | $-840.85 | -22.72% | 22% | -19.8 |  |
| Guard: other market 1s ago, tolerance 2c | front | CHECK | 149,914 | -0.59c | $-884.22 | -24.05% | 19% | -19.7 | loses |
| Guard: other market 1s ago, tolerance 2c | back | tune | 96,685 | -1.57c | $-1,516.60 | -43.14% | 9% | -29.2 |  |
| Guard: other market 1s ago, tolerance 2c | back | CHECK | 95,080 | -1.58c | $-1,506.75 | -43.02% | 9% | -28.8 | loses |
| Guard: other market 3s ago, tolerance 0c | front | tune | 141,258 | -0.42c | $-595.47 | -16.13% | 29% | -14.8 |  |
| Guard: other market 3s ago, tolerance 0c | front | CHECK | 135,341 | -0.45c | $-614.07 | -16.86% | 28% | -14.8 | loses |
| Guard: other market 3s ago, tolerance 0c | back | tune | 80,325 | -1.49c | $-1,200.53 | -34.68% | 13% | -26.6 |  |
| Guard: other market 3s ago, tolerance 0c | back | CHECK | 78,730 | -1.52c | $-1,193.74 | -34.51% | 13% | -25.8 | loses |
| Guard: other market 3s ago, tolerance 1c | front | tune | 151,968 | -0.50c | $-758.21 | -20.58% | 24% | -18.3 |  |
| Guard: other market 3s ago, tolerance 1c | front | CHECK | 145,990 | -0.54c | $-787.22 | -21.45% | 23% | -18.0 | loses |
| Guard: other market 3s ago, tolerance 1c | back | tune | 92,411 | -1.53c | $-1,413.71 | -40.29% | 9% | -28.0 |  |
| Guard: other market 3s ago, tolerance 1c | back | CHECK | 90,985 | -1.53c | $-1,393.76 | -39.91% | 11% | -27.8 | loses |
| Guard: other market 3s ago, tolerance 2c | front | tune | 155,691 | -0.54c | $-842.17 | -22.75% | 21% | -19.9 |  |
| Guard: other market 3s ago, tolerance 2c | front | CHECK | 149,548 | -0.59c | $-888.70 | -24.17% | 20% | -19.8 | loses |
| Guard: other market 3s ago, tolerance 2c | back | tune | 96,428 | -1.58c | $-1,524.47 | -43.38% | 8% | -29.2 |  |
| Guard: other market 3s ago, tolerance 2c | back | CHECK | 94,868 | -1.58c | $-1,503.43 | -42.93% | 9% | -28.8 | loses |
| Guard 1s/0c, pre-game only | front | tune | 12,904 | +0.18c | $23.51 | +2.28% | 26% | +1.0 |  |
| Guard 1s/0c, pre-game only | front | CHECK | 13,619 | +0.36c | $49.23 | +5.55% | 22% | +2.3 | no edge |
| Guard 1s/0c, pre-game only | back | tune | 3,215 | -1.01c | $-32.49 | -5.51% | 15% | -1.8 |  |
| Guard 1s/0c, pre-game only | back | CHECK | 3,818 | -0.56c | $-21.50 | -4.03% | 13% | -1.3 | no edge |
| Guard 1s/0c, in-game only | front | tune | 130,043 | -0.45c | $-584.46 | -16.13% | 30% | -15.6 |  |
| Guard 1s/0c, in-game only | front | CHECK | 123,164 | -0.49c | $-608.16 | -17.01% | 28% | -15.5 | loses |
| Guard 1s/0c, in-game only | back | tune | 76,529 | -1.50c | $-1,148.05 | -33.54% | 12% | -26.6 |  |
| Guard 1s/0c, in-game only | back | CHECK | 74,319 | -1.52c | $-1,128.99 | -32.93% | 13% | -25.5 | loses |
