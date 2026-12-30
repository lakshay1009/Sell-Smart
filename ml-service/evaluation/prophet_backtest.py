"""Prophet trial: forecasting code, leak check and timing. Prints no accuracy.

Only the tuning period is used (targets 2010-06 to 2011-01): every sale after
31 Jan 2011 is dropped on loading, so the final test months stay unseen.

    python evaluation/prophet_backtest.py check|trial|speed|parallel path/to/online_retail_II.xlsx      (from ml-service/)

Needs prophet, installed in the evaluation environment only.
"""
import os

for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_v, "1")  # one run = one core

import argparse
import logging
import resource
import time
from multiprocessing import get_context

import numpy as np
import pandas as pd
from prophet import Prophet

import error_by_group
from backtest import METHODS, load_sales

SEED = 42
MIN_DAYS = 60  # first-sale day and report day both counted
TUNE_END = pd.Period("2011-01")
SPEED_DATE = pd.Timestamp("2010-12-30")
SETTINGS = {"A": (0.05, False), "B": (0.05, True), "C": (0.01, False), "D": (0.01, True)}
BASELINES = {"last_month": "Last month's sales", "average_3": "3-month average"}


class _Newton(logging.Handler):
    """Counts Prophet's own retries with a second optimiser."""
    count = 0

    def emit(self, record):
        _Newton.count += "Newton" in record.getMessage()


logging.getLogger("cmdstanpy").disabled = True
_log = logging.getLogger("prophet")
_log.handlers, _log.propagate = [_Newton()], False


# ── Data ─────────────────────────────────────────────────────────────────────
def tuning_only(sales):
    return sales[sales["date"] <= TUNE_END.end_time]


def daily_matrix(sales):
    """Units per product per calendar day, 0 where nothing sold."""
    days = pd.date_range(sales["date"].min(), TUNE_END.end_time.normalize())
    return sales.pivot_table(index="code", columns="date", values="qty", aggfunc="sum",
                             fill_value=0).reindex(columns=days, fill_value=0)


def make_jobs(sales):
    """One row per tuning forecast: the same products, days and groups as error_by_group.py."""
    error_by_group.LAST_FULL_MONTH = TUNE_END
    made = {}
    for col, name in BASELINES.items():
        error_by_group.METHOD = name
        made[col] = error_by_group.forecasts(sales)[0]
    jobs = made["last_month"][["day", "target", "code", "group"]].copy()
    for col in BASELINES:
        jobs[col] = made[col]["forecast"].astype(float)
    month = pd.PeriodIndex(jobs["target"], freq="M") - 1
    jobs["report"] = month.start_time + pd.to_timedelta(np.minimum(jobs["day"], month.days_in_month) - 1, unit="D")
    return jobs


def history(matrix, code, report):
    """Daily units from first sale to the report day. Later days are cut off here."""
    row = matrix.loc[code, :report]
    return row.iloc[int(np.argmax(row.to_numpy() > 0)):]


def last_30_days(matrix, code, report):
    return float(matrix.loc[code, report - pd.Timedelta(days=29):report].sum())


# ── Forecast ─────────────────────────────────────────────────────────────────
def forecast(matrix, code, report, target, baseline, setting):
    past = history(matrix, code, report)
    out = {"status": "prophet", "days": len(past), "neg_days": 0, "units_added": 0.0, "newton": 0, "error": ""}
    if len(past) < MIN_DAYS:
        return {**out, "status": "fallback", "forecast": baseline}
    trend, holidays = SETTINGS[setting]
    before = _Newton.count
    try:
        model = Prophet(changepoint_prior_scale=trend, yearly_seasonality=False,
                        weekly_seasonality=True, daily_seasonality=False)
        if holidays:
            model.add_country_holidays("UK")
        model.fit(pd.DataFrame({"ds": past.index, "y": past.to_numpy(dtype=float)}))
        month = pd.Period(target)
        ahead = pd.DataFrame({"ds": pd.date_range(report + pd.Timedelta(days=1), month.end_time.normalize())})
        daily = model.predict(ahead).set_index("ds")["yhat"].loc[month.start_time:]
        if len(daily) != month.days_in_month or not np.isfinite(daily).all():
            raise ValueError("missing or non-finite forecast")
    except Exception as e:  # a failed run uses the baseline and is counted
        return {**out, "status": "failed", "forecast": baseline, "error": f"{type(e).__name__}: {e}"[:200]}
    kept = daily.clip(lower=0)
    return {**out, "forecast": float(kept.sum()), "neg_days": int((daily < 0).sum()),
            "units_added": float((kept - daily).sum()), "newton": _Newton.count - before}


