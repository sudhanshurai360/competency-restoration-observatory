# Competency Restoration Observatory data pipeline

*How raw court-monitor PDFs become the reproducible compliance panel. This deposit covers Washington (*Trueblood*) and Oregon (*Mink/Bowman*) under federal 7-day competency-restoration admission decrees, plus a Colorado (*Center for Legal Advocacy v. Barnes*) second-jurisdiction validation series. Current as of 2026-12-09.*

## Flow

```
  data/raw/<state>/*.pdf            immutable source (WA Trueblood monitor PDFs, etc.)
        │
        ▼   per-state extractors (one adapter per state — each parses its OWN format)
  wa_trueblood.py · or_osh.py · co_special_master.py
        │
        ▼   each writes a panel
  data/derived/*.parquet
        │
        ▼   harmonize.py  (union onto ONE comparable schema, with disambiguators)
  data/derived/panel_cross_state.parquet
        │
        ▼   verify.py  (gate: provenance + re-execution + invariants + checks.py anchors)
  results/canonical.json   (committed manifest everything is checked against)
```

Design in one line: **a common standard + shared plumbing + one adapter per state.** WA is the dense, load-bearing pillar (105 distinct monthly periods, 2018-01 … 2026-09 on the frozen panel); OR is a sparser decree-vs-decree comparison series; CO (v2.0.0) is a standalone second-jurisdiction validation series, re-executed and anchored like the panel but not harmonized into it. Adding a state = write one adapter that emits the common schema — the core never changes.

## Files (`src/`)

| File | Role |
|---|---|
| `config.py` | WA report URL patterns, paths, and the reproducibility-discipline statement. The actual cross-state schema contract is `harmonize.py`'s `COMMON` list. |
| `wa_trueblood.py` | **The main WA extractor.** Download → parse "Class Member Status" tables → anchor on the compliance-`%` column (columns drift, so we don't hardcode indices) → dedup 13-month rolling windows (latest report wins). |
| `harmonize.py` | Unions states onto the common schema with disambiguators (`wait_basis`, `wait_stat`, `is_aggregate`, `deadline_days`, `has_decree`) so different measures can't be silently mixed. Reindexes to `COMMON` — so WA's extra columns do **not** leak into the cross-state panel. |
| `verify.py` | Reproducibility gate: (1) raw SHA provenance (symmetric — fails on untracked files too), (2) rebuild-from-raw == committed, (3) schema invariants, (4) calls `checks.py`. |
| `checks.py` | Hand-read ground-truth value anchors for **all three jurisdictions (WA + OR + CO)** (independent of the parser — catches "runs fine but reads the wrong cell"). |
| `or_osh.py` | The OR adapter — parses the Oregon *Mink/Bowman* neutral-expert and court-monitor reports (aid-and-assist admission waits under the federal 7-day decree). |
| `co_special_master.py` | The CO adapter — parses the Colorado *Center for Legal Advocacy v. Barnes* special-master reports (Tier-1/Tier-2 inpatient-restoration wait days and waitlist counts). Uses `pdfplumber`, with a narrow `pytesseract` OCR fallback for the two cid-encoded-font pages of Doc 301. Standalone validation series, not harmonized into the cross-state panel. |
| `wa_outliers.py` | WA mechanism-series extractor — builds `wa_outliers.parquet` (threshold-censored backlog count) and `wa_delay_reasons.parquet` (DSHS's own coded delay reasons) offline from the same WA court-monitor PDFs in `data/raw/wa/`. Aggregate-only; independently re-derivable. The release-scoped `verify.py` ships it but does not run its reconcile step (that belongs to the full dev gate). |
| `_util.py` | The **only** genuinely-shared primitive: `sha12(path)` (provenance fingerprint). |

## One WA panel (v1.1) — previously two

- **`wa_trueblood_panel.parquet`** — the frozen, gated paper panel, periods **2018-01 … 2026-09**
  (**1,093 rows**). Locked and gated by `verify.py`; the paper, the dashboard and this deposit all
  read from this file.

**Changed in v1.1.** Through v1.0.x the deposit shipped a second file,
`wa_trueblood_panel_current.parquet` — a "living" panel that ran ahead of the frozen one because
the paper's window stopped at 2025-05 while the dashboard displayed data through 2026-05. That gap
is what allowed the published site and the published paper to describe different periods with
nothing to detect it. The frozen axis now extends to 2026-05, so the two files became
content-identical, and shipping two identical panels under different names invites exactly the
"which one did the paper use?" confusion this release exists to end. **The `_current` panel is
therefore no longer part of the public bundle**; it remains a dev-tree staging artifact for
preparing the next refresh, regenerable with `python wa_trueblood.py --current`.

Anyone who cited the v1.0.x deposit still has it: version DOIs are immutable, and v1.0.1 keeps the
file. See `CHANGELOG.md`.

Build the panel with `python wa_trueblood.py`, which rebuilds **offline** from the SHA-pinned raw
PDFs, exactly as the gate does.

## WA panel — data dictionary

| Column | Meaning |
|---|---|
| `state`,`period`,`facility`,`stage`,`setting` | keys (period = `YYYY-MM`; facility ∈ WSH/ESH/RTF/OCRP/TOTAL; stage ∈ evaluation/restoration; setting ∈ inpatient/jail/outpatient) |
| `orders_signed` | **Court Orders Signed = demand** (people entering the queue that month) |
| `orders_completed` | cases completed that month |
| `avg_days_to_completion`, `median_days_to_completion` | wait, order → completion |
| `pct_within_deadline` | **PRIMARY compliance** = % within 7 days from order **signature** (the *strictest* of the three the report prints) |
| `pct_within_alt2`, `pct_within_alt3` | the report's other two compliance columns. ⚠️ **Meaning is table-specific.** For restoration totals: alt2 = within-7d-from-**receipt**, alt3 = within-7d-receipt-or-14d-from-signature. For evaluation tables the 2nd/3rd columns mean different things — **do NOT pool alt2/alt3 across `stage`.** |
| `report`, `source_url`, `source_sha` | provenance (which report each row came from + its SHA-12) |

## How to run

```bash
cd src
python wa_trueblood.py            # rebuild the FROZEN paper panel (2018-01..2026-09)
python wa_trueblood.py --current  # rebuild the LIVING tool panel (through latest report)
python verify.py                  # the gate — must print "PASSED — 0 failure(s)"
python verify.py --commit         # re-pin the manifest (required after ANY schema change)
```

## Design rules (do not violate)

1. **Additive schema changes still require `verify.py --commit`.** Adding a column changes the derived hash; the gate will go red until the manifest is re-pinned. A benign red gate trains you to ignore it — re-commit immediately.
2. **The per-state `MON`/`_num`/`_period` helpers are NOT redundancy.** They look similar but each parses a different date/number format (WA `JAN-24`, OR `january 2024`). Merging them would couple independent adapters and break parsing. Only `sha12` is truly shared (`_util.py`). **Do not "de-duplicate" the date/number helpers.**
3. **Provenance ≠ correctness.** SHA + re-execution prove the code is deterministic, not that it reads the PDF right. Correctness is guarded by the hand-read anchors in `checks.py` — add a new anchor (verified by eye against the source PDF) whenever you touch parsing.
4. **Downloads fail loudly.** `download_report` uses a certifi TLS context (primary) + curl (guarded last resort) and prints every failure reason, distinguishing "not published yet" (all hosts 4xx) from a real break. The original silent `except: continue` froze the data a year unnoticed — never reintroduce a silent skip.
