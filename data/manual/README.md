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

*(Companion, not yet captured: the monthly per-report "Table 6. Legal Status of AA Discharges in [Month]" — e.g. Feb-2026 = 94 total: Restoration Limit 9 / Community 29 / Dischargeable 51 / Other 5. A monthly discharge series would require transcribing one Table 6 per report; deferred.)*
