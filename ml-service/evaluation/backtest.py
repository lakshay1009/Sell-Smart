"""Replay test for the demand forecast, on real sales.

Data: Online Retail II (UCI Machine Learning Repository, CC BY 4.0)
      https://archive.ics.uci.edu/dataset/502/online+retail+ii

For every month we stand at day 5, 15 and 30, forecast NEXT month's quantity for
each product using only sales made up to that day, and compare with what sold.

    pip install -r evaluation/requirements.txt
    python evaluation/backtest.py path/to/online_retail_II.xlsx      (from ml-service/)
"""
import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from models.forecast import completed_months, forecast_next_month  # noqa: E402  (the code the app runs)

DAYS = (5, 15, 30)
WINDOW = 6  # the app loads the current month plus the 5 before it
LAST_FULL_MONTH = pd.Period("2011-11")  # the data stops on 9 Dec 2011


# ── Data ─────────────────────────────────────────────────────────────────────
def load_sales(path):
    """One row per product per day: code, date, qty."""
    first, second = pd.read_excel(
        path, sheet_name=None, engine="calamine",
        dtype={"Invoice": str, "StockCode": str},
    ).values()
    # 1-9 Dec 2010 is in both sheets; keep one copy.
    df = pd.concat([first[first["InvoiceDate"] < second["InvoiceDate"].min().normalize()], second])
    df["code"] = df["StockCode"].str.strip().str.upper()
    df["date"] = df["InvoiceDate"].dt.normalize()
    df = df[df["code"].str.match(r"\d{5}")]  # drops postage, fees, manual adjustments

    # Drop orders cancelled in full on the same day: they are typing mistakes,
    # including one of 74,215 units. Later returns are left in as sales.
    key = ["Customer ID", "code", "date", "size"]
    df["size"] = df["Quantity"].abs()
    is_cancel = df["Invoice"].str.startswith("C")
    cancelled = df[is_cancel & df["Customer ID"].notna()][key].copy()
    cancelled["n"] = cancelled.groupby(key).cumcount()
    sales = df[~is_cancel & (df["Quantity"] > 0) & (df["Price"] > 0)].copy()
    sales["n"] = sales.groupby(key, dropna=False).cumcount()
    sales = sales.merge(cancelled, on=key + ["n"], how="left", indicator=True)
    sales = sales[sales["_merge"] == "left_only"]
    return sales.groupby(["code", "date"], as_index=False)["Quantity"].sum().rename(columns={"Quantity": "qty"})


# ── Methods ──────────────────────────────────────────────────────────────────
# Each takes `months`, six quantities oldest first; the last is the unfinished month.
def straight_line(y):
    y = np.asarray(y, dtype=float)
    if len(y) < 2:
        return float(y[-1])
    slope, intercept = np.polyfit(np.arange(1, len(y) + 1), y, 1)
    return max(0.0, round(float(intercept + slope * (len(y) + 1)), 2))


def completed(months):
    return completed_months(months) or [months[-1]]  # brand-new product: only this month so far


def app_original(months):
    """The app before the fix: unfinished month counted as full, zero months skipped."""
    return straight_line([q for q in months if q > 0])


def app_fixed(months):
    """Same straight line, with both bugs fixed."""
    return straight_line(completed(months))


def average_3(months):
    recent = completed(months)[-3:]
    return sum(recent) / len(recent)


METHODS = {
    "App before fix (regression)": app_original,
    "Regression, bugs fixed": app_fixed,
    "Last month's sales": forecast_next_month,  # shipped
    "3-month average": average_3,
}


