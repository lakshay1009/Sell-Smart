"""Where does the error of "Last month's sales" come from?

Splits the forecasts made by backtest.py into groups, by how many of the five
completed months before the report month had sales:
    regular     4-5 months
    occasional  1-3 months
    new         none, but the product has sold in the report month by that day

    python evaluation/error_by_group.py path/to/online_retail_II.xlsx      (from ml-service/)
"""
import argparse
import math

import numpy as np
import pandas as pd

from backtest import DAYS, LAST_FULL_MONTH, METHODS, WINDOW, load_sales, replay

METHOD = "Last month's sales"
GROUPS = ["regular", "occasional", "new"]


def forecasts(sales):
    """One row per forecast, for the same products, days and months as backtest.replay.

    Also returns the products replay leaves out: they sold in the target month
    but had no sales in the window by the report day.
    """
    method = METHODS[METHOD]
    sales = sales.assign(month=sales["date"].dt.to_period("M"), day=sales["date"].dt.day)
    table = sales.pivot_table(index="code", columns="month", values="qty", aggfunc="sum", fill_value=0)
    made, left_out = [], []
    for today in pd.period_range(table.columns.min() + WINDOW - 1, LAST_FULL_MONTH - 1, freq="M"):
        past = table[[today - i for i in range(WINDOW - 1, 0, -1)]]
        this_month = sales[sales["month"] == today]
        for day in DAYS:
            so_far = this_month[this_month["day"] <= day].groupby("code")["qty"].sum()
            known = past.assign(so_far=so_far.reindex(table.index, fill_value=0))
            listed = known.sum(axis=1) > 0
            months_sold = (past[listed] > 0).sum(axis=1)
            made.append(pd.DataFrame({
                "day": day, "target": str(today + 1), "code": known.index[listed],
                "group": np.select([months_sold >= 4, months_sold >= 1], ["regular", "occasional"], "new"),
                "forecast": [method(v) for v in known[listed].to_numpy()],
                "sold": table.loc[listed, today + 1].to_numpy(),
            }))
            missed = table.loc[~listed, today + 1]
            left_out.append({"day": day, "forecasts": int((missed > 0).sum()), "sold": missed.sum()})
    made = pd.concat(made, ignore_index=True)
    made["error"] = (made["forecast"] - made["sold"]).abs()
    return made, pd.DataFrame(left_out).groupby("day").sum()


def by_group(f):
    g = f.groupby("group").agg(forecasts=("error", "size"), sold=("sold", "sum"), error=("error", "sum")).reindex(GROUPS)
    g.loc["total"] = g.sum()
    return pd.DataFrame({
        "forecasts": g["forecasts"].astype(int),
        "units sold": g["sold"].astype(int),
        "units of error": g["error"].astype(int),
        "% of units sold": 100 * g["sold"] / g.loc["total", "sold"],
        "% of total error": 100 * g["error"] / g.loc["total", "error"],
        "error %": 100 * g["error"] / g["sold"],
    }).round(1)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("xlsx")
    sales = load_sales(ap.parse_args().xlsx)
    made, left_out = forecasts(sales)
    original = replay(sales, {METHOD: METHODS[METHOD]}).groupby("day")[["products", "sold", "abs_error"]].sum()

    for day, f in made.groupby("day"):
        print(f"\n=== Report run on day {day} ===")
        print(by_group(f).to_string())

        n = math.ceil(len(f) * 0.01)
        worst = f.nlargest(n, "error")
        rest = f.drop(worst.index)
        print(f"Worst 1% ({n} forecasts): {100 * worst['error'].sum() / f['error'].sum():.1f}% of total error, "
              f"{100 * worst['sold'].sum() / f['sold'].sum():.1f}% of units sold; "
              f"by group {worst['group'].value_counts().to_dict()}")
        print(f"Error % without them: {100 * rest['error'].sum() / rest['sold'].sum():.1f}")

        o = original.loc[day]
        mine = (len(f), f["sold"].sum(), f["error"].sum())
        same = np.allclose(mine, (o["products"], o["sold"], o["abs_error"]), rtol=0, atol=1e-6)
        print(f"Original backtest: {int(o['products']):,} forecasts, {int(o['sold']):,} sold, "
              f"{int(o['abs_error']):,} error -> {'MATCHES' if same else 'DOES NOT MATCH'}")
        if not same:
            raise SystemExit("grouped totals do not match backtest.py")

        x = left_out.loc[day]
        print(f"Not forecast (no sales in the window by the report day): {int(x['forecasts']):,} product-months, {int(x['sold']):,} units, "
              f"{100 * x['sold'] / (x['sold'] + f['sold'].sum()):.1f}% of all units sold in the target months")


if __name__ == "__main__":
    main()
