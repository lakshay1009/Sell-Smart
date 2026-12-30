"""Prophet against the simple baselines, in three steps (from ml-service/):

    python evaluation/prophet_compare.py tune   data.xlsx outdir    4 settings, regular products, targets 2010-06 to 2011-01
    python evaluation/prophet_compare.py final  data.xlsx outdir    chosen setting only, all products, targets 2011-03 to 2011-11
    python evaluation/prophet_compare.py report data.xlsx outdir    scores the final test

Forecasting code is prophet_backtest.py. Runs are saved as they finish, so an
interrupted step continues where it stopped; a finished step will not run again.
"""
import argparse
import json
import os
import sys
import time
from multiprocessing import get_context
from pathlib import Path

import numpy as np
import pandas as pd

import prophet_backtest as p
from backtest import load_sales

FINAL = ("2011-03", "2011-11")
METHODS = ["prophet", "last_month", "average_3", "last_30"]
GROUPS = ["regular", "occasional", "new"]


def load(path, end):
    """Jobs with every baseline and the units actually sold; sales after `end` are dropped."""
    p.TUNE_END = pd.Period(end)
    sales = p.tuning_only(load_sales(path))
    matrix, jobs = p.daily_matrix(sales), p.make_jobs(sales)
    sold = matrix.T.groupby(matrix.columns.to_period("M").astype(str)).sum().T
    row, total = matrix.index.get_indexer(jobs["code"]), np.pad(matrix.to_numpy().cumsum(axis=1), ((0, 0), (1, 0)))
    at = matrix.columns.get_indexer(jobs["report"]) + 1
    jobs["last_30"] = (total[row, at] - total[row, at - 30]).astype(float)  # report day and the 29 before it
    jobs["sold"] = sold.to_numpy()[row, sold.columns.get_indexer(jobs["target"])]
    return matrix, jobs


def _one(item):
    i, job = item
    return {"i": i, **p._run(job)}


def run_all(matrix, jobs, settings, out, limit=None):
    done_file, rows_file = out.with_suffix(".done.json"), out.with_suffix(".csv")
    if done_file.exists():
        sys.exit(f"{out.name} already finished; it will not be run again")
    todo = [((i, s), (j.code, j.report, j.target, j.last_month, s)) for i, j in jobs.iterrows() for s in settings]
    todo = [todo[k] for k in np.random.default_rng(p.SEED).permutation(len(todo))][:limit]
    have = set()
    if rows_file.exists():
        have = set(zip(*pd.read_csv(rows_file, usecols=["i", "setting"]).to_numpy().T))
    left = [(i, job) for (i, s), job in todo if (i, s) not in have]
    print(f"{out.name}: {len(todo)} runs, {len(left)} left", flush=True)
    p._M, start, batch = matrix, time.perf_counter(), []
    with get_context("fork").Pool(os.cpu_count()) as pool:
        for n, r in enumerate(pool.imap_unordered(_one, left, chunksize=8), 1):
            batch.append(r)
            if len(batch) == 2000 or n == len(left):
                pd.DataFrame(batch).to_csv(rows_file, mode="a", header=not rows_file.exists(), index=False)
                batch = []
                if n % 20000 < 2000:
                    print(f"  {n} done, {time.perf_counter() - start:.0f}s", flush=True)
    r = pd.read_csv(rows_file)
    assert len(r) == len(todo) and not r.duplicated(["i", "setting"]).any()
    done_file.write_text(json.dumps({"runs": len(r), "wall_seconds_this_session": time.perf_counter() - start,
                                     "resumed_runs": len(have)}))
    print("finished", done_file.read_text(), flush=True)
    return r


def wape(error, sold):
    return 100 * error / sold


def tune(path, out, limit):
    matrix, jobs = load(path, "2011-01")
    jobs = jobs[jobs["group"] == "regular"]
    r = run_all(matrix, jobs, list(p.SETTINGS), out / "tune", limit)
    r = r.join(jobs[["day", "sold", "last_month"]], on="i")
    r["error"] = (r["forecast"] - r["sold"]).abs()
    r["signed"] = r["forecast"] - r["sold"]
    g = r.groupby("setting")[["error", "signed", "sold"]].sum()
    score = wape(g["error"], g["sold"])
    # lowest unrounded error; tie: no holidays, then 0.01
    best = min(p.SETTINGS, key=lambda s: (score[s], p.SETTINGS[s][1], p.SETTINGS[s][0]))
    d = r.groupby(["setting", "day"])[["error", "sold"]].sum()
    table = wape(d["error"], d["sold"]).unstack("day")
    table.insert(0, "all days", score); table["bias"] = wape(g["signed"], g["sold"])
    table["failed"] = (r["status"] == "failed").groupby(r["setting"]).sum()
    table["fallback"] = (r["status"] == "fallback").groupby(r["setting"]).sum()
    print("\nTUNING: regular products, targets 2010-06 to 2011-01, error %"); print(table.round(4).to_string())
    b = r[r["setting"] == best]
    print("last month's sales on the same forecasts:", round(wape((b.last_month - b.sold).abs().sum(), b.sold.sum()), 4))
    print("SELECTED:", best, dict(zip(("trend flexibility", "UK holidays"), p.SETTINGS[best])))
    (out / "selected.json").write_text(json.dumps({"setting": best, "scores": score.to_dict()}))


def final(path, out, limit):
    best = json.loads((out / "selected.json").read_text())["setting"]
    print("setting from tuning:", best)
    matrix, jobs = load(path, FINAL[1])
    jobs = jobs[jobs["target"].between(*FINAL)]
    run_all(matrix, jobs, [best], out / "final", limit)


