# Analysis code

Code for every computed number, table and figure in a paper that uses this repository's data, and in its supplement.
[RESULTS_MAP.md](RESULTS_MAP.md) lists, section by section, which script and which saved result each one comes from.

## Setup

Python 3.13 on macOS or Linux. Start in this folder (`paper/`), which has its own `requirements.txt`:

    python3.13 -m venv .venv
    source .venv/bin/activate
    pip install -r requirements.txt
    cd code
    python its_analysis.py

Run every script from `code/`. They read the monthly tables in `data/derived/` (one level above this folder) and write to
`outputs/`, which already holds the results reported in the paper. To check a result, run its script and compare the
file. The results should be identical; PDF figures differ only in their time stamp.

## Scripts

Run `its_analysis.py` before `further_checks.py`, which also reads the saved `bms_attribution.json`. The rest can run in
any order.

| Script | Writes (in `outputs/`) | What it does |
|---|---|---|
| `its_analysis.py` | `its_results.json` | Break search, segmented regression, facilities, services, gradual-change models |
| `further_checks.py` | `further_checks_results.json` | Second break, long waits, demand, delay reasons, Bed Management System, service difference |
| `model_checks.py` | `model_checks_results.json` | Range of estimates across models, 13-search correction, long-wait count, earlier end dates |
| `supporting_numbers.py` | `supporting_numbers.json` | Averages, period comparisons and side checks quoted in the text |
| `spec_table.py` | `spec_table_results.json`, `.csv` | Specification table, error structures, precision of the break month |
| `multi_break_search.py` | `multi_break_results.json` | Several level shifts at once |
| `truncation_test.py` | `break_truncation_results.csv` | Break search on shorter series |
| `placebo_test.py` | `placebo_results.csv` | The same model at three other dates |
| `bms_window_test.py` | `bms_window_results.csv` | Leaves out February to June 2024 |
| `co_its.py` | `co_its_results.json` | Colorado, from January 2023 |
| `coverage_sim.py` | `coverage_results.json` | Coverage of the 95% intervals |
| `rho_sensitivity.py` | `rho_sensitivity.json` | Break search under higher autocorrelation (slow: an hour or more) |
| `stability_sweep.py` | `stability_results.json` | Break search across random seeds and bandwidths (slow: two hours or more; `--check` reruns one cell) |
| `fig1_three_measures.py` | `figures/Figure_1.pdf`, `.png` | Figure 1 |
| `fig_or.py` | `figures/fig_or.pdf`, `.png` | Figure 2 in color. `FIG_BW=1 FIG_PRINT=1 python fig_or.py` writes the black-and-white version, `fig_or_print.pdf`; `FIG_BW=1` alone replaces the color files |

`model_checks.py` can take half an hour; name a section to run only that one, for example
`python model_checks.py multiplicity`. `its_analysis.py`, `further_checks.py`, `bms_attribution.py`,
`vintage_stability.py`, `coverage_sim.py` and `stability_sweep.py` take `--check`, which compares a new run (one part of it for
the last two) with the saved result and writes nothing.

These need more than the monthly tables:

| Script | Writes | Needs |
|---|---|---|
| `bms_attribution.py` | `bms_attribution.json` | The monthly report PDFs in `data/raw/wa/` (a few minutes) |
| `vintage_stability.py` | `vintage_stability.json` | The PDFs, and the extraction code in `src/` (15 to 30 minutes) |
| `report_checks.py` | `report_checks.json` | The PDFs, and the extraction code in `src/` (15 to 30 minutes) |
| `case_records.py` | `case_records.json` | Internet access: it downloads the state's case-level workbooks |


## Reading the results

- **Search for a second change after April 2024.** This series has only 30 months, so this search leaves out at least five
  months at each end instead of six.
- **Names are labels, not claims.** No model is primary: the keys `primary_...` and `secondary_...`, and the label
  "single break (primary)", name the on-time share, the median wait and the plain single-break model. `search_break` is the
  month the search picked, April 2024. `placebo_test.py` fits the same model at other dates; the name is the usual term
  for that check and does not mean April 2024 was a treatment. The size of the April 2024 change depends on the
  model; the range is in `model_checks_results.json`.
- **Thirteen searches for a break month** were run on the Washington data: nine on the timeliness series (`multiplicity`) and four on the
  long-wait count (`backlog`). Only `model_checks.py` adjusts for the 13. The two
  searches that start at the November 2022 peak (`count_from_peak`, `log_count_from_peak`) are not valid tests, because the data
  chose their first month.
