# Accumulation strategy backtest

A small web app that backtests an EMA-band accumulation strategy on the S&P BSE Sensex (and Nifty 50) against a fixed-interval benchmark that receives exactly the same total capital.

Pick an index and a window, press **Run**, and see the strategy's return next to the benchmark's.

## The strategy

Every trading day the close is compared with six exponential moving averages. The strategy invests the amount that belongs to the deepest band the close sits below:

| Where the close sits | Amount invested |
| --- | --- |
| Above every EMA | Rs 10 |
| Below EMA-10 | Rs 20 |
| Below EMA-20 | Rs 30 |
| Below EMA-30 | Rs 40 |
| Below EMA-50 | Rs 50 |
| Below EMA-100 | Rs 100 |
| Below EMA-200 | Rs 200 |

Only the deepest band pays, never the sum: if the close is below all six averages the amount is Rs 200, not Rs 420.

On any day the index falls more than 2.5%, a Rs 500 lump is added on top of that day's band amount.

EMAs are N-trading-day exponential moving averages of the close, smoothing factor 2/(N+1), seeded with the simple average of the first N closes of the series.

Two variants are reported:

- **Daily strategy** - the band is evaluated and invested every trading day at that day's close.
- **Weekly strategy** - the same amounts, but checked once a week on the last trading day of the week (Friday's close when Friday traded, otherwise the previous trading day).

## The benchmark

The strategy's total capital over the window is divided by the number of weekly intervals in that window. That fixed rupee amount is invested every Friday at the close, so both sides end up with the same money in. This is what makes the comparison a comparison of return rather than of how much cash each side deploys.

## The return measure

XIRR: the constant annual rate `r` that satisfies

```
sum(amount_i / (1 + r)^t_i) = final_value / (1 + r)^T
```

with `t` in years (act/365) from the first investment. Final value is units bought times the window's last close. No dividends, no brokerage, no expense ratio, no tax.

`alpha` is the strategy's XIRR minus the benchmark's, in percentage points. `edge` is the strategy's final value over the benchmark's, minus one: the money-in-the-account difference at equal capital.

## Data

| Index | File | Source | Coverage |
| --- | --- | --- | --- |
| S&P BSE Sensex (Yahoo `^BSESN`) | `api/data/sensex.csv` | Yahoo Finance daily chart endpoint | 3 Jan 2000 - 11 Dec 2026, 6,642 trading days |
| Nifty 50 (Yahoo `^NSEI`) | `api/data/nifty50.csv` | Yahoo Finance daily closes, with the pre-Sep-2007 stretch from a public Nifty history series that matches Yahoo to within 0.0005% on all 4,719 overlapping days | 3 Jan 2000 - 11 Dec 2026, 6,643 trading days |

Both series start in 2000 because the 200-day EMA needs 200 trading days of warm-up before the earliest 20-year window, which starts in December 2006.

The Sensex is the default and is the series the original analysis used.

## Sample results (data to 11 Dec 2026)

S&P BSE Sensex:

| Window | Daily strategy XIRR | Weekly strategy XIRR | Benchmark XIRR | Alpha (daily) | Final-value edge (daily) |
| --- | --- | --- | --- | --- | --- |
| 5 years | 9.60% | 9.55% | 7.73% | +1.87 pp | +2.1% |
| 10 years | 12.13% | 11.76% | 10.70% | +1.43 pp | +0.0% |
| 15 years | 11.69% | 11.61% | 11.02% | +0.66 pp | +4.4% |
| 20 years | 11.15% | 11.12% | 10.55% | +0.60 pp | +22.3% |

## Run it locally

```bash
python3 api/index.py          # http://localhost:8000
```

No third-party packages. The engine also runs from the command line:

```bash
python3 api/backtest.py sensex
python3 api/backtest.py nifty50
```

## Deploy

The app is a single serverless function plus a static page, both under `api/`, and it has no dependencies, so it fits the Vercel free tier comfortably: every request is answered in well under a second and nothing is stored.

```bash
vercel            # preview deployment
vercel --prod     # production deployment
```

`vercel.json` rewrites `/` and `/api/run` to `api/index.py` and includes `api/data/**` in the function bundle.

## Layout

```
api/backtest.py     engine: data loading, EMAs, bands, cash flows, XIRR
api/index.py        HTTP handler: serves the page and /api/run
api/index.html      the page (no build step, no CDN)
api/data/*.csv      daily closes
vercel.json         routing and bundle config
```

## Caveats

- Index price only. Neither side receives dividends, so both returns are understated by roughly the dividend yield; the gap between them is barely affected because both sides are short the same yield on roughly the same capital.
- No brokerage, STT, stamp duty, expense ratio or capital gains tax. The strategy trades far more often than the benchmark, so real costs would hit it harder than shown.
- The amounts are fixed nominal rupees held constant for two decades. Scaling them with the index level or with income would change the results.
- Signals use the same day's close and invest at that close. A one-day lag moves the numbers by less than 0.05 pp, so the result is not a look-ahead artifact.
- XIRR credits nothing to cash that is not yet invested. The strategy holds more cash in uptrends, so its real edge would be larger if that cash earned interest.