_M = None


def _run(job):
    code, report, target, baseline, setting = job
    start = time.perf_counter()
    out = forecast(_M, code, report, target, baseline, setting)
    out.update(seconds=time.perf_counter() - start, setting=setting, code=code, pid=os.getpid(),
               python_mb=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024,
               stan_mb=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1024)
    return out


def run(matrix, jobs, settings, workers):
    """Returns (one row per run, wall-clock seconds)."""
    global _M
    _M = matrix
    todo = [(j.code, j.report, j.target, j.last_month, s) for j in jobs.itertuples() for s in settings]
    todo = [todo[i] for i in np.random.default_rng(SEED).permutation(len(todo))]
    if workers == 1:
        _run(todo[0])  # warm-up, not counted
        start = time.perf_counter()
        rows = [_run(t) for t in todo]
        return pd.DataFrame(rows), time.perf_counter() - start
    with get_context("fork").Pool(workers) as pool:
        pool.map(_run, todo[:workers * 2], chunksize=1)  # warm-up, not counted
        start = time.perf_counter()
        rows = pool.map(_run, todo, chunksize=8)
        return pd.DataFrame(rows), time.perf_counter() - start


def report_run(label, r, wall, workers):
    p = r[r["status"] == "prophet"]
    print(f"\n{label}: {len(r)} runs, {workers} at a time, wall {wall:.1f}s = {wall / len(r):.4f}s per run")
    print("  status", r["status"].value_counts().to_dict(), "| optimiser retries", int(r["newton"].sum()))
    print(f"  seconds per Prophet run: median {p.seconds.median():.3f}, mean {p.seconds.mean():.3f}, slowest {p.seconds.max():.3f}"
          f" | mean history {p.days.mean():.0f} days")
    print(f"  negative: {(p.neg_days > 0).sum()} of {len(p)} forecasts, {p.neg_days.sum()} days, {p.units_added.sum():.0f} units added")
    print(p.groupby("setting").agg(runs=("days", "size"), mean_s=("seconds", "mean"), neg_forecasts=("neg_days", lambda x: (x > 0).sum()),
                                   neg_days=("neg_days", "sum"), units_added=("units_added", "sum")).round(3).to_string())
    print(f"  peak memory: Python {r.python_mb.max():.0f} MB per process, Stan {r.stan_mb.max():.0f} MB per process")
    for e in r.loc[r.status == "failed", "error"].unique()[:5]:
        print("  FAILED:", e)


# ── Steps ────────────────────────────────────────────────────────────────────
def pick(values, n):
    return sorted(np.random.default_rng(SEED).choice(sorted(set(values)), n, replace=False))


def speed_jobs(jobs):
    regular = jobs[(jobs["report"] == SPEED_DATE) & (jobs["group"] == "regular")]
    print("regular products on", SPEED_DATE.date(), len(regular))
    return regular[regular["code"].isin(pick(regular["code"], 500))]