# ── Replay ───────────────────────────────────────────────────────────────────
def replay(sales, methods):
    sales = sales.assign(month=sales["date"].dt.to_period("M"), day=sales["date"].dt.day)
    table = sales.pivot_table(index="code", columns="month", values="qty", aggfunc="sum", fill_value=0)
    first = table.columns.min()
    rows = []
    for today in pd.period_range(first + WINDOW - 1, LAST_FULL_MONTH - 1, freq="M"):
        past = [today - i for i in range(WINDOW - 1, 0, -1)]
        this_month = sales[sales["month"] == today]
        for day in DAYS:
            so_far = this_month[this_month["day"] <= day].groupby("code")["qty"].sum()
            known = table[past].copy()
            known["so_far"] = so_far.reindex(table.index, fill_value=0)
            known = known[known.sum(axis=1) > 0]  # products the app would list
            actual = table.loc[known.index, today + 1].to_numpy()
            values = known.to_numpy()
            for name, method in methods.items():
                forecast = np.array([method(v) for v in values])
                rows.append({
                    "target": str(today + 1), "day": day, "method": name, "products": len(values),
                    "abs_error": np.abs(forecast - actual).sum(),
                    "error": (forecast - actual).sum(), "sold": actual.sum(),
                })
    return pd.DataFrame(rows)


def summarise(rows):
    """WAPE = total units of error / total units sold. Bias = same, keeping the sign."""
    g = rows.groupby(["method", "day"], sort=False)[["abs_error", "error", "sold"]].sum()
    return pd.DataFrame({"wape": 100 * g["abs_error"] / g["sold"], "bias": 100 * g["error"] / g["sold"]})


def chart(summary, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    wape = summary["wape"].unstack("day")
    wape = wape.loc[[m for m in METHODS if m in wape.index]]
    colours = ["#c2410c", "#e7a583", "#1d4ed8", "#a8a29e"]
    fig, ax = plt.subplots(figsize=(8, 4.2), dpi=160)
    width = 0.2
    for i, (name, row) in enumerate(wape.iterrows()):
        x = np.arange(len(DAYS)) + (i - 1.5) * width
        ax.bar(x, row, width * 0.92, label=name + (" (shipped)" if METHODS[name] is forecast_next_month else ""), color=colours[i])
        for xi, v in zip(x, row):
            ax.text(xi, v + 1, f"{v:.0f}", ha="center", fontsize=9, color="#292524")
    ax.set_xticks(range(len(DAYS)), [f"Report run on day {d}" for d in DAYS])
    ax.set_ylabel("Error, % of units sold (lower is better)")
    ax.set_ylim(0, wape.to_numpy().max() * 1.3)
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(frameon=False, ncol=2, loc="upper center", fontsize=9)
    fig.tight_layout()
    fig.savefig(path, facecolor="white")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("xlsx")
    ap.add_argument("--save", action="store_true", help="write results.json and results.png")
    args = ap.parse_args()

    sales = load_sales(args.xlsx)
    rows = replay(sales, METHODS)
    summary = summarise(rows)
    print(f"{rows['target'].nunique()} target months ({rows['target'].min()} to {rows['target'].max()}), "
          f"{rows[rows['method'] == rows['method'].iloc[0]]['products'].sum():,} forecasts per method\n")
    print(summary.round(1).unstack("day").loc[list(METHODS)].to_string())

    months = rows.assign(wape=rows["abs_error"] / rows["sold"]).pivot_table(
        index=["day", "target"], columns="method", values="wape")
    print("\nMonths (of 18) in which each method had the lowest error")
    print(months.idxmin(axis=1).groupby("day").value_counts().unstack(fill_value=0).to_string())
    print("\nSame test, first 9 and last 9 target months separately (WAPE %)")
    cut = sorted(rows["target"].unique())[9]
    for label, part in (("first 9", rows[rows["target"] < cut]), ("last 9", rows[rows["target"] >= cut])):
        print(label); print(summarise(part)["wape"].round(1).unstack("day").loc[list(METHODS)].to_string())

    if args.save:
        out = summary.round(1).reset_index().to_dict("records")
        (HERE / "results.json").write_text(json.dumps(out, indent=2) + "\n")
        chart(summary, HERE / "results.png")


if __name__ == "__main__":
    main()
