# Pre-publication safety review — source documents

**Date:** 2026-07-12
**Scope:** the 109 source PDFs redistributed in `data/raw/` for this two-state (Washington + Oregon)
release — 91 Washington (*Trueblood*) + 18 Oregon (*Mink/Bowman*) documents (see `SOURCES.csv`).
**Question:** is every bundled document safe to redistribute in a permanent public archive — i.e., an
aggregate public court-monitor / neutral-expert / agency report, containing **no individual PII**, and **not
itself sealed or restricted from distribution**?

## Method — three independent tiers

1. **Deterministic pre-sweep (all 109).** Full-text extraction, then a keyword/pattern scan for sealing and PII
   markers (`sealed`, `confidential`, `not for distribution`, `under seal`, SSN pattern `\d{3}-\d{2}-\d{4}`,
   date-of-birth phrasing, medical-record-number, address patterns). All 109 were text-extractable (no
   image-only files, so no blind spots). The only high-frequency hit was `Case No.` — the standard public docket
   caption — which is benign.

2. **Breadth review (all 109).** Independent agents each read a batch (Oregon; Washington split across
   multiple year-ranges), extracting and scanning full text, with instructions calibrated so
   that docket captions and the professional names of authors/officials are treated as benign, and the target is
   *actual* individual PII or a document-level restriction. **Result: all 109 SAFE.**

3. **Depth review (stratified sample).** Two additional independent agents deep-read a sample weighted
   toward the highest-risk files, **rendering the actual pages** (not just extracted text): the one Washington
   report that embeds a ~76-page class-member appendix (2016-05); and every Oregon neutral-expert report that had
   tripped a keyword (`under seal`, `confidential`, `juvenile`). **Result: all sampled files SAFE — independent
   verdict matching the breadth review.**

## Findings

- **No individual PII** was found in any document — no real name tied to personal, medical, or case detail; no
  SSN, date of birth, home address, or medical record number.
- **De-identification is consistent across the corpus by design.** Class members appear only as de-identified
  numeric IDs (e.g., `WSH #5030`); patient accounts in the neutral-expert reports are anonymized (`Patient 1`,
  `he`/`she`, approximate age only). The neutral expert states explicitly that she "gathered no personal
  identifying information in order to preserve confidentiality."
- **Named individuals are public-role only** — the court monitor / neutral expert (Dr. Debra Pinals), judges,
  attorneys, agency officials and clinicians in their professional capacity, and the named class representatives
  (e.g., *Cassie Cordell Trueblood*; *A.J. Madison, Jarod Bowman, Joshawn Douglas-Simpson*), which are public case
  captions (the litigation is named after them).
- **No document is itself sealed or restricted.** Every `under seal` / `confidential` reference points to *source
  material the author received* or to *other, third-party records* — never a restriction on the report being
  redistributed here (verified by reading the surrounding sentence in each case).
- Apparent flags resolved as benign on inspection: `restricted` ("restricted to class members" — a data-scope
  note), `juvenile` (topical/statutory), `Case No.` (the public docket caption).

## Structural safeguard

The individual-level appendices that court-monitor reports reference — "Class-Member Evaluation/Restoration
Information" and "Outlier and Delay Comments" — are submitted to the court as **separate files** and are **not
embedded in the reports archived here** (the single exception, WA 2016-05, embeds them using numeric IDs only,
never names). Those separate appendix files are **not part of this archive.** If they were ever sourced in the
future, they would require their own review before any redistribution.

## Verdict

All 109 bundled source documents are cleared for permanent public redistribution.