def check(sales, jobs, matrix):
    """Scramble every sale after the report day; nothing forecast on that day may change."""
    dates = pd.to_datetime(["2010-05-05", "2010-08-15", "2010-11-30", "2010-12-30"])
    rng = np.random.default_rng(SEED)
    compared = moved = 0
    for date in dates:
        late = (sales["date"] > date).to_numpy()
        changed = sales.copy()
        changed.loc[late, "qty"] = rng.integers(1, 5000, late.sum())
        m2, j2 = daily_matrix(changed), make_jobs(changed)
        a, b = (j[j["report"] == date].reset_index(drop=True) for j in (jobs, j2))
        pd.testing.assert_frame_equal(a, b)  # same products, groups and baselines
        assert matrix.loc[:, date + pd.Timedelta(days=1):].to_numpy().sum() != m2.loc[:, date + pd.Timedelta(days=1):].to_numpy().sum()
        codes = pick(a["code"], 15)
        for j in a[a["code"].isin(codes)].itertuples():
            assert last_30_days(matrix, j.code, date) == last_30_days(m2, j.code, date)
            for s in SETTINGS:
                args = (j.code, date, j.target, j.last_month, s)
                x, y = forecast(matrix, *args), forecast(m2, *args)
                assert x == y, (args, x, y)
                compared += x["status"] == "prophet"
            # control: a change ON the report day must be noticed
            m3 = matrix.loc[[j.code]].copy()
            m3.loc[j.code, date] += 500
            x, y = forecast(matrix, *args), forecast(m3, *args)
            moved += x["status"] == "prophet" and x["forecast"] != y["forecast"]
        print(date.date(), f"{late.sum()} later rows scrambled; {len(a)} listings, groups and baselines identical")
    print(f"PASS: {compared} Prophet forecasts identical after scrambling later sales")
    print(f"control: {moved} of {compared // len(SETTINGS)} forecasts moved when report-day sales changed")
    one = matrix.iloc[[0]] * 0
    for n, want in ((59, "fallback"), (60, "prophet")):
        d = pd.Timestamp("2010-12-30")
        t = one.copy(); t.loc[:, d - pd.Timedelta(days=n - 1):d] = 1
        got = forecast(t, t.index[0], d, "2011-01", 1.0, "A")
        assert got["status"] == want and got["days"] == n
    print("PASS: 59 days uses the fallback, 60 days uses Prophet")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("step", choices=["check", "trial", "speed", "parallel"])
    ap.add_argument("xlsx")
    a = ap.parse_args()
    sales = tuning_only(load_sales(a.xlsx))
    jobs, matrix = make_jobs(sales), daily_matrix(sales)
    print("sales used:", sales["date"].min().date(), "to", sales["date"].max().date(), "| targets", jobs["target"].min(),
          "to", jobs["target"].max(), "| forecasts", len(jobs))
    cores = os.cpu_count()
    if a.step == "check":
        check(sales, jobs, matrix)
    elif a.step == "trial":
        mine = jobs[jobs["code"].isin(pick(jobs["code"], 50))]
        print("50 products:", len(mine), "forecasts", mine["group"].value_counts().to_dict())
        r, wall = run(matrix, mine, list(SETTINGS), cores)
        report_run("TRIAL", r, wall, cores)
    elif a.step == "speed":
        r, wall = run(matrix, speed_jobs(jobs), ["B"], 1)
        report_run("SPEED TEST, setting B", r, wall, 1)
        print(f"  {wall / 60:.2f} minutes for {len(r)} products (mark: under 30) -> {'PASS' if wall < 1800 else 'FAIL'}")
    else:
        regular = jobs[jobs["group"] == "regular"]
        r, wall = run(matrix, regular.sample(500, random_state=SEED), list(SETTINGS), cores)
        report_run("TUNING-LIKE, 500 random regular forecasts x 4 settings", r, wall, cores)
        r, wall = run(matrix, speed_jobs(jobs), list(SETTINGS), cores)
        report_run("30 DEC 2010, 500 products x 4 settings", r, wall, cores)


if __name__ == "__main__":
    main()
