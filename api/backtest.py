"""Backtest engine: an EMA-band accumulation strategy against a fixed-interval benchmark.

Vocabulary used everywhere: the method under test is the "strategy"; the fixed
Friday investment of the same total capital is the "benchmark".
"""

import csv
from bisect import bisect_left, bisect_right
from datetime import date
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent / "data"

INDICES = {
    "sensex": {"label": "S&P BSE Sensex", "file": "sensex.csv"},
    "nifty50": {"label": "Nifty 50", "file": "nifty50.csv"},
}

# (EMA period in trading days, amount invested when the close is below that EMA)
BANDS = [(200, 200.0), (100, 100.0), (50, 50.0), (30, 40.0), (20, 30.0), (10, 20.0)]
BASE_AMOUNT = 10.0      # invested when the close is above every EMA
CRASH_DROP = -0.025     # a fall worse than 2.5% in a day
CRASH_LUMP = 500.0      # added on such a day
WINDOWS = (5, 10, 15, 20)

_cache = {}


def load_series(key):
    """Return (dates, closes) for an index key, cached for the process."""
    if key in _cache:
        return _cache[key]
    if key not in INDICES:
        raise ValueError("unknown index: %s" % key)
    path = DATA_DIR / INDICES[key]["file"]
    dates, closes = [], []
    with open(path, newline="") as fh:
        for row in csv.DictReader(fh):
            dates.append(date.fromisoformat(row["date"]))
            closes.append(float(row["close"]))
    _cache[key] = (dates, closes)
    return dates, closes


def ema_series(closes, period):
    """Exponential moving average, seeded with the mean of the first `period` closes."""
    out = [None] * len(closes)
    if len(closes) < period:
        return out
    alpha = 2.0 / (period + 1)
    seed = sum(closes[:period]) / period
    out[period - 1] = seed
    for i in range(period, len(closes)):
        out[i] = closes[i] * alpha + out[i - 1] * (1 - alpha)
    return out


def band_amounts(closes, emas):
    """Amount for each day: the deepest EMA the close sits below, else the base amount."""
    amounts = []
    for i, close in enumerate(closes):
        amount = BASE_AMOUNT
        for period, value in BANDS:
            level = emas[period][i]
            if level is not None and close < level:
                amount = value
                break
        amounts.append(amount)
    return amounts


def build_streams(key):
    """Return dates, closes, daily amounts and weekly amounts for an index."""
    cache_key = "streams:" + key
    if cache_key in _cache:
        return _cache[cache_key]
    dates, closes = load_series(key)
    emas = {period: ema_series(closes, period) for period, _ in BANDS}
    base = band_amounts(closes, emas)
    daily, weekly = [], []
    for i in range(len(closes)):
        amount = base[i]
        if i > 0 and closes[i] / closes[i - 1] - 1 < CRASH_DROP:
            amount += CRASH_LUMP
        daily.append(amount)
        last_of_week = i + 1 == len(closes) or dates[i + 1].isocalendar()[:2] != dates[i].isocalendar()[:2]
        weekly.append(amount if last_of_week else 0.0)
    _cache[cache_key] = (dates, closes, daily, weekly)
    return _cache[cache_key]


def xirr(flows):
    """Annual rate r with sum(amount / (1+r)^t) == final value / (1+r)^T. flows: [(date, amount)]."""
    if not flows:
        return 0.0
    start = flows[0][0]
    times = [(d - start).days / 365.0 for d, _ in flows]
    amounts = [a for _, a in flows]
    end_t = times[-1]
    final = amounts[-1]
    invested = amounts[:-1]

    def npv(rate):
        total = final * (1 + rate) ** (-end_t)
        for amount, t in zip(invested, times[:-1]):
            total -= amount * (1 + rate) ** (-t)
        return total

    lo, hi = -0.999, 10.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if npv(mid) > 0:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def evaluate(amounts, i0, i1, closes, dates):
    """Invest `amounts[i]` at the close of day i across the window; return capital, value, xirr."""
    invested = 0.0
    units = 0.0
    flows = []
    for i in range(i0, i1 + 1):
        amount = amounts[i]
        if amount <= 0:
            continue
        invested += amount
        units += amount / closes[i]
        flows.append((dates[i], amount))
    value = units * closes[i1]
    flows.append((dates[i1], -value))
    # xirr() expects outflows positive and the final value as the last element
    ordered = [(d, a) for d, a in flows[:-1]] + [(dates[i1], value)]
    return invested, value, xirr(ordered)


