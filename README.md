# Competency Restoration Observatory: An Open, Reproducible Panel of Federal Competency-Restoration Decree Compliance (Washington, Oregon, and Colorado)

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.21436450.svg)](https://doi.org/10.5281/zenodo.21436450)

Monthly and periodic measures of how long people found incompetent to stand trial wait for competency services, taken from
public court-monitoring and state reports, with the code that extracts them and the source documents. Washington and Oregon
share one table. Colorado is a separate series.

## Contents

| Folder or file | Content |
|---|---|
| `data/derived/` | The extracted tables (see below) |
| `data/raw/` | The 126 source documents, unchanged. Terms are in `data/raw/NOTICE` |
| `SOURCES.csv` | Source and SHA-256 checksum of every source document |
| `src/` | Code that extracts the tables from the source documents, and `verify.py`, which checks them |
| `results/canonical.json` | Recorded checksums that `verify.py` compares against |
| `paper/` | Statistical analysis code that uses these data, with its saved results. It has its own `README.md` and `requirements.txt` |
| `docs/PIPELINE.md` | How the extraction works, and the data dictionary |

| Table in `data/derived/` | Content |
|---|---|
| `wa_trueblood_panel.parquet` | Washington: orders, completions, waits and on-time shares by month, facility and service, January 2018 to September 2026 |
| `wa_outliers.parquet` | Washington: number of long waits by month and service, and the longest wait, September 2018 to April 2026 |
| `wa_delay_reasons.parquet` | Washington: reasons the state gave for delays in admission, March 2020 to April 2026 |
| `or_osh.parquet` | Oregon: waits, waitlist, admissions, beds and census at the state hospital |
| `co_special_master.parquet` | Colorado: waits and waitlist by priority tier |
| `panel_cross_state.parquet` | Washington and Oregon in one table |

The states publish different measures at different intervals. In the shared table, `wait_basis`, `wait_stat` and
`is_aggregate` say what each value measures. Do not average or compare values with different labels.

## Setup and checks

Python 3.13:

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python src/verify.py
```

Ten Colorado values come from two pages that must be read by OCR, which also needs the Tesseract program (see
`requirements.txt`).

`src/verify.py` checks the source documents against their recorded checksums, extracts every table again, compares it with the
recorded version, and compares selected values with numbers read by hand from the reports. It can take up to an hour.

The analysis code has its own environment; see `paper/README.md`.

## Sources

| State | Case | Deadline | Documents | Page |
|---|---|---|---|---|
| Washington | *Trueblood v. DSHS*, No. 2:14-cv-01178 (W.D. Wash.) | 7 days for restoration and inpatient evaluation, 14 days for evaluation in jail | 95 monthly reports by the Department of Social and Health Services | https://www.dshs.wa.gov/mental-health-and-recovery/office-forensic-mental-health-services/trueblood-et-al-v-washington-state-dshs/resources-reports-and-legislation |
| Oregon | *Oregon Advocacy Center v. Mink* / *Bowman*, No. 3:02-cv-00339 (D. Or.) | 7 days for admission to the Oregon State Hospital | 20 reports and filings by the court's neutral expert and monitor and by the state | https://www.oregon.gov/oha/osh/pages/mink-bowman.aspx |
| Colorado | *Center for Legal Advocacy v. Barnes*, No. 1:11-cv-02285-NYW (D. Colo.) | 7 days for Tier 1; a longer, phased one for Tier 2 | 11 reports by the court's special master | https://storage.courtlistener.com/recap/gov.uscourts.cod.128117/ |

Direct links to these reports change over time, so the state's landing or docket page is given as well. In `SOURCES.csv`,
`url_confidence` says how sure the address is: `confirmed` (it returned exactly this file), `content_verified` (the document
there has the same content) or `hub-only` (no working direct address is known, so the landing page is given). The addresses were
checked in December 2026. The state's present files for August and September 2026 differ slightly from the copies here. Some files were renamed to start with their date.

## Citation and license

- Cite this resource with `CITATION.cff`. The DOI [10.5281/zenodo.21436450](https://doi.org/10.5281/zenodo.21436450) always
  points to the latest version; each version also has its own DOI, listed on that page.
- Code (`src/`, `paper/code/`) is under the MIT License (`LICENSE`). Extracted data (`data/derived/`), saved results
  (`paper/outputs/`) and the documentation, source list and checksums are under CC BY 4.0 (`LICENSE-DATA`).
- The source documents (`data/raw/`) are public records by others and are not covered by these licenses
  (`data/raw/NOTICE`). The county files in `paper/code/county_data/` are public-domain works of United States federal
  agencies.

This is not legal advice and is not affiliated with or endorsed by any party, court monitor or agency.
