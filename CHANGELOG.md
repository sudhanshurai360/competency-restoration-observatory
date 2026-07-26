# Changelog

This dataset is versioned on Zenodo. The **concept DOI** always resolves to the
latest version; **each version** also gets its own immutable DOI for exact citation.
New versions are published as new GitHub releases (which Zenodo archives automatically).

## v1.0.1 — reproducibility hardening

No data changes. The panel, the source documents, and every published value are
byte-identical to v1.0.0; this release improves only the verification tooling.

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

- **Washington** — *Trueblood v. DSHS*, No. C14-1178 (W.D. Wash.); a dense monthly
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
