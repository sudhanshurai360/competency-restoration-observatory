# Changelog

This dataset is versioned on Zenodo. The **concept DOI** always resolves to the
latest version; **each version** also gets its own immutable DOI for exact citation.
New versions are published as new GitHub releases (which Zenodo archives automatically).

## v2.1.2 — Three extraction bugs fixed: WA inpatient-evaluation deadline, WA delay-reason undercounting, Colorado footnote digit (2026-12-16)

**Published.** Version DOI **10.5281/zenodo.25304835** (minted 2026-12-16).

**Patch, per the standing rule** (correctness fixes within the existing method; no schema or scope
change -- no row renamed, no metric redefined).

**What changed.**

`src/harmonize.py`'s cross-state panel keyed `deadline_days` on `stage` alone, so every WA
inpatient-evaluation row read 14 days, the same as jail-based evaluation -- but only jail-based
evaluation carries a 14-day deadline; inpatient evaluation's deadline is 7 days. Fixed to key on
(`stage`, `setting`) together. Affects `data/derived/panel_cross_state.parquet` only (no other
derived series uses this column).

`src/wa_outliers.py`'s delay-reason extractor dropped a row outright whenever any of its three
service columns was blank, treating a genuinely blank cell the same as a missing one. One label,
"Not Applicable," regularly prints a real count in exactly one column with the other two
genuinely blank; the whole-row rejection silently discarded 30 of these populated cells across
five mature periods. Fixed to keep a partially-populated "Not Applicable" row rather than reject
it whole. `data/derived/wa_delay_reasons.parquet`'s `eval_jail`/`notapplicable` total moves from
543 to 573.

`src/co_special_master.py`'s Tier-1 wait-days reading for April 2025 carried a footnote-reference
digit ("6") glued onto the real value during text extraction, reading as 52.06 instead of 52.0.
Confirmed directly against both source PDFs that print this cell (`sm_2025-08-28.pdf` and
`sm_2025-11-28.pdf`, p.12): the real value is "52.0" with a superscript footnote marker, confirmed
by word-level font size (52.0 at 11.04pt, the glued "6" immediately adjacent at 6.96pt). Fixed
with a narrow, cited override scoped to this one row.

All three were found by reconciling this deposit's data against the manuscript and figures built
from it, then confirmed directly against the primary-source PDFs rather than trusted on sight.

## v2.1.1 — Colorado period-dating bug fix + two further special-master reports (2026-12-13)

**Published.** Version DOI **10.5281/zenodo.25148655** (minted 2026-12-13).

**Patch, per the standing rule** (a correctness fix within the existing method, not a schema or
scope change -- no row renamed, no metric redefined; two new source documents and corrected values
for six already-existing periods).