def weekly_dates(dates, weekly_amounts, i0, i1):
    """Trading days that carry a weekly investment inside the window."""
    return [i for i in range(i0, i1 + 1) if weekly_amounts[i] > 0]


def add_years(day, years):
    try:
        return day.replace(year=day.year + years)
    except ValueError:
        return day.replace(year=day.year + years, day=28)


def run(key, years):
    """Run one window for one index and return a JSON-ready result."""
    dates, closes, daily, weekly = build_streams(key)
    i1 = len(closes) - 1
    start = add_years(dates[i1], -int(years))
    i0 = bisect_left(dates, start)
    if i0 >= i1:
        raise ValueError("window longer than the data")

    weeks = weekly_dates(dates, weekly, i0, i1)
    out = {
        "index": key,
        "label": INDICES[key]["label"],
        "years": int(years),
        "start": dates[i0].isoformat(),
        "end": dates[i1].isoformat(),
        "trading_days": i1 - i0 + 1,
        "weekly_intervals": len(weeks),
        "end_close": closes[i1],
        "variants": [],
    }

    crash_days = 0
    for i in range(i0, i1 + 1):
        if i > 0 and closes[i] / closes[i - 1] - 1 < CRASH_DROP:
            crash_days += 1
    out["crash_days"] = crash_days

    for name, amounts in (("daily strategy", daily), ("weekly strategy", weekly)):
        capital, value, rate = evaluate(amounts, i0, i1, closes, dates)
        per_week = capital / len(weeks)
        benchmark_amounts = [0.0] * len(closes)
        for i in weeks:
            benchmark_amounts[i] = per_week
        b_capital, b_value, b_rate = evaluate(benchmark_amounts, i0, i1, closes, dates)
        out["variants"].append({
            "name": name,
            "capital": round(capital, 2),
            "final_value": round(value, 2),
            "xirr": round(rate * 100, 4),
            "benchmark_per_week": round(per_week, 4),
            "benchmark_capital": round(b_capital, 2),
            "benchmark_final_value": round(b_value, 2),
            "benchmark_xirr": round(b_rate * 100, 4),
            "alpha_pp": round((rate - b_rate) * 100, 4),
            "edge_pct": round((value / b_value - 1) * 100, 3) if b_value else None,
        })

    # Chart series for the daily strategy: invested capital vs portfolio value.
    capital = 0.0
    units = 0.0
    labels, invested_series, value_series = [], [], []
    step = max(1, (i1 - i0) // 260)
    for i in range(i0, i1 + 1):
        capital += daily[i]
        units += daily[i] / closes[i]
        if (i - i0) % step == 0 or i == i1:
            labels.append(dates[i].isoformat())
            invested_series.append(round(capital, 2))
            value_series.append(round(units * closes[i], 2))
    out["series"] = {"dates": labels, "invested": invested_series, "value": value_series}
    return out


def main():
    import sys
    key = sys.argv[1] if len(sys.argv) > 1 else "sensex"
    for years in WINDOWS:
        r = run(key, years)
        print(r["label"], r["years"], "y", r["start"], "->", r["end"])
        for v in r["variants"]:
            print("   %-15s capital %10.0f  xirr %6.2f%%  value %12.0f  | benchmark xirr %6.2f%%  alpha %+5.2fpp  edge %+6.2f%%"
                  % (v["name"], v["capital"], v["xirr"], v["final_value"], v["benchmark_xirr"], v["alpha_pp"], v["edge_pct"]))


if __name__ == "__main__":
    main()
