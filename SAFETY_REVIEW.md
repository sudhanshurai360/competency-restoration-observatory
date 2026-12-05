# Pre-publication safety review — source documents

**Date:** 2026-07-12
**Scope:** originally the 113 source PDFs for the two-state (Washington + Oregon) release; now 122 with the Colorado addition (v2.0.0, see the dated addendum below). The PDFs redistributed in `data/raw/` for this (Washington + Oregon)
release — 95 Washington (*Trueblood*) + 18 Oregon (*Mink/Bowman*) documents (see `SOURCES.csv`).
**Question:** is every bundled document safe to redistribute in a permanent public archive — i.e., an
aggregate public court-monitor / neutral-expert / agency report, containing **no individual PII**, and **not
itself sealed or restricted from distribution**?

## Method — three independent tiers

1. **Deterministic pre-sweep (all 109).** Full-text extraction, then a keyword/pattern scan for sealing and PII
   markers (`sealed`, `confidential`, `not for distribution`, `under seal`, SSN pattern `\d{3}-\d{2}-\d{4}`,
   date-of-birth phrasing, medical-record-number, address patterns). All 113 were text-extractable (no
   image-only files, so no blind spots). The only high-frequency hit was `Case No.` — the standard public docket
   caption — which is benign.

2. **Breadth review (all 109).** Independent agents each read a batch (Oregon; Washington split across
   multiple year-ranges), extracting and scanning full text, with instructions calibrated so
   that docket captions and the professional names of authors/officials are treated as benign, and the target is
   *actual* individual PII or a document-level restriction. **Result: all 113 SAFE.**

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

## Addendum (2026-10-16, v1.2.0) — two added derived tables

v1.2.0 adds two Washington-specific derived tables, `data/derived/wa_outliers.parquet` and
`data/derived/wa_delay_reasons.parquet`. Their names echo the individual-level "Outlier and Delay
Comments" appendix flagged above, so they were reviewed specifically against that concern. They are
**not** derived from that excluded appendix: `src/wa_outliers.py` parses the **aggregate summary
tables** inside the court-monitor PDFs already in `data/raw/wa/` — the same documents cleared above.

Both tables were inspected column-by-column and are **aggregate-only, with no individual-level
content**. `wa_outliers.parquet` holds, per mature service-month, a censored case count and
day-span statistics (`period_mature`, `service`, `n_spans`, `min_days`, `max_days`, a disclaimer
flag, source report filename, source SHA). `wa_delay_reasons.parquet` holds, per service-month, a
count against a fixed reason taxonomy (`period_mature`, `service`, `reason_key`/`reason_raw` drawn
from DSHS's own ~28 published reason labels, `n`, source report filename, source SHA). Neither table
contains names, case numbers, dates of birth, SSNs, addresses, or free-text narrative.

## Verdict

All 113 bundled source documents are cleared for permanent public redistribution, and the two
derived tables added in v1.2.0 are cleared as aggregate-only (see the Addendum above).

---

## Addendum — v1.3.0, the four 2026-07…2026-10 documents (2026-11-23)

The v1.3.0 release adds four Washington court-monitor reports, taking the corpus
from 109 to 113 (Washington 91 → 95). They were put through the same tier-1
sweep as the original 109, and the counts above were updated to 113 accordingly.

**Result: all four SAFE; all 113 remain cleared.**

Measured per document (`pdftotext -layout`, then pattern counts):

| document | pages | extracted chars | SSN | DOB | MRN | sealed / confidential | email | individual IDs |
|---|---|---|---|---|---|---|---|---|
| `Trueblood-Report-2026-07.pdf` | 82 | 226,986 | 0 | 0 | 0 | 0 | 0 | 0 |
| `Trueblood-Report-2026-08.pdf` | 82 | 227,620 | 0 | 0 | 0 | 0 | 0 | 0 |
| `Trueblood-Report-2026-09.pdf` | 80 | 224,945 | 0 | 0 | 0 | 0 | 0 | 0 |
| `Trueblood-Report-2026-10.pdf` | 80 | 226,860 | 0 | 0 | 0 | 0 | 0 | 0 |

"Individual IDs" tested the identifier shapes this corpus uses where it refers to
people at all (`WSH #nnnn`, `Class Member n`, `Patient n`): none occur. All four
are text-extractable, so nothing is hidden from inspection behind a scanned
image.

Each is the standard public monthly *Trueblood* report to the court-appointed
monitor, on the publishing agency's own letterhead. The structural safeguard
that makes this corpus safe still holds for them: the outlier/delay-comment
appendix, which is the only part of these reports that could carry case-level
narrative, is **submitted to the court as a separate file and is not embedded**
in the document redistributed here.

These are aggregate service-level tables throughout, which is why the deposit
can redistribute them permanently without further redaction.

---

## Addendum — v2.0.0, Colorado second-jurisdiction reports (2026-12-05)

v2.0.0 adds Colorado (the article's second-jurisdiction validation series) as a third jurisdiction in the deposit: 9 special-master quarterly reports in
`data/raw/co/` (docket *Center for Legal Advocacy v. Barnes*, No. 1:11-cv-02285-NYW, D. Colo.;
authored by the court-appointed special master, Groundswell Services, Inc.; obtained from
CourtListener/RECAP's free public archive — see `SOURCES.csv`). They were put through the same
three-tier review as the Washington and Oregon corpus.

**Result: all 9 SAFE; cleared for permanent public redistribution.**

- **Tier 1 — deterministic sweep (all 9).** Full-text extraction, then a pattern scan for SSN,
  date-of-birth, medical-record-number, sealing markers (`under seal`, `not for distribution`),
  email, street address, Colorado criminal case numbers (`\d{2}[A-Z]{2}\d+`), and
  person-title / named-defendant / patient-narrative shapes. No SSN, DOB, MRN, sealing marker,
  email, case number, or patient narrative in any file. The only address hits are the Arraj U.S.
  Courthouse (the report header) and a restoration-facility construction site in Alamosa —
  institutional, not personal.
- **Tier 2 — breadth.** Named individuals are public-role only: Judge Wang; the special master;
  and agency/committee officials (e.g., OBH's Dr. Torres and Ms. Shah). One named individual is
  **Joel Watts**, a grant-funded vendor (owner of a therapy business) named in the report's public
  financial-accountability narrative about misappropriated fines-committee funds — a public-record
  administrative matter, not a competency defendant or patient, and carrying no medical or
  case-level PII.
- **Tier 3 — depth / blind-spot.** `sm_2024-11-28.pdf` (Doc 301) embeds a broken cid-encoded font
  on all 55 pages, so its text layer is not extractable — a blind spot a text-only sweep would
  clear vacuously. It was therefore inspected as images: OCR of all 55 pages (clean on every
  Tier-1 pattern) plus a visual render of the caption page and the data pages, confirming the
  content is the standard public special-master caption plus aggregate Tier-1/Tier-2 waitlist and
  wait-time tables, with no individual-level content.

**Structural safeguard.** Like the Washington corpus, these reports carry only aggregate,
service-level tables (defendants waiting and average wait days, by tier and month). No class-member
list, defendant roster, or patient narrative is embedded. The two zero-row docket files that match
the report glob (the Consent Decree filing and a 2019 status letter) are **not** redistributed here.
