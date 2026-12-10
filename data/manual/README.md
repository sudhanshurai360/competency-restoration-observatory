# `data/manual/` — hand-transcribed source tables (the reproducibility EXCEPTION)

Everything else in Competency Restoration Observatory regenerates from source PDFs by code and is gated by `verify.py`.
The tables here **cannot** be text-parsed (rotated-column-header grids that scramble under
`extract_text` / `extract_tables`), so they are **transcribed by eye from the source PDF and
kept human-readable so anyone can validate them against the page.** This is the honest,
proportionate technique for small, slowly-changing tables — NOT an ongoing parser to maintain.

## `or_discharge_outflow.csv` — Oregon A&A discharge-by-reason (the "how people leave the queue" / restoration-limit story)
- **SOURCE:** `data/raw/or/2026.03.16-Oregon-Mink-Bowman-Court-Monitor-Report.pdf`, **page 14**, *"Table 5. Discharge Data Related to the 9/1/22 Order by the Federal Court."*
- **Buckets** (as the report groups them; 2022 is split by the 9/1/22 federal order): 2021, 2022 Jan–Aug, 2022 Sep–Dec, 2023, 2024, 2025, 2026 Jan–Feb (partial).
- **Rows:** Restoration Limit (released because the statutory time cap was reached — Oregon's distinctive outflow), Community Restoration, Dischargeable Finding (Able / Never Able / Med Never), Other, Grand Total. Restoration Limit / Community Restoration are blank pre-9/1/22 (the order created those categories).
- **Verified 2026-07-11:** every column's parts sum to its Grand Total, and each Dischargeable sub-row sums to Dischargeable total. Read by eye from the rendered page.
- **TO VALIDATE:** open the source PDF at page 14, Table 5, and compare each cell to this CSV.
- **TO UPDATE** (when a newer court-monitor report drops): render the new report's Table 5, replace the values, bump `source_report` / `as_of`, re-check the sums. ~5 minutes, quarterly.
- **Checked 2026-12-09** against the two newer reports added in v2.1.0 (June 6 and September 13,
  2026): neither contains this table. Both reports' own "Table 5" is a different table that
  quarter (AA-discharge legal-status / active FES cases) -- this cumulative discharge-by-reason
  table does not appear in every report. Not a missed update; still `as_of: 2026-03`, genuinely
  the most recent edition of this specific table available.

*(Companion, not yet captured: the monthly per-report "Table 6. Legal Status of AA Discharges in [Month]" — e.g. Feb-2026 = 94 total: Restoration Limit 9 / Community 29 / Dischargeable 51 / Other 5. A monthly discharge series would require transcribing one Table 6 per report; deferred.)*

## `ABX.18.xlsx` — DSHS's own compliance series (external comparator, not extracted/parsed)

A different kind of exception from `or_discharge_outflow.csv` above: not a hand-transcription of an
unparseable table, but a **directly-downloaded external file**, included here only so the
manuscript's comparison to it is hash-verifiable rather than a bare assertion.

- **Why it's here:** the manuscript claims novelty ("no open longitudinal series tracking
  compliance... month by month"). DSHS in fact publishes its own such series as an Agency
  Performance Metric. That claim needs a fetched, hashed, dated source before it can be cited
  accurately.
- **SOURCE:** `https://www.dshs.wa.gov/data/metrics/ABX.18.xlsx` (fetched 2026-07-29, HTTP 200,
  38,438 bytes, sha256 `9bc2413a390289f4fda6c66aa43fcd5df1c604178c5fac2772ec379b923cdacb`). Hub:
  `https://www.dshs.wa.gov/office-of-the-secretary/performance-metrics`.
- **What it actually measures** (confirmed by reading the file's own `ABX.18 Notes` sheet, not
  assumed): average days from the start of a jail wait for inpatient restoration to order
  completion, among orders completed that month. **Completion** = admitted to a BHA facility, OR
  order dismissed/withdrawn, OR the individual physically released from jail. **Threshold used**
  (`ABX.18b`) is "percent completed within 14 days or fewer" — the lenient standard, not the strict
  7-day-from-signature measure this project reports. **Coverage:** starts 2021-07 (this project's
  panel starts 2018-01, i.e. runs ~3.5 years longer on the front end).
- **NOT ingested anywhere in the pipeline** — no parser reads this file, it feeds no parquet, and
  it is not part of `harmonize.py`'s cross-state panel. It exists solely as a hashed citation
  target for one sentence in the manuscript's novelty claim.
- **TO UPDATE:** if the manuscript is revised after DSHS republishes this file, re-fetch, re-hash,
  and update this entry — do not cite a number from it without re-checking the live file first,
  since DSHS's own note states the underlying data "is dynamic... numbers may differ from one
  report to the next."
