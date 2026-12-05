"""Competency Restoration Observatory — config.

Reproducibility discipline:
- raw source files are immutable inputs under data/raw/<state>/
- every derived number is regenerated from raw by code (no hand-entered numbers)
- one metric/parse module per source; verify.py re-executes the pipeline
- canonical.json holds the auditable outputs + provenance (SHA of raw inputs)

Coverage: WA (Trueblood, No. 2:14-cv-01178, W.D. Wash.) and OR (Mink/Bowman,
  No. 3:02-cv-00339, D. Or.), under federal 7-day competency-restoration admission orders,
  harmonized into one longitudinal panel in which every measure carries an explicit basis flag,
  plus a standalone Colorado (Center for Legal Advocacy v. Barnes) second-jurisdiction series. A data-and-methods resource;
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

# Independent-audit fix (2026-07-27, ported from src/config.py): WA_FIRST and a HARMONIZED_SCHEMA
# constant used to live here, both with zero real references anywhere in the codebase.
# HARMONIZED_SCHEMA disagreed with the ACTUAL cross-state schema (harmonize.py's own COMMON list)
# on both membership and names — vestigial from a pre-disambiguator design. Removed rather than
# fixed in place — harmonize.py's COMMON list is the actual contract.