def report(path, out):
    _, jobs = load(path, FINAL[1])
    jobs = jobs[jobs["target"].between(*FINAL)]
    r = pd.read_csv(out / "final.csv").set_index("i")
    f = jobs.join(r[["forecast", "status", "neg_days", "units_added", "newton", "setting"]]).rename(columns={"forecast": "prophet"})
    assert len(f) == len(r) == len(jobs) and f[METHODS].notna().all().all()
    for m in METHODS:
        f[m + "_e"] = (f[m] - f["sold"]).abs(); f[m + "_s"] = f[m] - f["sold"]
    print("setting", f.setting.unique(), "| forecasts per method", len(f))

    def table(x, by, kind="_e"):
        g = x.groupby(by)[[m + kind for m in METHODS] + ["sold"]].sum()
        return pd.DataFrame({m: wape(g[m + kind], g["sold"]) for m in METHODS})
    show = lambda title, t: print("\n" + title + "\n" + t.round(2).to_string())
    show("ERROR %, all products", table(f, "day")); show("ERROR %, group and day", table(f, ["group", "day"]).loc[GROUPS])
    show("BIAS % (+ over, - under), group and day", table(f, ["group", "day"], "_s").loc[GROUPS])
    s = f["prophet_s"]; o = f.assign(over=s.clip(lower=0), under=(-s).clip(lower=0), n_over=s > 0, n_under=s < 0)
    show("PROPHET units over and under", o.groupby(["group", "day"])[["over", "under", "n_over", "n_under", "sold"]].sum().loc[GROUPS])
    s = f["last_month_s"]; o = f.assign(over=s.clip(lower=0), under=(-s).clip(lower=0))
    show("LAST MONTH units over and under", o.groupby(["group", "day"])[["over", "under"]].sum().loc[GROUPS])
    for g in GROUPS:
        show(f"ERROR % by target month, {g}", table(f[f.group == g], ["target", "day"])[METHODS].unstack("day"))
        show(f"PROPHET BIAS % by target month, {g}", table(f[f.group == g], ["target", "day"], "_s")["prophet"].unstack("day"))
    only = f[f.status == "prophet"]
    show("ERROR %, Prophet-only forecasts (no fallback)", table(only, ["group", "day"]).loc[GROUPS])
    c = f.assign(fallback=f.status == "fallback", failed=f.status == "failed", neg=f.neg_days > 0)
    show("RUNS", c.groupby(["group", "day"]).agg(forecasts=("neg", "size"), fallback=("fallback", "sum"), failed=("failed", "sum"), retries=("newton", "sum"),
         neg_forecasts=("neg", "sum"), neg_days=("neg_days", "sum"), units_added=("units_added", "sum"), forecast_units=("prophet", "sum")).loc[GROUPS])
    print("\nWORST 1% of each method's own forecasts: share of its error / error % without them")
    for (d, m) in [(d, m) for d in p.pd.unique(f.day) for m in METHODS]:
        x = f[f.day == d]; w = x.nlargest(int(np.ceil(len(x) * .01)), m + "_e"); k = x.drop(w.index)
        print(f"  day {d:>2} {m:<10} {100 * w[m + '_e'].sum() / x[m + '_e'].sum():.1f}%  {wape(k[m + '_e'].sum(), k.sold.sum()):.1f}%  over {int((w[m + '_s'] > 0).sum())} under {int((w[m + '_s'] < 0).sum())}  {w.group.value_counts().to_dict()}")
    print("\nPASS MARKS (unrounded)")
    t = table(f, ["group", "day"]); ok = []
    reg = f[f.group == "regular"]; mon = table(reg, ["day", "target"])
    codes = reg.code.unique(); rng = np.random.default_rng(p.SEED); weights = rng.multinomial(len(codes), np.ones(len(codes)) / len(codes), 2000)
    for d in p.pd.unique(f.day):
        a, b = t.loc[("regular", d)], t.loc[("occasional", d)]
        wins = int((mon.loc[d, "prophet"] < mon.loc[d, "last_month"]).sum())
        lost = 100 * (reg[reg.day == d].status != "prophet").mean()
        tests = {"regular": a.prophet <= a.last_month - 5, "occasional": b.prophet <= b.last_month + 1, "consistency": wins >= 6,
                 "last 30 days": a.prophet < a.last_30, "fallback": lost < 20}
        ok += tests.values()
        print(f"  day {d}: regular {a.prophet:.4f} vs {a.last_month:.4f} - 5 | occasional {b.prophet:.4f} vs {b.last_month:.4f} + 1 | "
              f"months won {wins}/9 | last 30 days {a.last_30:.4f} | regular fallback+failed {lost:.2f}% -> " + ", ".join(f"{k} {'PASS' if v else 'FAIL'}" for k, v in tests.items()))
        x = reg[reg.day == d].groupby("code")[["prophet_e", "last_month_e", "last_30_e", "sold"]].sum().reindex(codes, fill_value=0).to_numpy()
        z = weights @ x; ci = lambda k: np.percentile(100 * (z[:, k] - z[:, 0]) / z[:, 3], [2.5, 97.5]).round(1)
        print(f"         95% range (resampling products), points Prophet is better: than last month {ci(1)}, than last 30 days {ci(2)}")
    print("ALL ACCURACY AND FALLBACK MARKS:", "PASS" if all(ok) else "FAIL")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("step", choices=["tune", "final", "report"]); ap.add_argument("xlsx"); ap.add_argument("outdir", type=Path)
    ap.add_argument("--limit", type=int, help="smoke test only")
    a = ap.parse_args(); a.outdir.mkdir(parents=True, exist_ok=True)
    report(a.xlsx, a.outdir) if a.step == "report" else {"tune": tune, "final": final}[a.step](a.xlsx, a.outdir, a.limit)
