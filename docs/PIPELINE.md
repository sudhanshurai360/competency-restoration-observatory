# How the data are extracted

```
data/raw/<state>/*.pdf                      source documents
   |   wa_trueblood.py, wa_outliers.py, or_osh.py, co_special_master.py
data/derived/*.parquet                      one table per script (two for wa_outliers.py)
   |   harmonize.py
data/derived/panel_cross_state.parquet      Washington and Oregon in one table
```

`verify.py` repeats this from the source documents and compares the result with the checksums in `results/canonical.json`.

## Scripts (`src/`)

| File | Purpose |
|---|---|
| `wa_trueblood.py` | Washington panel from the "Class Member Status" tables of the monthly reports. Each report covers 13 months; where reports overlap, the latest is used |
| `wa_outliers.py` | Washington long-wait counts and delay reasons, from reports through June 2026 |
| `or_osh.py` | Oregon series from the neutral-expert and court-monitor reports |
| `co_special_master.py` | Colorado series from the special-master reports. Two pages of the November 28, 2024 report have an unreadable font and are read by OCR |
| `harmonize.py` | Puts Washington and Oregon in one table |
| `checks.py` | Compares selected extracted values with values read by hand from the reports, for all three states |
| `verify.py`, `_gate_core.py` | Run all checks |
| `config.py`, `_util.py` | Paths, report addresses and a checksum function |

## Running

```bash
cd src
python wa_trueblood.py            # rebuild the Washington panel from the source documents
python wa_outliers.py             # rebuild the long-wait and delay-reason tables
python or_osh.py                  # rebuild the Oregon table
python co_special_master.py       # rebuild the Colorado table
python harmonize.py               # rebuild the shared table
python verify.py                  # run all checks; ends with "PASSED — 0 failure(s)"
```

To extend the data, `python wa_trueblood.py --current` downloads newer reports into `data/raw/wa/` and writes a separate, longer
panel. `verify.py` then lists the new files as unlisted, until they are removed or `python verify.py --commit` records new
checksums.

The download looks at the addresses the state has used so far. If a report is "not found at the known addresses", save it by hand as
`data/raw/wa/Trueblood-Report-YYYY-MM.pdf` and run the command again.

Tables 6 to 11 of the January 2026 report have no month labels, so those months come from the reports before and after it. No
report for December 2022 or March 2023 was found. One Washington report, May 2016, covers no month of the published panel. The
three Oregon files whose names start with `PLD` are court filings kept for reference; no value is taken from them.

## Data dictionary

### `wa_trueblood_panel.parquet` (1,093 rows)

| Column | Meaning |
|---|---|
| `period` | Month (`YYYY-MM`), January 2018 to September 2026 |
| `facility` | `WSH` Western State Hospital (restoration before August 2018 includes the residential facilities), `ESH` Eastern State Hospital, `RTF` residential treatment facilities, `OCRP` outpatient program, `TOTAL` all facilities except the outpatient program |
| `stage`, `setting` | Evaluation or restoration; inpatient, jail or outpatient |
| `orders_signed` | Court orders signed in the month |
| `orders_completed` | Court orders completed in the month. The reports count an order as completed when the person is admitted (for jail evaluation, when the report is sent to the court), when the order is withdrawn or dismissed, or when the person is no longer waiting in jail |
| `avg_days_to_completion`, `median_days_to_completion` | Days from order to completion |
| `pct_within_deadline` | First on-time share the report prints. For inpatient restoration, inpatient evaluation and the outpatient program: percent completed within 7 days of the order's signature. For jail evaluation: within 14 days of signature |
| `pct_within_alt2`, `pct_within_alt3` | The report's second and third on-time shares. For inpatient restoration, inpatient evaluation and the outpatient program: within 7 days of receipt, and within 7 days of receipt or 14 days of signature. For jail evaluation: within 14 days of receipt, and within 14 days of receipt or 21 days of signature. Do not combine jail evaluation with the other services |
| `state` | `WA` |
| `report`, `source_url`, `source_sha` | The report the row comes from; its file name again (the address is in `SOURCES.csv`); the first 12 characters of its SHA-256 checksum |

Months in which a facility reports neither an average nor a median wait have no row: 24 for the outpatient program and one for
inpatient evaluation at `WSH` (April 2020). Three of them had orders signed, which are therefore not in the table.

For November 2018, reports from April 2019 on print 0% within 7 days of signature for every inpatient service, while the share within
7 days of receipt is 8% to 17% and earlier reports print other values. The 0% is probably an error in the reports. It is kept as printed.