- **Which p-values are adjusted for the search over months.** Those from a simulated null, such as `p_search_robust`. Use
  the ones in `model_checks_results.json` (20,000 to 200,000 simulated series; 5,000 for each shortened series in
  `realtime`). `supporting_numbers.json` (`search_nulls`) and the second break in `further_checks_results.json` use fewer series
  (250 to 5,000), so they are less precise. Blocks named `sup_wald_unadjusted` hold the test statistic and
  p-values that are **not** adjusted for the search. Colorado's searches were not adjusted at all.
- **Colorado, monthly readings only.** The break this series gives (February 2025, Tier 1) falls in months whose values the
  special master did not reissue after the state found data errors, so it should not be relied on. In the series with all
  readings, some three-month averages overlap single months.
- **Short names.** `compliance` and `comp` are the on-time share, `med` the median wait, and `diff_` restoration minus jail
  evaluation. Keys with `artifact_share_surviving` give the percentage of restoration's change that would be left if jail
  evaluation's whole change were a reporting artifact that also affected restoration, on three scales.
- A stored p-value of 0.0 is either rounded (the true value is below 0.0005) or below the smallest number the calculation can give.
- Keys ending `ending_may_2026` repeat a check on the series cut at May 2026.

## Data

| File (`data/derived/`) | Content |
|---|---|
| `wa_trueblood_panel.parquet` | Washington monthly orders, completions, median days and on-time shares. The reports give no completion counts for January and February 2018, so completion totals and completion-weighted models cover 103 of the 105 months (the other two have zero weight; `n` in `spec_table_results.json` still counts them); the logit model uses the median count for those two |
| `wa_outliers.parquet` | Washington long-wait counts, September 2018 to April 2026. Four months have no value: December 2018, June 2019, October 2022 and January 2023. `model_checks.py` adds June 2019 (48 cases, read from the report) as a check |
| `wa_delay_reasons.parquet` | Washington delay reasons |
| `or_osh.parquet` | Oregon waits |
| `co_special_master.parquet` | Colorado waits |

`code/case_records_files.csv` lists the state's case-level workbooks with their addresses and checksums. The workbooks
hold no names, but they are records about individual people, so they are not copied here. `case_records.py` downloads
them to a temporary folder, deletes them when it has read them, and saves only summary figures. If the run is killed outright, the
downloads may stay in the temporary folder. If `CASE_RECORDS_DIR` is set, they are kept in that folder. A county has its own
row only with at least 20 admitted cases and at least five people who waited longer than 7 days. The other counties with at
least 20 cases are combined in one row. For counties with fewer than 20 cases, only their number and their total number of
cases are given; that total also includes any cases with no county or a tribal nation recorded. For other groups, a percentage is left empty where one to four people waited longer.

This keeps small county and group counts out of `case_records.json`. It is not a guarantee of anonymity, because the state
publishes the records. Other files repeat small monthly figures from the state's published reports, including months with a
single long wait, its length in days and the state's coded reason. The last workbook covers only the first part of
September 2026.

The group `felony, first or 180-day final` includes the orders the state labels "180 Day Final Felony".

### County data

`code/county_data/` holds public figures from United States federal agencies, copied unchanged. They are works of the United
States government, in the public domain in the United States, and are not covered by this repository's licenses.

| File | Source | SHA-256 |
|---|---|---|
| `Ruralurbancontinuumcodes2023.xlsx` | Rural-Urban Continuum Codes, 2023. USDA Economic Research Service, https://www.ers.usda.gov/data-products/rural-urban-continuum-codes | `aeaae451663c7ea70cd15ef26fdc991bebcaf3a39d658ab2133d321530777df5` |
| `Unemployment2023.xlsx` | Unemployment and median household income for counties, 2000-22 edition (the page now offers a later one). USDA Economic Research Service, https://www.ers.usda.gov/data-products/county-level-data-sets | `dcbbd65860f453ea0430fd3c32695119b668455c56edc1090c74ffd3685c793c` |
| `acs_wa_counties_2023.json` | American Community Survey 2019-2023 five-year estimates, tables B02001 and B03003, Washington counties. U.S. Census Bureau, https://api.census.gov/data/2023/acs/acs5 | `309c7cccad0911b2d2395e072bdc16bb78cfb67e85bb41229e4c094d8d650084` |

The income used is the 2021 median household income in the Economic Research Service file, which takes it from the Census
Bureau's Small Area Income and Poverty Estimates; that file's unemployment figures come from the Bureau of Labor Statistics.
This product uses the Census Bureau Data API but is not endorsed or certified by the Census Bureau.
