# Linked-market mismatches on Kalshi sports

30,027 settled markets with hourly quotes. A mismatch is counted only if buying both legs at the displayed prices, fees included, costs less than the guaranteed $1 payout.

| Link | Pairs checked | Pairs that ever showed a free profit | Share | Median best gap | 
|---|---|---|---|---|
| golf finishing position | 25 | 0 | 0.00% | -5.4c |
| ladder | 32,281 | 10 | 0.03% | -21.3c |
| ladder (skipped: not an 'over' ladder) | 1 | 0 | 0.00% | - |
| opposite spreads | 6,049 | 0 | 0.00% | -40.5c |
| winner vs spread | 352 | 0 | 0.00% | -24.1c |

## The mismatches found

- 10 pairs across 7 events; average locked-in profit 0.7c per pair, average actual profit 0.7c (pays $2 when the result lands between the two rungs).
- 7 (70%) appeared in a single hourly snapshot only.
- 0 (0%) had a leg that traded under 1,000 contracts in its whole life.
- Losing pairs: 0 (should be 0; anything else means the link is not really guaranteed).

| Link | Series | Buy YES | Buy NO | YES ask | NO-leg bid | Cost with fees | Paid | Hours visible | Thinner leg volume |
|---|---|---|---|---|---|---|---|---|---|
| ladder | KXNCAAMBSPREAD | KXNCAAMBSPREAD-26MAR08IOWANEB-NEB5 | KXNCAAMBSPREAD-26MAR08IOWANEB-NEB7 | 57c | 63c | 97.3c | $1 | 1 | 122,271 |
| ladder | KXNCAAMBTOTAL | KXNCAAMBTOTAL-26FEB01URIDUQ-141 | KXNCAAMBTOTAL-26FEB01URIDUQ-147 | 8c | 11c | 98.2c | $1 | 1 | 75,775 |
| ladder | KXNCAAFSPREAD | KXNCAAFSPREAD-26SEP19UNTTXST-TXST10 | KXNCAAFSPREAD-26SEP19UNTTXST-TXST11 | 28c | 32c | 98.9c | $1 | 3 | 44,440 |
| ladder | KXNCAAFSPREAD | KXNCAAFSPREAD-26SEP19UNTTXST-TXST15 | KXNCAAFSPREAD-26SEP19UNTTXST-TXST17 | 20c | 23c | 99.4c | $1 | 14 | 22,631 |
| ladder | KXNBASPREAD | KXNBASPREAD-26MAY05CLEDET-DET22 | KXNBASPREAD-26MAY05CLEDET-DET25 | 3c | 4c | 99.5c | $1 | 1 | 50,762 |
| ladder | KXNFLTOTAL | KXNFLTOTAL-26JAN10LACAR-37 | KXNFLTOTAL-26JAN10LACAR-40 | 95c | 96c | 99.6c | $1 | 1 | 113,345 |
| ladder | KXNCAAFTOTAL | KXNCAAFTOTAL-26AUG29SJSUUSC-64 | KXNCAAFTOTAL-26AUG29SJSUUSC-65 | 14c | 16c | 99.8c | $1 | 1 | 36,961 |
| ladder | KXNCAAFSPREAD | KXNCAAFSPREAD-26SEP19UNTTXST-TXST10 | KXNCAAFSPREAD-26SEP19UNTTXST-TXST12 | 28c | 31c | 99.9c | $1 | 4 | 47,157 |
| ladder | KXNBAPTS | KXNBAPTS-26MAY21CLENYK-NYKJBRUNSON11-30 | KXNBAPTS-26MAY21CLENYK-NYKJBRUNSON11-40 | 7c | 8c | 100.0c | $1 | 1 | 22,408 |
| ladder | KXNBAPTS | KXNBAPTS-26MAY21CLENYK-NYKJBRUNSON11-35 | KXNBAPTS-26MAY21CLENYK-NYKJBRUNSON11-40 | 7c | 8c | 100.0c | $1 | 1 | 22,408 |

By series: KXNCAAFSPREAD 3, KXNBAPTS 2, KXNCAAFTOTAL 1, KXNBASPREAD 1, KXNFLTOTAL 1, KXNCAAMBTOTAL 1, KXNCAAMBSPREAD 1

## Near-mismatches (legs within 1c of crossing), each leg bought on its own

- 352 pairs in 154 events.
- Buy YES on the cheap easy rung only: +2.65% return on stake.
- Buy NO on the rich hard rung only: -0.71% return on stake.
- Both legs together: +0.53% (t = +0.6, clustered by event).