### `wa_outliers.parquet`

| Column | Meaning |
|---|---|
| `period_mature`, `service` | Month the counts refer to (two months before the report); service |
| `n_spans` | Number of cases in the report's outlier table: waits past its threshold (more than 40 days for inpatient restoration) |
| `min_days`, `max_days` | Shortest and longest wait among them, as printed. Two printed maximums are errors according to later statements in the reports: 601 days for restoration in December 2023 (correct: 69) and 355 days for jail evaluation in January 2026 (correct: 39) |
| `max_days_raw`, `max_days_disclaimed` | The same value as `max_days`; whether the report marks it as an error with an asterisk (December 2023 only) |
| `period_note`, `definition_era` | Not used (empty) |
| `report`, `source_sha` | As above |

Some months are missing, more often for the two evaluation services. A missing row does not mean zero. Restoration has no row for
December 2018, June 2019, October 2022 and January 2023 (the last two because the reports two months later were not found).

### `wa_delay_reasons.parquet`

`period_mature` and `service` as above; `reason_raw` and `reason` are the reason as printed, `reason_key` a uniform version of
it, and `n` the number of cases. Only the reports' table of admission delay reasons is included, not the separate table of
evaluator delay reasons. `Not Applicable` means that none of the listed reasons applied, or that the
case met its deadline and no reason was recorded. The reports of February to May 2021 say that cases marked `Unknown` (data months
December 2020 to March 2021) should read `Bed Availability`; the printed label is kept. A case can have more than one reason.
`period_note` is not used (empty).

### `or_osh.parquet` and `co_special_master.parquet`

One value per row: `period`, `metric`, `value`, and the report it comes from.

| Oregon `metric` | Meaning |
|---|---|
| `admits`, `orders_received` | Aid-and-assist patients admitted, and orders received, in the month |
| `avg_wait_days` | Average days waited by people admitted in the month. Not every average in the reports is included: those given only in the 1st, 5th, 8th and 9th neutral-expert reports are missing (15.4 days for December 2021, 28.5 at the end of November 2022, 20.4 at the end of March 2023, 6.6 in the 8th report and 7.0 in the 9th). The value for December 2025 (22.7) is the figure the report gives for 3 December 2025, not for the full month |
| `pct_within_7day` | Percent of the month's admissions within 7 days |
| `waitlist_stock`, `waitlist_stock_avg_days` | People on the admission list at the start of the month (28 January for January 2022), and their average days waiting so far |
| `waitlist_count` | People on the waitlist at the end of the month, as stated in the text |
| `waitlist_eom_count`, `waitlist_eom_avg_days` | People waiting, and their average days, on the last day of the month |
| `census_*`, `beds_licensed`, `beds_active` | Hospital census by legal status, and beds |
| `contempt_fines_accrued_musd` | Contempt fines accrued to date, in millions of dollars |

| Colorado `metric` | Meaning |
|---|---|
| `tier_wait_days_restoration` | Average days waited for inpatient restoration, by priority tier (`tier` 1 has a 7-day deadline; tier 2 a longer, phased one) |
| `tier_waitlist_count` | People waiting, by tier: on the last day of the month from 2023, and a daily average in 2020 |

`is_multi_month_avg` marks Colorado values that average more than one month; `period` is then the last of those months.
Where the reports print both a three-month average and a figure for its last month alone, the table has only the average.
`pdf_page` is the page of the report. In 2025 the special master adjusted the Tier 1 averages from February 2025 on, after the
state found data errors. The adjusted averages are used where a later report prints them. The single-month Tier 1 values for
February, March, May and June 2025 come from earlier tables and were not adjusted; the adjusted quarterly averages are lower.

### `panel_cross_state.parquet`

| Column | Meaning |
|---|---|
| `state`, `period`, `unit`, `stage` | State, month, facility and service |
| `wait_days`, `wait_stat`, `wait_basis` | Days waited; whether it is a median (Washington) or a mean (Oregon); whether it runs to completion or to admission |
| `compliance_pct`, `deadline_days` | Percent within the deadline, and the deadline |
| `waitlist_count` | People waiting (Oregon, two months only) |
| `has_decree` | Whether a federal order sets the deadline (true for both states) |
| `is_aggregate` | True for Washington's all-facility rows; leave these out when adding up facilities |
| `source_sha` | Checksum of the source report (Washington) or name of the source table (Oregon) |
