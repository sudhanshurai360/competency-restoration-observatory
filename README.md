# Competency Restoration Observatory — An Open, Reproducible Panel of Federal Competency-Restoration Decree Compliance (Washington, Oregon, and Colorado)

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.21436450.svg)](https://doi.org/10.5281/zenodo.21436450)

**Cite this dataset** (concept DOI, always the latest version): [10.5281/zenodo.21436450](https://doi.org/10.5281/zenodo.21436450). Each release also carries its own immutable version DOI for exact citation; the per-version DOIs are listed in `CHANGELOG.md`. Cite the concept DOI above to resolve to the latest version. Full citation in `CITATION.cff`; per-version changes in `CHANGELOG.md`.

> **This repository is a DATA AND METHODS resource.** It provides a harmonized, source-linked dataset of
> competency-restoration timeliness and waitlist measures for **Washington** and **Oregon** (a harmonized
> two-state panel), plus a standalone **Colorado** second-jurisdiction validation series — each operating
> under a **federal court order that requires admission for competency restoration within 7 days**,
> together with the code that builds and verifies it from public documents.
> **It is not a research paper and does not report study findings.** Analyses based on this dataset are
> reported separately in peer-reviewed venues; please cite those works for any results.

> *This project was formerly developed under the working name “RestoreWatch” and was renamed to **Competency Restoration Observatory** for public release; the two names refer to the same project.*

## What this is

When a defendant is found incompetent to stand trial, the state must provide timely restoration treatment; in
practice, defendants often wait in jail for scarce hospital capacity. Washington (*Trueblood v. DSHS*) and
Oregon (*Mink/Bowman*) both operate under **federal injunctions/settlements that set a 7-day admission
deadline** and provide for ongoing court monitoring. The compliance data exist — but are scattered across
court-monitor filings, neutral-expert reports, and state-hospital documents, in inconsistent formats, and
have not been assembled into an open longitudinal series. **Competency Restoration Observatory assembles
them into one harmonized, reproducible panel.**

## What is included

- **`data/derived/` — the harmonized panel** (`panel_cross_state.parquet`) and per-state extracts, in a common long
  schema with explicit, documented measure definitions, plus two Washington-specific mechanism series
  (`wa_outliers.parquet`, a threshold-censored backlog count; `wa_delay_reasons.parquet`, DSHS's own coded
  delay reasons), both aggregate-only and re-derivable from the WA source PDFs.
- **`data/derived/co_special_master.parquet` — the Colorado second-jurisdiction series** (v2.0.0): Tier-1/Tier-2
  inpatient-restoration wait days and waitlist counts from the *Center for Legal Advocacy v. Barnes* special-master
  reports (`data/raw/co/`). A standalone validation series, re-executed and anchored by the gate like the panel but
  not merged into `panel_cross_state.parquet`. One report has a broken (cid-encoded) font on two pages, so ten
  values are OCR-recovered from those two page renders — `requirements.txt` pins `pytesseract` and names the
  Tesseract version used.
- **`src/` — the extraction and harmonization pipeline** (per-state extractors + `harmonize.py`).
- **`src/verify.py` — a re-execution gate** that rebuilds the panel from the raw source documents and asserts the
  output is content-identical to the committed version, plus value-anchor checks against the source PDFs.
- **`data/raw/` — the source documents** (public court-monitor, neutral-expert, and state-hospital
  reports), redistributed unchanged so the pipeline is reproducible from its exact inputs. Per-file provenance
  (stable landing page + SHA-256) is in **`SOURCES.csv`**; **`data/raw/NOTICE`** states the third-party terms and
  **`SAFETY_REVIEW.md`** records the pre-publication PII/sealing review. `results/canonical.json` holds the committed
  content hashes the verify gate checks against.

## Coverage (heterogeneous by design)

Both states share the same 7-day admission decree but differ in what they publish and how often; the
harmonization across those differences is part of the contribution. Washington provides a dense monthly
series (the load-bearing pillar); Oregon is a sparser, periodic series that serves as a decree-vs-decree
comparison. Colorado (v2.0.0) is a separate second-jurisdiction check: its special-master reports publish explicit
Tier-1 (7-day) and Tier-2 (phased) deadlines and the matching wait times, re-executed and anchored the same way, but
kept as a standalone series rather than harmonized into the panel. Each measure carries an explicit basis flag (e.g., wait-time vs. waitlist stock; admission-time
vs. completion-time) so non-comparable measures are never silently mixed. See `docs/SOURCES.md`
for per-state sources and `src/harmonize.py` for the schema.

## Setup

Reproduce the release on the environment that produced it (Python 3.13):

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python src/verify.py
```

## Reproducibility

Every value traces to a specific source document and a content hash. To regenerate and verify the panel from
source:

```
python src/verify.py
```

This re-executes the extractors, rebuilds the panel, and asserts it matches the committed data and the source-value
anchors. The dataset is therefore independently checkable and extensible to additional states or time periods.

## Intended uses

A reproducible compliance series that advocates, court monitors, oversight bodies, journalists, and researchers can
verify, track, and extend. Contributions of additional states or corrected/expanded source documents are welcome via
the repository.

## Data dictionary

See **`docs/PIPELINE.md`** for the data dictionary — field definitions, units, measure bases, and per-state
coverage — and `src/harmonize.py` for the harmonized schema. Key fields include the jurisdiction, period
(YYYY-MM), measure type and basis flag, value, the deadline/threshold where applicable, and the source-document
provenance.

## Sources & Provenance

| State | Governing matter | Stable source (landing / docket) |
|---|---|---|
| Washington | *Trueblood v. DSHS*, No. 2:14-cv-01178 (W.D. Wash.) — federal settlement/injunction, 7-day admission standard | https://www.dshs.wa.gov/bha/court-monitor-reports |
| Oregon | *Oregon Advocacy Center v. Mink* / *Bowman*, No. 3:02-cv-00339 (D. Or.) — federal injunction, 7-day admission standard | https://www.oregon.gov/oha/osh/pages/mink-bowman.aspx |
| Colorado | *Center for Legal Advocacy v. Barnes*, No. 1:11-cv-02285-NYW (D. Colo.) — federal consent decree; Tier-1 (7-day) / Tier-2 (phased) deadlines, special-master reports | https://storage.courtlistener.com/recap/gov.uscourts.cod.128117/ |

Direct PDF URLs to these reports rot over time — Washington's own monthly reports moved hosts partway
through the series. Provenance is therefore anchored on the **stable landing / docket pages above plus a
SHA-256 for every bundled file**, recorded per document in **`SOURCES.csv`** (95 Washington + 20 Oregon + 11 Colorado =
126 documents). See `docs/SOURCES.md` for the per-state detail and `data/raw/NOTICE` for redistribution terms.

## License and citation

- **Code** (`src/`) is licensed **MIT** (see `LICENSE`); the **dataset** (`data/derived/`, `data/manual/`) is
  licensed **CC-BY-4.0** (see `LICENSE-DATA`).
- **Source documents** (`data/raw/`) are third-party public records, redistributed for transparency and
  verification and NOT covered by the above licenses (see `data/raw/NOTICE`).
- **Cite this resource** using `CITATION.cff`.

## Disclaimer

This is neutral measurement of publicly reported government compliance data, intended for transparency and research.
It is not legal advice and is not affiliated with, or endorsed by, any party, court monitor, or agency.
