"""Next month's demand = what sold in the last full month.

In a replay on two years of real sales this beat linear regression and tied with
a 3-month average, so the simplest one ships. See evaluation/backtest.py.
"""


def completed_months(months: list[float]) -> list[float]:
    """
    months: quantity per calendar month, oldest first; the last is the current,
            unfinished month. Months with no sales must be present as 0.
    Returns the finished months, starting from the product's first sale.
    """
    full = list(months[:-1])
    while full and full[0] == 0:
        full.pop(0)
    return full


def forecast_next_month(months: list[float]) -> float:
    full = completed_months(months)
    # A product first sold this month has no full month yet: use its sales so far.
    return float(full[-1] if full else months[-1])


def monthly_quantities(sold: dict, year: int, month: int, window: int = 6) -> list[float]:
    """sold: {(year, month): qty}. Returns `window` months ending at year/month, gaps as 0."""
    end = year * 12 + month - 1
    return [float(sold.get((i // 12, i % 12 + 1), 0)) for i in range(end - window + 1, end + 1)]