**What changed.** `src/co_special_master.py`'s period-dating logic silently borrowed the COUNT
table's period axis for a WAIT-day table with a *different* calendar span whenever column counts
happened to match, mis-dating `sm_2025-08-28.pdf`'s quarterly wait-day values onto the wrong
months. Found by reading the primary-source special-master reports directly (not by trusting the
pipeline's own output) while ingesting two further reports -- ECF 314 (Aug. 28, 2025) and ECF 320
(Dec. 1, 2025) -- that were already filed but not yet in this corpus. Fixed with a narrow,
documented partial-axis-acceptance branch: use a row's own positionally-resolved periods even when
only some of its columns resolve, rather than discarding all of them and falling back to the
mismatched-span count axis. `data/raw/co/` now holds 11 documents (126 total); `SOURCES.csv` records
the two new files as `hub-only` (PACER-only at filing time, not yet mirrored on CourtListener/RECAP's
free storage, so no confirmable direct per-file URL -- see `docs/SOURCES.md`).

**Six new value anchors in `src/checks.py`**, hand-read directly from ECF 314 (p.11) and ECF 320
(p.11-12) for the exact months the bug mis-dated (2025-05 through 2025-10) -- these double as a
tripwire on this fix specifically, not just a general correctness check.

**`SAFETY_REVIEW.md` addendum added** for the two new documents: same three-tier method as every
prior addition, zero PII/sealing hits; named individuals are public-role only (a statewide judicial
docket-assignment table, not case-level detail).

**A substantive consequence this repo is a data-and-methods resource, not a findings report, so it
does not itself state**: re-deriving Colorado's Tier-2 segmented-regression result from this
corrected data reverses its reported sign (full re-analysis in the associated manuscript's
supplement, not in this repository).

## v2.1.0 — Oregon series extended through August 2026 (2026-12-09)

**Published.** Version DOI **10.5281/zenodo.25030113** (minted 2026-12-10).

**Minor, per the standing rule** (reporting maturation within the documented method is a MINOR;
a method, schema, or scope change is a MAJOR). No row dropped, no existing column or file renamed;
two new metric names added (additive, see below), not a breaking schema change.

**What changed.** Two newer, publicly posted Oregon *Mink/Bowman* court-monitor reports (June 6
and September 13, 2026) were found and added to `data/raw/or/` (now 20 Oregon documents, 124
total). Re-running `src/or_osh.py` picked up the new data: `waitlist_stock_avg_days` extends from
2026-03 (9.2 days) to 2026-06 (7.6) and 2026-08 (4.8); the flow measure `avg_wait_days` extends
from 2026-02 (16.5 days) to 2026-05 (12.4). Both measures show continued improvement past the
previous series end, which the September 2026 report's own narrative attributes to a new federal
remedial order (effective June 1, 2026) limiting admission orders and extensions — a second round
of court intervention, not a spontaneous recovery.

**A same-date, two-metric discrepancy, resolved not hidden.** The June 2026 report states both a
7.6-day "snapshot average" (stock, for June 1) and a 12.4-day figure for "individuals who were
admitted the month prior... which is different from the snapshot average" (flow, for May). Both
are genuine, source-distinguished measures, not a contradiction — confirmed directly against the
report's own page image (page 8, plainly printed page number, no header/footer ambiguity).

**Pre-mint review (6 independent agents) and what it found.** Before minting this version's DOI,
six independent strict reviews were run against the commit that only added the raw PDFs and
regenerated data (no code change). All agreed the core numbers were correct and the re-execution
gate genuinely passed, but found real, fixable gaps — addressed here rather than deferred:

- **Contempt fines had silently stopped updating.** The existing pattern only matched "fines have
  accrued to approximately $X million"; neither new report uses that phrasing. Fixed for the June
  report, which gives a genuine cumulative total in different words ("fines calculations total
  $4,498,500 as of their 12th fines report") — added as a second pattern for the same metric,
  `contempt_fines_accrued_musd` now extends to 2026-06 ($4.4985M). The September report instead
  gives two *incremental* sub-period figures ($28,500 since the 6/13/26 return to compliance;
  $213,000 accumulated before that) — these are deliberately **not** forced into the
  cumulative-to-date metric, since doing so would misrepresent them; left as a disclosed,
  documented gap in `src/or_osh.py`'s own comments for a future incremental-fines metric.
- **A later same-month reading was being silently dropped.** The September report's own prose
  gives a second, later-in-month stock-style reading (2.3 days / 6 people, "the last day in
  August") distinct from Table 1's 1st-of-month snapshot (4.8 days / 12 people). Rather than let
  this silently override the already-published 1st-of-month figure (which this very release's own
  headline numbers above rest on), it is captured under two new, clearly separate metric names —
  `waitlist_eom_avg_days` / `waitlist_eom_count` ("eom" = end of month) — so both readings exist in
  the dataset, distinguishable, with neither overwriting the other.
- **`SAFETY_REVIEW.md` had not been updated** for the two new PDFs — they had not actually gone
  through this project's own three-tier PII/sealing review the way every prior addition has. Fixed:
  a full `Addendum — v2.1.0` added (Tier 1 deterministic sweep: zero hits on every pattern in both
  files; Tier 2 breadth: named individuals are public-role only; Tier 3 depth: the two passages
  most likely to carry case-level detail -- a five-case "late admission" table identified only by
  county, and an anonymized patient-meeting narrative -- read in full and found consistent with
  this corpus's already-established de-identification standard). Both files cleared.
- **`.zenodo.json` still said version 2.0.0`** with no mention of the Oregon extension (`CITATION.cff`
  had been correctly bumped; this file had not). Fixed: version and description updated so the
  public Zenodo metadata record won't be wrong.
- This changelog entry itself had been appended after v1.0.0 instead of at the top — fixed (you're
  reading it in the right place now).
- Added hand-read value anchors to `checks.py` for every new headline number in this release (both
  stock points, the flow point, the fines figure, and both end-of-month readings) — previously this
  release's own new content was verified only by "the rebuild matches its own committed hash," not
  independently anchored the way the rest of this project's numbers are.
- A `url_confidence="confirmed"` tag on the two new `SOURCES.csv` rows was double-checked against
  a documented pattern-break (the recorded source URL's filename differs from the locally-stored
  filename): confirmed intentional -- these two files were fetched directly from the recorded URL
  (hash-verified) and renamed locally to this project's own naming convention; noted in
  `docs/SOURCES.md` so this isn't re-flagged.
- `docs/PIPELINE.md`'s banner date and `data/manual/README.md` were checked: the pipeline banner is
  bumped; the manual discharge-outflow CSV's own tracked table does not appear in either new
  report (confirmed by direct search, not assumed), so it is correctly left at its prior `as_of`
  date rather than force-updated with nothing to transcribe.

**Re-execution gate**: `src/verify.py --commit` regenerated `results/canonical.json`;
`src/verify.py` (full re-run, after all fixes above) passes 0 failures, including all OR/CO value
anchors in `checks.py` (new and pre-existing) plus the two new raw-file SHA-256 entries in
`SOURCES.csv`.

**Not changed**: Colorado (`data/raw/co/` already had the most current publicly available
special-master report; no report newer than May 28, 2026 could be found — the May 2026 report
itself discloses that the parties entered dispute-resolution mediation in 2026, which may explain
the absence of a routine newer quarterly filing). Washington (the October 2026 report on hand
covers data only through September, already the panel's frozen end).

**Row effect**: `or_osh.parquet` 177 -> 204 rows (3 new metric values: 1 fines, 2 end-of-month);
`panel_cross_state.parquet` 1,145 -> 1,150 rows (OR 52 -> 57, WA 1,093 unchanged) -- the two new
end-of-month and the extended fines metrics are not part of the harmonized cross-state panel
schema, consistent with how the stock measure itself has never been (see `src/harmonize.py`'s
`load_or()`; a pre-existing, unrelated scope limit noted during this release's review but not
changed here).

## v2.0.0 — Colorado second-jurisdiction validation series added (2026-12-05)

**Published.** Version DOI **10.5281/zenodo.24885506** (minted 2026-12-06).

**Major, per the standing rule** ("a method, schema or scope change is a MAJOR"):
a new jurisdiction and a new runtime dependency.

Added:
- **Colorado special-master series** (`data/derived/co_special_master.parquet`):
  Tier-1/Tier-2 inpatient-restoration wait days and waitlist counts, built from 9
  special-master quarterly reports on the *Center for Legal Advocacy v. Barnes*
  docket (No. 1:11-cv-02285-NYW, D. Colo.), now in `data/raw/co/` with per-file
  provenance in `SOURCES.csv`. It is a **standalone validation series**, not merged
  into the Washington–Oregon harmonized `panel_cross_state.parquet`.
- **`src/co_special_master.py`** — the extractor, wired into `verify.py`'s
  re-execution gate so Colorado rebuilds byte-identically from the raw reports and is
  anchored in `checks.py` (same discipline as Washington/Oregon).
- **OCR dependency**: one report (`sm_2024-11-28.pdf`, Doc 301) embeds a broken
  cid-encoded font on two of its pages; ten of its values are recovered by OCR of
  those two page renders (the page-14 waitlist-count table and the page-11 wait-times
  table), so `requirements.txt` now pins `pytesseract` and documents the Tesseract
  engine (5.5.3). All other Colorado values are plain `pdfplumber` extraction.

Reviewed:
- `SAFETY_REVIEW.md` addendum — the 9 Colorado reports cleared for public
  redistribution under the same three-tier PII/sealing review as Washington/Oregon
  (the OCR blind-spot report inspected as images); `data/raw/NOTICE` updated.

Unchanged: the Washington and Oregon data, the harmonized panel, and their hashes.

## v1.3.0 — Washington panel extended to September 2026; facility-attribution defect fixed (2026-11-24)

**Published.** Version DOI **10.5281/zenodo.24803874** (minted 2026-12-03).

**Minor, not patch — and this entry answers the numbering question v1.0.1 parked.**
That earlier entry flagged, for the owner to decide, whether a window extension
should be its own major version rather than a ".1" patch. The standing rule from
this release onward: **reporting maturation within the documented
latest-vintage-wins method is a MINOR; a method, schema or scope change is a
MAJOR.** Nothing here breaks a consumer — no row dropped, no column or file
renamed, no schema change — and version DOIs are immutable, so anyone citing
v1.2.0's numbers still has them.

### A superseded figure that could never be corrected — also present in v1.0.0 through v1.2.0
Found 2026-11-25 while scoping an OCRP row-count divergence.

**What was wrong.** `OCRP / restoration / outpatient` for **2021-08** recorded 1 completion, a
3.0-day median and 100% compliance, from `Trueblood-Report-2021-09.pdf`. **DSHS restated that
month to zero**: both `Trueblood-Report-2022-08.pdf` and `-2022-09.pdf` print `Aug-21` with 0
signed, 0 completed and `n/a` for every timing column. The deposit kept the superseded figure.

**Why.** `_parse_grid()` discarded any row whose average *and* median were both null. A
zero-activity month prints `n/a` for every timing column, so the restatement was dropped at
parse time, never entered the frame, and never reached the dedup — so the documented
latest-vintage-wins rule had nothing to compare against. The rule was silently inapplicable to
**any** DSHS correction down to zero.

**Fixed.** `src/wa_trueblood.py::_parse_grid()` now emits zero-activity months (including rows
carrying no compliance cell at all), and the all-null-timing drop moved to **after** dedup in
`build_panel()`. Such a row still does not belong in a timeliness panel; it just has to arrive
first so it can evict a stale predecessor before both are discarded.

**Row effect: 1,081 → 1,080.** Exactly one key dropped
(`OCRP/restoration/outpatient/2021-08`), **0 keys added, 0 cells changed anywhere else** —
measured across the whole panel. Consumers of `facility="TOTAL"` and every inpatient series are
untouched.

### A facility-attribution defect, fixed here — present in v1.0.0 through v1.2.0
Found 2026-11-24 while verifying the extractor against the raw PDFs. **Every
previously published version of this deposit carries it**, and those version DOIs
are immutable, so this entry is the correction of record for them.

**What was wrong.** For **2018-09, 2018-10 and 2018-11** the
`WSH / restoration / inpatient` rows held the **Residential Treatment Facilities**
grid's values — all seven extracted fields, not one column. WSH's own values for
those months were absent entirely, and RTF's own rows for **2018-08 … 2018-11**
were never written at all (which is why RTF appeared to start at 2018-12).
`orders_completed`, shipped against correct: **22/31/25 → 55/77/70**. The largest
distortion was in wait times, where RTF's 29.5 days stood in for WSH's 72.3.

**Why.** DSHS publishes WSH and RTF inpatient-restoration data as two grids on one
page under one combined heading ("Western State Hospital **and** Residential
Treatment Facilities"). `parse_report` attributed each grid from a fixed 76-point
band above it; for the lower grid that band falls inside the upper grid's footnotes
and holds no title, so the code fell back to a page-wide join of *every* title on
the page, and `_classify()` resolves `"western"` before `"residential"`. A second
mechanism picked the survivor: `build_panel` sorted with pandas' default
**non-stable** quicksort before `drop_duplicates(keep="last")`, so for four months
the winner was an artifact of numpy's introsort — permuting input order flipped up
to 4 published rows.

**Fixed.** `src/wa_trueblood.py` now attributes each grid only from the region
strictly between the previous table's bottom and its own top (taking the last title
line in it), plus a scan of the table's own leading rows for grids that carry their
title *inside* their bbox with a blank first row; `kind="stable"` on the dedup sort;
and a **pre-dedup** assertion that fails the build if one report emits two rows for
the same series-month. `src/checks.py` gains a facility-additivity gate
(`TOTAL == WSH+ESH+RTF` for restoration completions) — a cross-table identity the
extractor cannot manufacture. It flags all four damaged months on the old panel and
none on the new. `src/checks.py`'s existing duplicate-key assert is now documented
as unable to fail: it runs after `drop_duplicates`.

**Row effect:** 1,077 → **1,081** (4 RTF rows recovered, **0 dropped**, 20 cells
corrected). Consumers of `facility="TOTAL"` are unaffected: the TOTAL grid is
published in its own table on its own page, and no duplicate key ever arose outside
`WSH/restoration/inpatient`.

**Already-public divergence this resolves.** The same defect was diagnosed and
fixed in the project's dashboard tree on 2026-08-31 and never ported here, so the
public dashboard and this deposit have disagreed on these rows since August.

### The window extension
- WA panel **2018-01…2026-05 → 2018-01…2026-09**; **1,033 → 1,080 rows** at this
  2026-11-24 staging (1,077 from the window extension, **+4** from the attribution
  fix, **−1** from the superseded-OCRP fix, both above), later **→ 1,093** by the
  2026-12-03 engine sync below;
  **101 → 105 distinct periods**. 44 rows appended, **0 dropped**.
- Four new source documents: `Trueblood-Report-2026-07.pdf` through
  `-2026-10.pdf`. Corpus **109 → 113** (Washington 91 → 95; Oregon unchanged at 18).
- `src/wa_trueblood.py`'s `canonical_months()` end moves `(2026, 6) → (2026, 10)`.
- At this 2026-11-24 staging, rebuilt offline from `data/raw/` to `_dfhash
  61b96ebeab0fd1ce` at 1,080 rows. (The window extension alone produced
  `0ccc2f2b54fcc7c9` at 1,077 rows; the attribution fix moved it to
  `ff58eed24448670d` at 1,081; the superseded-OCRP fix moved it to
  `61b96ebeab0fd1ce` at 1,080.) The 2026-12-03 engine sync below superseded this,
  moving the committed parquet to `797d7a73e2850488` at **1,093** rows.

### Previously published values that CHANGED — disclosed in full
This deposit corrected itself once for shipping an undisclosed window extension,
so both categories are itemised rather than summarised.

**Seven measured cells, all in 2026-05**, the month that was previously last and
therefore least mature. `orders_signed`: ESH/evaluation/jail 93→94,
RTF/restoration/inpatient 6→7, TOTAL/evaluation/jail 573→574,
TOTAL/restoration/inpatient 147→149, WSH/restoration/inpatient 114→115.
`orders_completed`: TOTAL/evaluation/jail 532→533, WSH/evaluation/jail 456→457.
These are DSHS restating its own May-2026 figures in a later report vintage —
the maturation `src/checks.py` already documents as expected. **No wait-time and
no compliance-percentage value changed anywhere in the panel.**

**393 provenance cells across 131 rows, periods 2025-06…2026-05.** Those rows'
`report`, `source_url` and `source_sha` now name a newer report vintage, because
latest-vintage-wins re-attributed them. The measured values on those rows are
unchanged. This is the larger of the two changes by cell count and the one most
likely to be omitted; for a deposit whose claim is per-value provenance it is
the one that can least afford to be.

### Deliberately NOT re-scoped
`data/derived/wa_outliers.parquet` and `wa_delay_reasons.parquet` stay frozen at
report vintage 2026-06 (mature months through 2026-04), so the two mechanism
tables now end **earlier** than the main panel. Re-deriving the numbers quoted
from them is a separate decision, not taken here. `src/wa_outliers.py` gains a
`FROZEN_REPORT_VINTAGE_END` guard and a filter so `build()` no longer
blind-globs `data/raw/wa/` — previously these two tables had **no freeze at all**
and would have drifted silently the next time `build()` ran against a grown raw
directory.

### Provenance finding: the recorded source URLs no longer serve the files
While adding the four `SOURCES.csv` rows, every `manuals.dshs.wa.gov` URL in
this file was tested. **All of them now return a ~315 KB HTML page rather than a
PDF**, including rows whose `url_confidence` says `confirmed` — verified by
downloading and hashing (every URL returns the same body hash,
`265fa4cbb2ad…`, which is not any PDF). DSHS appears to have reorganised the
site, and the `source_hub` page no longer exposes the report links either. The
four new rows are therefore recorded as **`inferred`**, not `confirmed`.

This does not affect the data: every document is archived in `data/raw/` and
every byte is pinned by SHA-256 in `SOURCES.csv` — all **113 rows re-verified
against their files for this release, 0 mismatches**, which is exactly the
guarantee an archival deposit exists to provide. But the `url_confidence` column
is now misleading for the pre-existing rows, and re-confirming them against
whatever URL pattern replaced the old one is **open work for the owner**, flagged
here rather than silently left.

### Re-pinned
`results/canonical.json` — `raw_sha` gains the four new documents;
`derived_rows.wa_trueblood_panel` 1,033 → **1,093** (1,080 at the 2026-11-24
staging, then +13 by the 2026-12-03 engine sync below);
`derived_hash.wa_trueblood_panel` → `797d7a73e2850488`; `panel_cross_state` and
its `panel_hash` (now `04d21aaddff78c8b`) regenerated by `verify.py --commit`.

### Documentation
Counts and windows corrected in `README.md`, `docs/SOURCES.md`,
`docs/PIPELINE.md` and `SAFETY_REVIEW.md`. `src/wa_trueblood.py`'s v1.2 note
asked a reader to re-verify before trusting the panel and recorded no result;
it now states the completed verification. `src/wa_outliers.py` no longer points
a public reader at a file this deposit does not ship.

### Still open for this release
`src/checks.py` has **no value anchors for the four new months**. The precedent
set by v1.1 is anchors hand-read from the source PDF; panel-derived values would
be circular, so none were invented. The four newest months are therefore the
least gated data in the deposit.

### Engine sync to the paper/dashboard extractor (2026-12-03)
The deposit's extractors (`src/wa_trueblood.py`, `src/or_osh.py`,
`src/wa_outliers.py`) were synced to the current paper/dashboard extraction
engine — the hardened older-format recovery (font-shattered "Court Orders
Completed" headers, whitespace-insensitive facility classification) that the
peer-reviewed analysis and the public dashboard already read from as of
2026-12-02. The paper's gated panel was already at this state; this release
brings the **deposit** into exact agreement with it, so the deposit, the paper
and the dashboard now rebuild from the same extractor and agree cell-for-cell on
the shared window.

**Row effect: 1,080 → 1,093.** 13 source-faithful early-2018 rows recovered, 0
dropped: `WSH/evaluation/jail` for 2018-01…08 and the `TOTAL` evaluation
(inpatient, jail) and `TOTAL` restoration (inpatient) roll-ups for 2018-01…03 —
each printed in the corresponding 2019-02…2019-09 report (e.g.
`TOTAL/evaluation/jail` 2018-05 = 345, the hand-read anchor the gate asserts).

**Cell effect: 31 cells corrected across 2018–2022**, all toward the source and
the gated paper values: chiefly recovery of the "Court Orders Completed" count on
the older-format 2018-03 tables (6 cells `nan`→value) and small count/timing
corrections on 2019 RTF/WSH/TOTAL restoration rows, plus one 2020-02
constant-mean artifact nulled by the mean-reject rule. **Every moved cell is in
2018–2022; the paper's headline estimates (the 2023–2026 recovery window) are
unaffected.** No key was removed.

**Re-pinned:** `derived_hash.wa_trueblood_panel` → `797d7a73e2850488`;
`panel_hash` → `04d21aaddff78c8b`; rebuilt offline from `data/raw/` and
re-verified by `verify.py` (0 failures). Raw provenance unchanged (113 inputs;
`SOURCES.csv` unchanged).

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
docstring and `docs/PIPELINE.md`, but never disclosed as a data change here. This correction
records that change; the broader question it raised — whether a window extension should be its
own major version rather than a ".1" patch — is settled by the versioning rule stated in the
v1.3.0 entry above (reporting maturation is a MINOR; a method, schema or scope change is a MAJOR).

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
