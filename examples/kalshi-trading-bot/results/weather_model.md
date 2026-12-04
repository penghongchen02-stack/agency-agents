# Weather forecast model vs Kalshi daily-high markets

15,267 daily-high markets in 18 cities. Forecast: Open-Meteo, issued 1 day(s) ahead. Model fitted on dates before 2026-07-01; everything below is traded on dates from 2026-07-01 on, at the first quote after 12:00 UTC on the day, at the displayed ask plus taker fee, held to settlement.

## Who is right when the model and the price disagree? (unseen months)

| Situation | Markets | Kalshi price | Model said | What actually happened |
|---|---|---|---|---|
| model says much higher than price (+15c or more) | 432 | 7% | 37% | 7% |
| model says higher (+5 to +15c) | 441 | 8% | 18% | 9% |
| model agrees with price (within 5c) | 500 | 11% | 11% | 10% |
| model says lower (-5 to -15c) | 241 | 26% | 17% | 26% |
| model says much lower (-15c or more) | 718 | 54% | 17% | 54% |

## Trading it

| Rule | Period | Trades | Days x cities | Win rate | Return on stake | t | Verdict |
|---|---|---|---|---|---|---|---|
| buy when model beats price by 5c+ | fitted months | 2,588 | 1,134 | 35.0% | -7.47% | -4.0 |  |
| buy when model beats price by 5c+ | UNSEEN months | 1,418 | 661 | 36.9% | -4.82% | -2.0 | loses |
| buy when model beats price by 10c+ | fitted months | 2,020 | 1,050 | 35.0% | -7.85% | -3.5 |  |
| buy when model beats price by 10c+ | UNSEEN months | 1,144 | 624 | 36.4% | -5.39% | -2.0 | no edge |
| buy when model beats price by 15c+ | fitted months | 1,562 | 962 | 34.1% | -9.07% | -3.3 |  |
| buy when model beats price by 15c+ | UNSEEN months | 877 | 578 | 35.7% | -5.83% | -1.8 | no edge |
| buy when model beats price by 25c+ | fitted months | 875 | 693 | 30.2% | -10.32% | -2.4 |  |
| buy when model beats price by 25c+ | UNSEEN months | 555 | 453 | 31.9% | -6.50% | -1.3 | no edge |
| 10c+, YES side only | fitted months | 770 | 692 | 11.6% | -0.84% | -0.1 |  |
| 10c+, YES side only | UNSEEN months | 361 | 323 | 9.7% | -19.41% | -1.7 | no edge |
| 10c+, NO side only | fitted months | 1,250 | 891 | 49.4% | -8.78% | -4.7 |  |
| 10c+, NO side only | UNSEEN months | 783 | 566 | 48.7% | -3.86% | -1.6 | no edge |
| 10c+, price 20-80c only | fitted months | 1,241 | 842 | 50.6% | -7.94% | -3.8 |  |
| 10c+, price 20-80c only | UNSEEN months | 746 | 515 | 51.2% | -3.15% | -1.2 | no edge |
