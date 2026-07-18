"""Competency Restoration Observatory — config.

Reproducibility discipline:
- raw source files are immutable inputs under data/raw/<state>/
- every derived number is regenerated from raw by code (no hand-entered numbers)
- one metric/parse module per source; verify.py re-executes the pipeline
- canonical.json holds the auditable outputs + provenance (SHA of raw inputs)

Coverage: two states operating under federal court orders that enforce a 7-day
  competency-restoration admission deadline — WA (Trueblood, No. C14-1178, W.D. Wash.)
  and OR (Mink/Bowman, No. 3:02-cv-00339, D. Or.) — harmonized into one longitudinal panel
  in which every measure carries an explicit basis flag. A data-and-methods resource;
  framing = neutral measurement of publicly reported compliance data, not advocacy and not
  a research paper.
"""
from pathlib import Path
import os

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
DERIVED = ROOT / "data" / "derived"
RESULTS = ROOT / os.environ.get("CRO_RESULTS", "results")
for d in (RAW, DERIVED, RESULTS):
    d.mkdir(parents=True, exist_ok=True)

# ---- WA Trueblood monthly report URL pattern (the proof-of-concept source) ----
# Observed: .../BHSIA/FMHS/Trueblood/{YEAR}Trueblood/Trueblood-Report-{YYYY}-{MM}.pdf
# (note: 2026+ reports moved to manuals.dshs.wa.gov — handle both hosts)
WA_HOSTS = [
    "https://www.dshs.wa.gov/sites/default/files/BHSIA/FMHS/Trueblood",
    "https://manuals.dshs.wa.gov/sites/default/files/BHSIA/FMHS/Trueblood",
]
def wa_report_urls(year: int, month: int):
    ym = f"{year:04d}-{month:02d}"
    return [f"{h}/{year}Trueblood/Trueblood-Report-{ym}.pdf" for h in WA_HOSTS]

WA_FIRST = (2016, 1)   # Trueblood monthly reporting era
HARMONIZED_SCHEMA = [   # the target panel columns (cross-state)
    "state", "period",            # period = month (YYYY-MM) or quarter
    "stage",                      # 'evaluation' | 'restoration'  (define per state!)
    "setting",                    # 'inpatient' | 'jail' | 'community' | 'all'
    "waitlist_count",             # people waiting at period end (STOCK)
    "median_wait_days",           # court-order -> service completed
    "mean_wait_days",
    "source_url", "source_sha",   # provenance for every row
]
