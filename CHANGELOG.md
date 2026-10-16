# Changelog

This dataset is versioned on Zenodo. The **concept DOI** always resolves to the
latest version; **each version** also gets its own immutable DOI for exact citation.
New versions are published as new GitHub releases (which Zenodo archives automatically).

## v1.2.0 — two WA mechanism series added to the deposit (2026-10-16)

This release **adds** two Washington-specific series and their builder; no existing data, numbers,
or interfaces change, so it is cut as a minor version.

- **`data/derived/wa_outliers.parquet` (new)** — a threshold-censored count of restoration and
  evaluation cases still open past the 40-/20-day marks, per mature service-month. Aggregate counts
  and day-span statistics only (no individual-level content).
- **`data/derived/wa_delay_reasons.parquet` (new)** — DSHS's own coded reason for each delayed
  admission, per service-month, over a fixed reason taxonomy. Aggregate counts only.
- **`src/wa_outliers.py` (new)** — the extractor that builds both series offline from the WA
  court-monitor PDFs already in `data/raw/wa/`, so both are independently re-derivable from the
  deposit, like every other derived table. It is pipeline code, the same category as
  `wa_trueblood.py`.
- These two series were previously maintained outside the public deposit; they are now included so
  the figures that draw on them are reproducible from the deposit alone. The release-scoped
  `verify.py` ships the builder but does not run the outlier-reconcile step over it (that step
  belongs to the full development gate); `SAFETY_REVIEW.md` records that both tables were checked
  and are aggregate-only.

## v1.1.0 — offline-reproducible gate, F9/F10 mechanism anchors, new source file (2026-08-11)

This version formally documents and re-verifies the window extension that v1.0.1's own corrected
entry (below) flagged as previously undisclosed — the Washington panel spans 2018-01 through
2026-05 (1,033 rows) — and adds real, independently-verified content on top of it:

- **`src/checks.py` — 13 new WSH restoration-wait value anchors, April 2023 through April 2024.**
  Hand-read from the mature-data tables in the source reports, each cited to its exact report and
  table. Added in support of a specific, dated capacity-increment finding (two new WSH restoration
  wards, funded $27.4M, opened May 2023) now reported in the accompanying manuscript as a
  documented, hedged association — not a confirmed cause. All 13 anchors verified to pass in a
  completely fresh environment (new virtualenv, pinned `requirements.txt`, no dependency on the
  development environment that produced this release).
- **`src/wa_trueblood.py` — `build_panel()` gained a true offline mode.** The verify gate now
  re-executes strictly against the SHA-pinned raw PDFs already on disk, never the network — a gate
  that fetches live data is neither deterministic nor fully reproducible, since a handful of months
  were never published on schedule and a later backfill by the publisher could silently change a
  panel this deposit claims is content-addressed.
- **`src/harmonize.py`, `src/config.py` — dead/vestigial code removed.** A self-assignment that did
  nothing, and an unused `HARMONIZED_SCHEMA` constant that actually disagreed with the real
  cross-state schema (`harmonize.py`'s own `COMMON` list) — both found by independent audit,
  removed rather than patched in place.
- **`src/_gate_core.py` (new) / `src/verify.py` (restructured)** — shared verification logic
  extracted into its own module as part of a broader repo-hygiene pass; behavior unchanged.
- **`data/manual/ABX.18.xlsx` (new source file)** added alongside the existing manual sources.
- **Docs (`docs/PIPELINE.md`, `docs/SOURCES.md`) updated** to match the above.

Every change in this version was re-verified against a completely fresh clone simulation (new
virtualenv, pinned dependencies only, zero reliance on the development machine's own environment)
before release — see `SAFETY_REVIEW.md` for the pre-publication firewall/PII check this version
also passed clean.

## v1.0.1 — reproducibility hardening AND a real data change (correction, 2026-08-07)

**Correction to this entry.** This entry originally read "No data changes... byte-identical
to v1.0.0," which is not accurate for the file actually shipped under this version tag. The
Washington panel (`data/derived/wa_trueblood_panel.parquet`) was extended by one year in the
same work that produced this release — 2018–2025 (v1.0.0) to **2018–2026** (1,033 rows, through
May 2026) — internally documented as "v1.1" in `src/wa_trueblood.py`'s `canonical_months()`
docstring and `docs/PIPELINE.md`, but never disclosed as a data change here. Found and corrected
by an adversarial review pass, 2026-08-07; flagging for the author's attention before the next
version is cut, since the version-numbering scheme itself (whether this window extension should
have been its own major version rather than a ".1" patch) is a decision for the deposit owner,
not something corrected unilaterally here.

Below is the original entry, otherwise unchanged:

- **`src/verify.py` — version-robust content hash.** The previous hash sorted rows by
  all columns, so a single differing measured value could reorder the whole frame and
  surface as hundreds of phantom row-diffs. Rows are now ordered by their identifier
  columns and the float text format is pinned, so the digest is stable across library
  versions while still failing on genuine drift.
- **`src/verify.py` — explicit environment note.** The gate asserts a byte-identical
  rebuild, which holds on the pinned dependencies. On other versions, PDF-table parsing
  can differ for a few early reports. The gate now prints the pinned versions alongside
  the running ones so a hash mismatch is interpretable rather than mysterious. It does
  **not** suppress the failure.
- **`requirements.txt`** — records the pinned environment the gate is validated on
  (pandas 2.3.3, pdfplumber 0.11.10, pyarrow 24.0.0; Python 3.13).
- **`results/canonical.json`** — recommitted under the new hash format. `raw_sha` values
  and row counts are unchanged.

## v1.0.0 — initial public release

**Coverage: Washington and Oregon** — the two states under federal 7-day
competency-restoration admission decrees with developed, source-verified series:

- **Washington** — *Trueblood v. DSHS*, No. 2:14-cv-01178 (W.D. Wash.); a dense monthly
  panel (2018–2025) from the public *Trueblood* court-monitor reports.
- **Oregon** — *Oregon Advocacy Center v. Mink* / *Bowman*, No. 3:02-cv-00339 (D. Or.);
  a series assembled from the court-monitor and neutral-expert reports.

Includes the harmonized panel, per-state extractors, the re-execution gate
(`verify.py`), and the redistributed public source documents with per-file
provenance (stable landing page + SHA-256).

### Roadmap
Additional court-monitored / court-ordered states are maintained in development and
will be added in **future versions** as each is independently validated and its
source provenance confirmed. Adding a state publishes a new version under the same
concept DOI — earlier versions remain permanently citable and unchanged.
