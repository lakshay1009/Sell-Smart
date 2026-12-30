# Prophet evaluation: result and record

**Conclusion: Prophet does not meet the agreed acceptance criteria.** All six checks had to pass; four of them failed.
Prophet will not be integrated or retuned. The live app is unchanged.

The question was whether Prophet predicts next month's units per product better than last month's sales.

- Data: Online Retail II (UK-based online retailer, December 2009 to December 2011), all countries
- Tuning: June 2010 to January 2011, regular products only, four settings
- Setting used: C (trend flexibility 0.01, no UK holidays)
- Final test: March to November 2011, setting C only, run once, 88,985 forecasts per method
- Error: total units wrong ÷ total units sold, so lower is better
- Product groups, by months with sales in the previous five: regular 4-5, occasional 1-3, new 0

## The six checks

| # | Check | Day 5 | Day 15 | Day 30 | Result |
|---|---|---|---|---|---|
| 1 | Regular: at least 5 points better than last month's sales | FAIL | FAIL | FAIL | **FAIL** |
| 2 | Occasional: no more than 1 point worse than last month's sales | FAIL | FAIL | FAIL | **FAIL** |
| 3 | Regular: lower error than last month's sales in at least 6 of 9 months | FAIL | FAIL | PASS | **FAIL** |
| 4 | Regular: lower error than the last 30 days' sales | FAIL | FAIL | FAIL | **FAIL** |
| 5 | Fallbacks under 20% of regular forecasts | PASS | PASS | PASS | **PASS** |
| 6 | Speed: 500 products in under 30 minutes | not per day | not per day | not per day | **PASS** |

Checks 1-5 had to pass on each report day. Pass or fail was decided on unrounded values.

| # | Values behind the result | Day 5 | Day 15 | Day 30 |
|---|---|---|---|---|
| 1 | Prophet error, regular | 68.4260% | 65.8014% | 61.6170% |
| 1 | Needed (last month's 62.6801% minus 5) | 57.6801% | 57.6801% | 57.6801% |
| 2 | Prophet error, occasional | 91.9570% | 90.5113% | 82.3843% |
| 2 | Needed (last month's 69.3277% plus 1) | 70.3277% | 70.3277% | 70.3277% |
| 3 | Months won, regular | 0 of 9 | 4 of 9 | 7 of 9 |
| 4 | Last 30 days error, regular | 61.2665% | 58.8723% | 56.7773% |
| 5 | Regular fallbacks and failures | 0% | 0% | 0% |

Check 6 took 56.1 seconds in Step 2, on a 4-core machine. It used setting B (with UK holidays), because C had not been chosen yet.

## Early exposure to final-period baseline scores

Some baseline scores for the final period were seen before the final test. No Prophet result for that period was seen early.

1. **Planned (Step 1).** Final-period scores for last month's sales and the 3-month average were calculated and reported. The pass marks were agreed with these known.
2. **Not planned (Step 3).** At 20:23 UTC on 29 December 2026, while tuning was running, the report code was tested on made-up forecasts equal to last month's sales. Most last-30-days scores were hidden, but the output still showed:
   - its error across all products without its worst 1% of forecasts: 54.7% on day 15 and 52.7% on day 30
   - that its regular-product error was no higher than last month's sales on any report day
   - counts of its worst 1% by product group and by over- or under-forecasting

**Effect on the Prophet result: none found.**
- The rules, the four settings and the pass marks were already approved.
- Both scripts were finished before the exposure and have not changed since (checked by file hash).
- The setting was chosen by a fixed rule, from tuning months only.

**Effect on last 30 days:** its final-period scores are now fully known, so this period cannot serve as an unseen test for it.

## Last 30 days: promising, for a separate future evaluation

This method uses the units sold on the report day and the 29 days before it. It was only a comparison here. **It has not been accepted for use.**

| Error, final period | Day 5 | Day 15 | Day 30 |
|---|---|---|---|
| Regular: last 30 days | 61.27% | 58.87% | 56.78% |
| Regular: last month's sales | 62.68% | 62.68% | 62.68% |
| Regular: points better | 1.4 | 3.8 | 5.9 |
| Occasional: last 30 days | 67.42% | 61.51% | 57.60% |
| Occasional: last month's sales | 69.33% | 69.33% | 69.33% |
| Occasional: points better | 1.9 | 7.8 | 11.7 |

- It would miss the 5-point mark set for Prophet on days 5 and 15.
- For regular products it beat last month's sales in 6, 7 and 8 of 9 months (days 5, 15 and 30). It lost in April on every report day.
- For new products it gives the same forecast as the current baselines, so it adds nothing there.
- A future evaluation needs its own pass marks, agreed beforehand, and sales data not used here.
- These results are from one retailer in 2009-2011 and may not match other shops.

## Files

In the repository, on branch `test/prophet-backtest` only (not merged into `main`):

| File | Purpose |
|---|---|
| `ml-service/evaluation/prophet_backtest.py` | Forecasting code, leakage checks and speed test (Step 2) |
| `ml-service/evaluation/prophet_compare.py` | Tuning, final test and scoring (Step 3) |
| `ml-service/evaluation/PROPHET_RESULTS.md` | This record (Step 4) |

In temporary session storage, outside the repository, under `/tmp/claude-0/s/333194844641/scratchpad/`:

| File | Purpose |
|---|---|
| `work/step3/report.txt` | Full scores by group, month and report day |
| `work/step3/final.csv` | The 88,985 final-test forecasts |
| `work/step3/tune.csv` | The 218,856 tuning forecasts |
| `work/step3/selected.json` | Chosen setting and the four tuning scores |
| `work/step3/tune.done.json`, `work/step3/final.done.json` | Run counts and runtimes |
| `data/online_retail_II.xlsx` | Dataset, downloaded from UCI |
| `venv/` | Evaluation environment, including Prophet |
| `work/*.py` | One-off checks from Steps 1-3 |

The files in temporary session storage are lost if the session is reclaimed. They are not in the repository.

SHA-256:

- `prophet_backtest.py`: `711a3d2f67c3cf623e2be30625850f74ba655fb9bd521d3ba21682d7db9b0060`
- `prophet_compare.py`: `c215831f4e5c7e97dcec07cc2a01a8b3256b0f32ab02a694e226585792d68930`
- `final.csv`: `3caf643844c30d46e586fad93464ac0b8cf5f9d683c1b0d700225528c2938db8`
- `report.txt`: `ba2743e909f49a9a26a8855f6935c20369fbedbf019a43deca653c6182913729`
- `online_retail_II.xlsx`: `bcbe73b35f5b7babf197fb0cb983a11f5d9ff929078d4aa53d171b1f2df2e980`

Versions: Prophet 1.6.0, holidays 0.111, cmdstanpy 2.0.0, pandas 3.0.5, numpy 2.5.3, Python 3.13.18.
