"""WA Trueblood monthly-report extractor (Competency Restoration Observatory v0).

Proves the load-bearing assumption: a clean longitudinal competency-services
time-series can be parsed from WA DSHS's monthly court-monitor PDFs (2018+ format).

Each monthly report carries a 13-month rolling grid per facility/service table
(e.g. "Table 2. Class Member Status WSH - Jail-based Competency Evaluations").
Columns drift across years, so we DON'T hardcode indices — we anchor on the
compliance-"%" columns: the two numeric cells just before the first %-cell are
[Average, Median] days-to-completion, and the integer before them is Orders
Completed. Overlapping 13-month windows are deduped (latest mature value wins).

Provenance: every row carries source_url + source_sha.
"""
from __future__ import annotations
import re
from pathlib import Path
import pdfplumber, pandas as pd
import config as C
import _util

MONTH_RE = re.compile(r'^\s*(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)[-\s]?(\d{2})\s*$', re.I)
MON = {m: i + 1 for i, m in enumerate(
    ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"])}
NUM_RE = re.compile(r'^-?\d+(\.\d+)?$')

# the panel's primary key: one row per series-month
KEY_COLS = ["state", "facility", "stage", "setting", "period"]

# Declared first DATA period of the panel. See the floor applied at the end of build_panel()
# for why this is a stated design choice rather than an artifact of extractor capability.
FIRST_PERIOD = "2018-01"

def _period(cell: str):
    m = MONTH_RE.match(cell or "")
    if not m: return None
    return f"20{m.group(2)}-{MON[m.group(1).upper()]:02d}"

def _num(cell):
    s = (cell or "").replace(",", "").replace("%", "").strip()
    return float(s) if NUM_RE.match(s) else None

# The "Court Orders Completed" count column first appears in the 2019-04 report, not 2019-05
# as this comment previously said: 2019-04 pp.8 and 15 both print a "Court Orders Completed4"
# column and the structural detector below fires True on all TEN of that report's month-grid
# segments, spread across nine pages (p.9 carries two). An earlier draft of this comment said
# "nine segments"; it had counted pages.
# The error was invisible while 2019-04 was almost entirely unparsed, and became consequential
# only when the recovery path started reading it. Older-format
# tables (2019-03 and earlier) have no such column, so the positional anchor at p0-3 would
# land on the incomplete-referrals median instead. Detect the column structurally by its
# header text and NULL orders_completed when the table lacks it (never read the wrong cell).
COMPLETED_HDR_RE = re.compile(r'court\s*orders?\s*completed', re.I)

def _has_completed_col(data) -> bool:
    """True iff this month-grid table actually carries a 'Court Orders Completed' column.
    Reads the table's own header cells (the non-period rows above the data) — structural,
    not month-hardcoded. Only the standalone count header matches; the compliance-% phrases
    ('Percent completed within 7 days ...') do not, because 'court orders' precedes 'completed'."""
    for r in data:
        if not r: continue
        if _period(r[0] or ""):            # reached the data rows; headers are above them
            continue
        for c in r:
            if c and COMPLETED_HDR_RE.search(c):
                return True

    # STRUCTURAL FALLBACK, for pages recovered by _broken_font_fallback. Their header text is
    # shattered by the font defect: on these pages extract_text() renders the label as
    # "Com pleted" / "Com pleted 5" and the x_tolerance=7 row carries it as a bare token in a
    # header line such as 'Signed 2 incomplete referrals Completed 4', with "Court Orders" and
    # "Completed" stacked on SEPARATE lines as a vertical header -- so no phrase match can
    # succeed however the whitespace is normalised. (An earlier draft of this comment quoted
    # the label as "C o m p le t e d 4". That string occurs nowhere in the 95-report corpus; it
    # was invented. It is recorded here rather than silently deleted because a fabricated
    # quotation is the exact defect this file's history is made of.) Without this the detector
    # answers False on every recovered page and _parse_grid drops a count the table plainly
    # carries (measured by rebuilding with only this branch disabled: 129 rows lose
    # orders_completed, 0 gain it, no other column moves; the figure is 116 only against the
    # committed pre-fix parquet, a different baseline. Among them TOTAL/evaluation/jail
    # 2018-05 = 345, which verification/handread/ledger.jsonl records as hand-read from the
    # rendered page).
    #
    # The signature is the printing convention, not the wording: _parse_grid reads
    # [p0-3, p0-2, p0-1] as (completed, avg_days, median_days) where p0 is the first
    # compliance-% cell. DSHS prints counts as bare integers and wait-times to one decimal, so
    # a table that carries the count has an INTEGER at p0-3 with DECIMALS at p0-2 and p0-1
    # ("... 330 10.4 10.0 94% ..."), while a table without it has a timing value or n/a there
    # ("... 0.0 n/a n/a 94% ..."). Require the pattern on a majority of data rows so a single
    # odd row cannot decide it.
    hit = tot = 0
    for r in data:
        if not r or not _period(r[0] or ""):
            continue
        pct_idx = [i for i, c in enumerate(r) if c and "%" in c]
        if not pct_idx or pct_idx[0] < 3:
            continue
        p0 = pct_idx[0]
        tot += 1
        cnt, avg, med = r[p0 - 3], r[p0 - 2], r[p0 - 1]
        if (re.fullmatch(r'[\d,]+', cnt or "")
                and re.fullmatch(r'\d+\.\d+', avg or "")
                and re.fullmatch(r'\d+\.\d+', med or "")):
            hit += 1
    return tot > 0 and hit > tot / 2

def _ssl_ctx():
    """A properly-verified TLS context even on a Python whose default cert store is
    misconfigured (the macOS 'Install Certificates' gap = CERTIFICATE_VERIFY_FAILED,
    the real root cause of the silent download failures). Uses certifi's CA bundle."""
    import ssl
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()

def download_report(year: int, month: int, force=False, verbose=True) -> Path | None:
    """Fetch one monthly report over a properly-verified TLS context (certifi), with a
    guarded curl last-resort. FAILS LOUDLY with per-URL reasons and correctly distinguishes
    'not published yet' (every host returns HTTP >=400) from a real error — so the silent
    staleness that froze this data for a year (a bare `except: continue`) cannot recur."""
    out = C.RAW / "wa" / f"Trueblood-Report-{year:04d}-{month:02d}.pdf"
    if out.exists() and not force:
        return out
    import urllib.request as U, urllib.error as UE, subprocess, shutil
    ctx = _ssl_ctx()
    errors, http_status = [], []
    for url in C.wa_report_urls(year, month):
        # 1) urllib with a real CA bundle — the primary, portable path
        try:
            req = U.Request(url, headers={"User-Agent": "Mozilla/5.0 (Competency Restoration Observatory research)"})
            data = U.urlopen(req, timeout=60, context=ctx).read()
            if data[:4] == b"%PDF":
                out.write_bytes(data); return out
            errors.append(f"{url}: HTTP 200 but not a PDF (starts {data[:12]!r})")
            continue
        except UE.HTTPError as e:
            http_status.append(e.code); errors.append(f"{url}: urllib HTTP {e.code}")
            continue                                          # a definite HTTP status; curl won't differ
        except Exception as e:
            errors.append(f"{url}: urllib {type(e).__name__}: {e}")
        # 2) curl last-resort — only if urllib hit a NON-HTTP error (e.g. TLS on a stripped box)
        if shutil.which("curl"):
            try:
                r = subprocess.run(["curl", "-fsS", "--max-time", "60", "-o", str(out), url],
                                   capture_output=True, timeout=90)
                if r.returncode == 0 and out.exists() and out.read_bytes()[:4] == b"%PDF":
                    return out
                out.unlink(missing_ok=True)
                if r.returncode == 22:                        # curl --fail: server returned HTTP >=400
                    http_status.append(404); errors.append(f"{url}: curl HTTP error (>=400)")
                else:
                    errors.append(f"{url}: curl rc={r.returncode} {r.stderr.decode()[:80]!r}")
            except Exception as e:
                errors.append(f"{url}: curl {type(e).__name__}: {e}")
    # honest classification: every host returned >=400 -> not published yet; anything else = a real break
    not_published = bool(http_status) and all(c and c >= 400 for c in http_status)
    if verbose:
        tag = "not published yet" if not_published else "DOWNLOAD FAILED"
        print(f"  [{tag}] {year:04d}-{month:02d}:")
        for e in errors:
            print(f"      - {e}")
    return None

def _classify(title: str):
    """Map a (concatenated) table title -> (facility, stage, setting).

    WHITESPACE-INSENSITIVE. Every test is tried on the title as printed and again with all
    whitespace removed, because this corpus splits words mid-token when a font breaks
    ("W estern", "Restorati on", "In patient"). Callers used to retry by squashing the title
    and calling again, which was a one-way ratchet: squashing cannot match any pattern that
    CONTAINS a space, so the retry silently dropped every multi-word test
    ("behavioral health treatment", "inpatient competency services") while still letting a
    single-token facility keyword through. On a combined "Western ... and Residential
    Treatment Facilities" page -- the exact shape the recovery path fires on -- that handed
    the RTF grid a WSH label. Normalising BOTH sides removes the asymmetry. Measured over
    every title the corpus feeds this function and every table name the publisher's List of
    Tables declares: 0 classifications change."""
    t = title.lower()
    ts = re.sub(r"\s+", "", t)
    def has(pat: str) -> bool:
        return pat in t or pat.replace(" ", "") in ts
    if has("total"):                       fac = "TOTAL"
    elif has("western"):                   fac = "WSH"
    elif has("eastern"):                   fac = "ESH"
    # RTF synonyms. DSHS renamed this facility class in the per-table titles from ~2025
    # ("Behavioral Health & Treatment Centers") while leaving the older "Residential Treatment
    # Facilities" wording in the section heading above them. The ampersand defeats a
    # "behavioral health treatment" substring test, so until 2026-11-25 those titles classified
    # as "?" on their own and were only rescued by the stale section heading in the band. A
    # corpus-wide own-title audit surfaced all 16 of them. Matching "treatment cent" rather than
    # bare "behavioral health" is deliberate: the reports' own page furniture says "Behavioral
    # Health Administration", and since this branch sits AFTER "total"/"western"/"eastern" but
    # BEFORE "ocrp", a loose test could capture an OCRP table whose band caught that header.
    elif (has("residential") or has("bhtc")
          or has("behavioral health treatment")
          or (has("behavioral health") and has("treatment cent"))): fac = "RTF"
    elif has("ocrp") or has("outpatient competency restoration"):                  fac = "OCRP"
    else:                                  fac = "?"
    stage = "restoration" if has("restoration") else "evaluation" if has("evaluation") else "?"
    if stage == "?":
        if fac == "OCRP":                                 # OCRP = Outpatient Competency RESTORATION Program
            stage = "restoration"
        elif has("inpatient competency services") or has("inpatient services"):
            # WA convention: the UNQUALIFIED inpatient table is the evaluation one (restoration
            # always says 'Restoration'). "inpatient services" (without "competency") is the
            # old-format TOTALS title, which drops the word: "...(Totals) - Inpatient Services"
            # (Trueblood-Report-2018-11.pdf p.12 et al). Ported from the dashboard copy
            # 2026-11-25 alongside _broken_font_fallback: without it those recovered TOTALS
            # tables classify as stage="?". Only reached once "restoration"/"evaluation" are
            # both confirmed absent from the title, so modern titles never hit this branch.
            stage = "evaluation"
    setting = ("outpatient" if has("outpatient") or has("ocrp")
               else "jail" if has("jail")
               else "inpatient" if has("inpatient") else "all")
    return fac, stage, setting

def _page_lines(pg):
    """[(top_y, line_text)] for every reconstructed text line on the page (by word position)."""
    by_row = {}
    for w in pg.extract_words():
        by_row.setdefault(round(w["top"] / 3.0), []).append(w)
    lines = []
    for ws in by_row.values():
        ws = sorted(ws, key=lambda w: w["x0"])
        lines.append((min(w["top"] for w in ws), " ".join(w["text"] for w in ws)))
    return sorted(lines)

# Page-grids whose mean column was rejected as a publishing artifact, as
# (report, facility, stage, setting, value, n_rows). See _reject_constant_mean.
_CONSTANT_MEAN_REJECTED: list[tuple] = []

# A mean of a varying sample, printed to one decimal, cannot repeat exactly for months on
# end. Measured over all 95 reports (2026-11-27): the longest run of identical non-zero
# avg_days_to_completion within one page-grid is 3 rows (10 grids), and then nothing at all
# until 13 rows (exactly 1 grid). Any threshold in 4..13 selects that same single grid, so
# this bound is read off an empirical gap rather than tuned.
#
# MEDIANS ARE DELIBERATELY EXEMPT. Their run-length distribution is continuous to the full
# 13 (287 grids at >=4, 63 at >=8, 4 at 13) because a median piles on the statutory deadline:
# ESH jail evaluations print median 14.0 for every month from 2022-11 to 2024-02, agreed by
# all 20 covering vintages, then break cleanly to 11.0. Applying this rule to medians would
# discard real data.
_CONSTANT_MEAN_MIN_ROWS = 4

def _reject_constant_mean(rows, name):
    """Null a mean column that is constant down >=4 month rows: it is not a measurement.

    Found by cross-vintage replication, not by inspection. Trueblood-Report-2021-03.pdf
    p.20 (TABLE 9, inpatient-evaluation totals) prints avg_days_to_completion = 14.8 on all
    13 of its month rows. The page's text layer is intact and pdfplumber reads it correctly,
    so every text-layer check passed it; it is DSHS's own error, not an extraction defect.
    It mattered because 2021-03 is the LAST vintage whose 13-month window reaches 2020-02,
    so latest-vintage-wins adopted 14.8 for that month against 23.5 printed by the twelve
    other vintages that cover it -- between neighbours of 20.1 and 48.8.

    The column is rejected rather than the one cell patched: a hand-patched cell would agree
    with the parser today and go on masking a regression in the path that produces it, which
    is the failure mode the retired 2022-06 alt3 override had.

    MEASURED CONSEQUENCE, stated because an earlier draft of this note got it wrong. Dedup
    selects whole ROWS, not cells, so rejecting the column does NOT fall through to the
    next-latest vintage: 2021-03 still wins the row on its other (sound) columns and
    (TOTAL, evaluation, inpatient, 2020-02) avg_days_to_completion becomes NaN -- the first
    NaN this column has ever carried (0 of 1,093 rows before this rule).

    NaN is the intended outcome, not a limitation worked around. Backfilling 23.5 from the
    twelve agreeing earlier vintages was considered and rejected: the row's `report` column
    would still read 2021-03 while one of its cells came from 2021-02, making a mixed-vintage
    row carry single-vintage attribution. That is the same class of quiet misattribution this
    extractor exists to prevent. A cell whose source record is corrupt is recorded as having
    no reading, and the rejection is printed on every build.
    """
    vals = [r["avg_days_to_completion"] for r in rows
            if r["avg_days_to_completion"] not in (None, 0)]
    if len(vals) < _CONSTANT_MEAN_MIN_ROWS or len(set(vals)) != 1:
        return
    r0 = rows[0]
    _CONSTANT_MEAN_REJECTED.append(
        (name, r0["facility"], r0["stage"], r0["setting"], vals[0], len(vals)))
    for r in rows:
        r["avg_days_to_completion"] = None


def _parse_grid(data, fac, stage, setting, name, sha, url):
    """Parse one month-grid table; anchor columns on the compliance-% cell.

    ADDITIVE (2026-07-11), leaves all prior columns byte-identical:
      - orders_signed        = Court Orders Signed (DEMAND) = first numeric after the month
      - pct_within_alt2/alt3 = the 2nd/3rd compliance-% columns the table carries.
        For the restoration totals (Table 11) the three are, in order:
        within-7d-from-order-SIGNATURE (=pct_within_deadline, our primary/strictest),
        within-7d-from-RECEIPT-of-order, and within-7d-receipt-or-14d-from-signature.
        (Meaning is table-specific; documented in each table's column headers.)"""
    out = []
    has_completed = _has_completed_col(data)     # old-format tables lack the count column
    for r in data:
        if not r: continue
        period = _period(r[0])
        if not period: continue
        pct_idx = [i for i, c in enumerate(r) if c and "%" in c]
        # A ZERO-ACTIVITY month prints no compliance cell and no wait times -- every timing
        # column reads "n/a". Such a row carries no measurement, so it is dropped from the
        # panel; but it must still be EMITTED here so the dedup in build_panel() can see it.
        # Reason: DSHS restates months down to zero in later vintages, and dropping the row at
        # parse time means the restatement never reaches dedup, so latest-vintage-wins silently
        # does not apply and the panel keeps the earlier, superseded non-zero value forever.
        # Measured real case: OCRP 2021-08 shipped 1 completion / 3.0-day median / 100% from
        # Trueblood-Report-2021-09.pdf, while the 2022-08 and 2022-09 reports both restate that
        # month to 0 with n/a timing. The stale row survived into every published version and
        # moved a published p-value (OCRP own-rate Fisher 0.102 against a corrected 0.069).
        # The all-null-timing drop now happens AFTER dedup, in build_panel().
        if pct_idx:
            p0 = pct_idx[0]
            med = _num(r[p0 - 1]) if p0 - 1 >= 0 else None
            avg = _num(r[p0 - 2]) if p0 - 2 >= 0 else None
            # only read the count when the table actually has the column; else NULL (never grab
            # the adjacent incomplete-referrals median that sits at p0-3 in the old format).
            completed = (_num(r[p0 - 3]) if (has_completed and p0 - 3 >= 0) else None)
            pct = _num(r[p0])
            pct2 = _num(r[pct_idx[1]]) if len(pct_idx) >= 2 else None
            pct3 = _num(r[pct_idx[2]]) if len(pct_idx) >= 3 else None
        else:
            # zero-activity marker: record the month, claim no measurement from it.
            med = avg = completed = pct = pct2 = pct3 = None
        signed = _num(r[1]) if len(r) > 1 else None                 # demand = orders signed (col 1)
        out.append(dict(state="WA", period=period, facility=fac, stage=stage, setting=setting,
                        orders_signed=signed,
                        orders_completed=completed, avg_days_to_completion=avg,
                        median_days_to_completion=med, pct_within_deadline=pct,
                        pct_within_alt2=pct2, pct_within_alt3=pct3,
                        report=name, source_url=url, source_sha=sha))
    _reject_constant_mean(out, name)
    return out

# Census of pages this recovery path could NOT read, as (report, page, reason). A page that
# cannot be parsed must be a RECORDED fact, not an absence: the defect this whole path exists
# to fix was that data pages across many vintages looked exactly like pages with no data on
# them, and nothing could tell the difference.
#
# STATUS, stated exactly (2026-11-27). build_panel() prints a per-reason COUNT at the end of
# every build, and names individually only the pages in a defect category -- not the whole
# list. NOTHING GATES ON IT YET -- checks.py does not import it. An earlier version of this
# comment claimed "checks.py gates on it" when four greps for _FALLBACK_UNPARSED returned only
# this file; that claim was false when written, which is the same species of defect as the
# allowlist comment this path replaced. The gate is a separate, named piece of work and this
# note will say so only once it exists.
#
# Reasons are the CENSUS_* enum below rather than prose (CENSUS_TITLE alone appends the
# offending title after the enum value, so readers can see what failed), and only CENSUS_LOSS
# and CENSUS_TITLE
# are defects. A bare len(...) == 0 assertion could never pass and would be tuned away: most
# entries are contents and narrative pages, which contain the literal trigger phrase.
_FALLBACK_UNPARSED: list[tuple[str, int, str]] = []

_DATA_TOKEN = re.compile(r'^(?:[\d,]+(?:\.\d+)?%?|n/?a|-{1,2}|\*)$', re.I)


def _looks_like_data_row(toks):
    """True when a period-led token list is a GRID ROW rather than prose that happens to open
    with a month token.

    Needed because footnote text can begin with a month: Trueblood-Report-2019-04.pdf p.8 ends
    with "...AUG-18 are taken from previously reported classmember populations provided with
    monthly court report submissions...", whose first token _period() matches. Without this the
    footnote is admitted as a data row AND, because it repeats a period already seen, it splits
    the page into a spurious second segment that then gets classified as a restoration
    sub-table. A real grid row is a month followed by numbers, percentages or n/a.
    """
    rest = toks[1:]
    if len(rest) < 3:
        return False
    return sum(bool(_DATA_TOKEN.match(t)) for t in rest) >= 0.8 * len(rest)


def _x7_rows(pg):
    """Reconstruct a page's rows from x_tolerance=7 words, re-attaching split percent signs.

    Factored out of _broken_font_fallback so the unparsed-page census classifier
    (_census_reason) sees EXACTLY what the recovery path sees. Two separate
    reconstructions would drift, and a census that disagrees with the parser about what is
    on a page is worse than no census: it would licence exactly the "the check said it was
    fine" reasoning that let a three-filename allowlist go unexamined. Span, measured from git
    rather than asserted: the allowlist entered the dashboard tree 2026-09-11 (72c0188) and
    this tree 2026-11-25 (60a71f7), so it gated a WORKING path for ~2.5 months there and 2 days
    here. The paper panel's own exposure is longer and has a different cause -- this extractor
    was created 2026-08-24 (7675558) and had no recovery path at all until 60a71f7, so roughly
    three months of builds dropped these pages for want of the code, not for want of a gate.
    An earlier draft of this comment said "eleven months", which no reading supports.

    Returns [(y, [token, ...]), ...] sorted top-to-bottom."""
    words = pg.extract_words(x_tolerance=7)
    by_row = {}
    for w in words:
        by_row.setdefault(round(w["top"] / 3.0), []).append(w)
    rows = []
    for ws in by_row.values():
        ws = sorted(ws, key=lambda w: w["x0"])
        toks = []
        for w in ws:
            t = w["text"]
            # Re-attach a percent sign split off its number. At x_tolerance=7 some pages emit
            # "31" and "%" as separate words (2023-07 pp.19/22 among them), and _parse_grid
            # anchors its column arithmetic on the FIRST cell containing "%". A bare "%" cell
            # moves that anchor one position left, so median lands in avg, the compliance
            # percentage lands in median, and the percentage itself reads as NaN -- i.e. the
            # row silently shifts rather than failing.
            #
            # Cross-checked against verification/handread/ledger.jsonl, stated precisely so the
            # check is not credited with more than it did: the hand-read of ESH/evaluation/jail
            # 2022-06 is of Trueblood-Report-2023-06.pdf p.19 (159 / 116 / 20.3 / 17.0 / 31% /
            # 36% / 43%). No ledger entry photographs 2023-07 p.19, the page this fix actually
            # repairs -- the ledger's page set was selected by replaying this parser, so pages it
            # could not read are absent from it by construction. The two vintages print the same
            # month and agree on every field but pct_within_alt3 (43 in 2023-06, 50 in 2023-07;
            # see the retired-override note at the end of build_panel). So the ledger confirms the
            # VALUES this fix restores -- completed 116, avg 20.3, median 17.0, pct 31, emitted
            # before the fix as nan / 17.0 / 31.0 / nan -- without having read the page itself.
            if t == "%" and toks:
                toks[-1] += "%"
            else:
                toks.append(t)
        rows.append((min(w["top"] for w in ws), toks))
    rows.sort(key=lambda r: r[0])
    return rows


# Typed reasons for the unparsed-page census. An enum, not free text, because free text rots
# unnoticed: the allowlist this recovery path replaced carried a twelve-line prose
# justification that was simply wrong, and nothing could tell.
#
# Only CENSUS_LOSS and CENSUS_TITLE are OUR defects. The other three name page shapes this
# extractor does not read, and each is asserted from POSITIVE evidence -- ink, or a month
# header, or a named non-month column -- never from the absence of tokens. That distinction is
# the whole design. An earlier draft of this classifier inferred every category from what it
# failed to find, which made it strictly monotone in font damage: an adversarial review
# demonstrated that shattering a real grid's month column reclassified it from a defect to
# "the source omitted the column", and shattering the whole page reclassified it to "not a
# data page". The worse the damage, the more innocent the verdict. That is the project's
# original defect in miniature, so the rules below are built the other way round.
CENSUS_LOSS     = "recoverable-grid-not-read"   # data-shaped page, nothing recovered: OURS
CENSUS_TITLE    = "unclassifiable-title"        # grid recovered, header did not classify: OURS
CENSUS_NO_MONTH = "month-column-absent"         # month column provably not PRINTED
CENSUS_RASTER   = "data-table-rasterized"       # the table is a bitmap; no text to parse
CENSUS_FIGURE   = "transposed-figure-table"     # real data, months along a ROW not a column
CENSUS_NONDATA  = "non-data-page"               # no evidence of tabular data at all
CENSUS_PARTIAL  = "grid-missed-on-normal-path"  # find_tables() saw fewer grids than exist: OURS


# Thresholds. Each sits in a gap MEASURED over all 378 census-bound pages, not chosen by
# taste -- three thresholds in the previous draft turned out to be inert (any value 1..5 gave
# identical output) and a fourth sat exactly on a real page's value, with zero margin.
#
#   image-area fraction : 0.000 on EVERY non-figure page; 0.49-0.64 when rasterized. Decisive.
#
# The month-token test is RELATIVE, not a fixed count, and that correction matters. An earlier
# draft used an absolute ">= 3 month tokens in some row", justified by a gap measured over
# census-bound pages -- where non-figure rows max out at 1. That population was the wrong one:
# the threshold's job is to behave correctly when a page that currently PARSES later fails, and
# over the 158 parsed pages 41 carry a row with 2 month tokens, because DSHS footnote 4 wraps
# as "...AUG-18 are taken from ... Counts since AUG-18 are from ...". Margin was one token, and
# one re-wrap would have relabelled a real 13-row loss as a figure page, i.e. as not a defect.
# Measuring the safety of a check only on the cases that already fail is precisely the
# selection bias that blinded this project's hand-read ledger.
#
# So a page is a figure page only when the row direction DOMINATES the column direction:
# a transposed table has many months across one row and few down column 0 (13 vs 4 on
# 2018-11 p.13; 6 vs 1 on 2019-10 p.17), while a real grid is the reverse (2 vs 13). No
# footnote re-wrap can invert that.
#
# _GRID_MIN_ROWS is 1, not 3: the corpus contains real OCRP grids of ONE and TWO month rows
# (2020-08 p.16, 2020-09 p.16), so a 3-row floor would file a small real grid as "not ours".
# Measured: no page currently classified non-data has even one month-led row, so the floor
# costs nothing today and removes the hole.
_FIGURE_MIN_ROW_MONTHS = 3
# A row of month labels carrying NO year ("APR MAY JUN ... APR"). _period() requires a
# two-digit year, so such a row scores 0 on every month test above and the page reads as a
# damaged grid.
#
# WHAT IT ACTUALLY DETECTS, measured by rendering and reading every page the predicate
# matches: mostly NOT yearless chart axes. Most are DSHS "Table 16. Monthly BHTC Data", a
# transposed DATA TABLE whose header prints months over a second line of year digits
# ("Apr May Jun ... Dec 2025" / "25 25 25 ... 25 Avg"); _x7_rows' round(top/3.0) bucketing
# splits the two lines, so the years never reach _period(). The predicate fires on an
# extractor artefact. Those pages are tier-0 and never reach the census today, but
# _CAPTION_WIDENED exists, so the dominance guard below is not optional.
#
# SCOPE: this branch changes exactly one page in the corpus, and that page is outside
# canonical_months(), so the gated build's [census] line is byte-identical without it. It
# serves the all-95 page accounting and nothing else. Do not read it as panel-affecting.
#
# THRESHOLD: successfully-read grid pages score at most 2; true figure pages score 12-13;
# nothing in the corpus scores in between. 8 is the midpoint of an empty gap, not a tuned
# bound -- any value in 3..13 is behaviourally identical here. The gap is the claim.
_FIGURE_MIN_BARE_ROW_MONTHS = 8
# A transposed table is wide and SHORT -- a month per column, a series per row -- so its
# bare-month row must outnumber the page's numeric rows; a grid is the opposite shape. This
# guard is what makes the branch safe. The conjunct it replaced, period_rows == 0, afforded
# nothing: _GRID_MIN_ROWS is 1, so the branch above has already returned for every
# period_rows >= 1, and period_rows == 0 is precisely what font-shattering PRODUCES. That
# made the verdict monotone in font damage -- the worse the damage, the more innocent the
# page -- and let a shattered grid be absolved as a figure. Pinned by _census_selftest.
_BARE_MONTH_RE = re.compile(
    r'^(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|SEPT|OCT|NOV|DEC)\.?$', re.I)
_RASTER_MIN_INK        = 0.20
_GRID_MIN_ROWS         = 1
_SHATTERED_MIN         = 0.25
# Figure pages must beat the column direction by a FACTOR, not by one token. Measured
# months-per-row divided by month-led-rows: the five real transposed pages sit at 3.2, 3.2,
# 3.2, 6.5 and 6.0; real month-grids sit at 0.07-0.14. A ~23x gap, so 2.0 has 14x of margin
# below and 1.6x above. The previous test, "strictly greater", left a 2-row grid one wrapped
# footnote token away from being filed as a figure page -- 251 corpus pages already carry a
# 2-month-token row and 15 real grids have <=2 month rows, so that margin was one token on
# both sides at once.
_FIGURE_DOMINANCE      = 2.0


def _image_fraction(pg):
    """Share of the page covered by raster images. Positive evidence that content exists
    which no text extractor can reach -- the one signal here that does not come from tokens."""
    area = float(pg.width) * float(pg.height)
    if not area:
        return 0.0
    ink = sum(max(0.0, im["x1"] - im["x0"]) * max(0.0, im["bottom"] - im["top"])
              for im in (pg.images or []))
    return min(ink / area, 1.0)


def _census_classify(max_row_months, period_rows, numeric_rows, ink, frag_led,
                     glyph_frac=0.0, bare_row_months=0):
    """Pure decision logic, separated from page parsing so it can be PROVEN able to return
    every value it defines -- see _census_selftest(). A category that cannot fire is not a
    category, it is a comment; this project has shipped several of those.

    Ordering is load-bearing and each branch is justified by positive evidence:
      1. months along a row, and MORE of them than down column 0 -> transposed chart table
      2. ink on the page     -> content exists that no text extractor can reach
      3. months down col 0   -> grid-shaped and we failed on it: OURS
      4. numeric grid -> is the month column MISSING, or merely unreadable? Decided by
         whether the grid's own rows begin with a letter fragment. A shattered month column
         leaves its glyphs in place ("Sep-18" -> "S","e","p","-","1","8"), so the row still
         leads with a single letter; a column the source never printed leaves the row leading
         with the next real value, a number. 0 such rows on 2026-01 p.27 (month genuinely
         absent) against 13 on a deliberately shattered 2019-09 p.8 -- decisive, not a tuned
         threshold. Any fragment-led row and the damage is OURS.

         This replaces an earlier test that looked for a named non-month header ("Court
         Orders Signed"). It did not work, and the way it failed is worth recording: a real
         grid carries that header too, so a page whose month column was damaged still
         satisfied it and was charged to the source. Positive evidence of the wrong thing is
         no better than absence.
      5. the page is mostly loose single letters -> the text layer is destroyed, so the
         absence of structure is evidence about US, not about the page.

         RE-MEASURED 2026-11-27 over all 1,362 admitted pages -- every page that can reach
         this classifier, not a sample. The glyph fraction maxes at 0.1545 (2019-10 p.10),
         then 0.1405 (2019-09 p.10), 0.1224 (2021-12 p.22); nine pages exceed 0.11.

         The previous version of this note cited four pages (0.008 at 2026-01 p.27, 0.012 an
         intact grid, 0.021 narrative, 0.036 a figure page) and concluded that 0.25 was "seven
         times the largest real value". Those four readings were real but they were not the
         maximum, and the margin they implied was wrong by a factor of four: the true ratio is
         1.6x, not 7x. The conclusion survives -- _SHATTERED_MIN still cannot fire on this
         corpus -- but the guard is far narrower than that sentence claimed. A vintage only
         ~62% more shattered than 2019-10 p.10 would trip it, which is a live possibility on
         a corpus whose font handling has already changed twice, not a hypothetical. Treat a
         firing as "re-measure this threshold", not as proof the page is destroyed.
      6. a row of month labels carrying no year, outnumbering the page's numeric rows ->
         transposed chart or table whose header the extractor split. Last among the
         positive-evidence branches, and the only one that is inert on the gated axis: it
         claims exactly one page in the corpus and that page is outside canonical_months().
         See _FIGURE_MIN_BARE_ROW_MONTHS for what it really detects and why the dominance
         test, not period_rows == 0, is what keeps it from absolving font damage.
      7. otherwise           -> no evidence of data"""
    # Column-direction evidence is tested FIRST and unconditionally. Three ordering defects
    # were found by test when it ran later, all the same shape -- an innocent verdict reachable
    # from a page that plainly carries a month column:
    #   * one extra month token on a wrapped footnote turned a 2-row grid into a figure page
    #     (251 corpus pages already carry a 2-month-token row and 15 real grids have <=2 month
    #     rows, so the margin was one token on BOTH sides at once);
    #   * a grid page carrying a large image was excused as rasterized;
    #   * _SHATTERED_MIN could never fire at all, because the numeric branch returned first --
    #     the guard added for total destruction was dead on arrival.
    # This ordering closes all three, and was measured against the evidence vectors of all
    # 6,095 corpus pages: zero pages change verdict.
    if period_rows >= _GRID_MIN_ROWS and period_rows >= max_row_months:
        return CENSUS_LOSS
    if (max_row_months >= _FIGURE_MIN_ROW_MONTHS
            and max_row_months >= _FIGURE_DOMINANCE * max(period_rows, 1)):
        return CENSUS_FIGURE
    if ink >= _RASTER_MIN_INK:
        return CENSUS_RASTER
    if period_rows >= _GRID_MIN_ROWS:
        return CENSUS_LOSS
    if glyph_frac >= _SHATTERED_MIN:
        return CENSUS_LOSS
    # A row of month labels carrying no year. Deliberately placed last among the
    # positive-evidence branches, after ink and after every month/period test, so it can only
    # ever claim a page that nothing stronger has already explained -- the ordering defect
    # this classifier's history is made of is an innocent verdict reached too early. The
    # position's LOWER bound is load-bearing and tested: one slot later, the numeric branch
    # claims 2016-05 p.11 first (it has numeric_rows 6) and returns CENSUS_LOSS.
    #
    # The DOMINANCE test, not period_rows == 0, is what keeps this branch honest; see the
    # note on _FIGURE_MIN_BARE_ROW_MONTHS for why the latter was worthless here. A
    # transposed table is wide and short, so its month row must outnumber the page's numeric
    # rows; a grid whose month column merely shattered is tall, and stays ours.
    if (bare_row_months >= _FIGURE_MIN_BARE_ROW_MONTHS
            and bare_row_months > numeric_rows):
        return CENSUS_FIGURE
    if numeric_rows >= _GRID_MIN_ROWS:
        return CENSUS_LOSS if frag_led else CENSUS_NO_MONTH
    return CENSUS_NONDATA


def _census_selftest():
    """Prove every census reason is reachable. Returns the set of reasons produced."""
    cases = [
        (13, 0, 0, 0.00, 0),       # transposed chart table
        (0,  0, 0, 0.55, 0),       # rasterized table
        (0,  13, 0, 0.00, 0),      # grid-shaped, nothing recovered  -> ours
        (0,  0, 13, 0.00, 0),      # numeric grid, rows lead with a value: source omitted it
        (0,  0, 13, 0.00, 13),     # same but rows lead with letter fragments -> OURS
        (0,  0, 0, 0.00, 0, 0.90), # text layer destroyed -> OURS
        (0,  0, 0, 0.00, 0),       # nothing
    ]
    got = {_census_classify(*c) for c in cases}
    want = {CENSUS_FIGURE, CENSUS_RASTER, CENSUS_LOSS, CENSUS_NO_MONTH, CENSUS_NONDATA}
    assert got == want, f"census categories unreachable: {want - got}"
    assert _census_classify(0, 0, 13, 0.00, 13) == CENSUS_LOSS, \
        "a shattered month column must be charged to US, not reported as absent from the source"
    assert _census_classify(0, 0, 13, 0.00, 0) == CENSUS_NO_MONTH
    assert _census_classify(0, 0, 0, 0.00, 0, 0.90) == CENSUS_LOSS, \
        "a page shattered past all structure must not read as having no data on it"
    # A yearless month row is a figure, not our loss ...
    assert _census_classify(0, 0, 4, 0.00, 4, 0.0, 13) == CENSUS_FIGURE
    # ... but it must never outrank a real month column, however few rows it has.
    assert _census_classify(0, 1, 4, 0.00, 4, 0.0, 13) == CENSUS_LOSS
    # ... nor outrank ink.
    assert _census_classify(0, 0, 4, 0.55, 4, 0.0, 13) == CENSUS_RASTER
    # ... and below the bar it changes nothing.
    assert _census_classify(0, 0, 4, 0.00, 4, 0.0, 7) == CENSUS_LOSS
    #
    # THE DOMINANCE GUARD. Added 2026-11-29 after review found the branch above could
    # overturn the shattered-column invariant asserted earlier in this function. A tall page
    # is a grid however many bare months one of its rows carries, so it stays OURS; only a
    # page whose month row outnumbers its numeric rows is shaped like a transposed table.
    # Without the guard the first of these returns CENSUS_FIGURE, i.e. "not ours", and the
    # worse the font damage the more innocent the verdict.
    assert _census_classify(0, 0, 13, 0.00, 13, 0.0, 13) == CENSUS_LOSS, \
        "a shattered month column must stay ours even when the page prints a 13-month row"
    assert _census_classify(0, 0, 20, 0.00, 20, 0.0, 13) == CENSUS_LOSS
    assert _census_classify(0, 0, 6, 0.00, 4, 0.0, 13) == CENSUS_FIGURE, \
        "the real 2016-05 p.11 shape (bare 13 > numeric 6) must still read as a figure"
    # ... nor outrank a transposed table that scores on REAL periods: the max_row_months
    # branch is tested first and owns that page. Untested until now.
    assert _census_classify(13, 0, 4, 0.00, 4, 0.0, 13) == CENSUS_FIGURE
    # ... nor be reachable above the destroyed-text-layer branch. This pins the UPPER bound
    # of the branch's position, which no assertion previously did: moving it one slot
    # earlier changed 144 input vectors and broke nothing. glyph_frac >= _SHATTERED_MIN
    # cannot occur on this corpus (max 0.1545), so this assertion guards the ordering
    # rather than a live page -- stated so it is not mistaken for a measured case.
    assert _census_classify(0, 0, 4, 0.00, 4, 0.90, 13) == CENSUS_LOSS, \
        "a destroyed text layer must outrank a bare-month row"
    return got


def _census_reason(pg):
    """Why did the recovery path produce no grid on this page? Evidence-gathering only; the
    decision lives in _census_classify so it can be tested without a PDF."""
    rows = [toks for _, toks in _x7_rows(pg)]
    max_row_months = max([sum(1 for x in toks if _period(x)) for toks in rows] or [0])
    period_rows = sum(1 for toks in rows if toks and _period(toks[0]))
    numeric_rows = 0
    for toks in rows:
        if not toks or _period(toks[0]):
            continue
        rest = toks[1:]
        if len(rest) >= 4 and sum(bool(_DATA_TOKEN.match(x)) for x in rest) >= 0.8 * len(rest):
            numeric_rows += 1
    frag_led = 0
    for toks in rows:
        if not toks or _period(toks[0]):
            continue
        rest = toks[1:]
        if len(rest) >= 4 and sum(bool(_DATA_TOKEN.match(x)) for x in rest) >= 0.8 * len(rest):
            # "contains a letter", not "is a single letter". The narrower test was itself a
            # defect: real font damage produces MULTI-character fragments -- 2019-01 pp.8/9/11
            # render "Jan-18" as ['Ja','n','-1'] -- so a page shattering uniformly into
            # two-character prefixes evaded detection and was charged to DSHS as a column the
            # source never printed. Measured against every page that actually reaches the
            # month-column-absent branch (2026-01 pp.27-37): all six lead every data row with a
            # pure integer, so this widening leaves the only real cases untouched.
            if any(c.isalpha() for c in toks[0]):
                frag_led += 1
    alltok = [x for tk in rows for x in tk]
    glyph_frac = (sum(1 for x in alltok if len(x) == 1 and x.isalpha()) / len(alltok)
                  if alltok else 0.0)
    bare_row_months = max([sum(1 for x in toks if _BARE_MONTH_RE.match(x))
                           for toks in rows] or [0])
    return _census_classify(max_row_months, period_rows, numeric_rows,
                            _image_fraction(pg), frag_led, glyph_frac, bare_row_months)



_census_selftest()      # D4: an assertion that never runs is a comment. Run it at import.


def _broken_font_fallback(pg):
    """Recover a Class-Member-Status page whose embedded font defeats pdfplumber's default
    word-boundary detection badly enough that find_tables() finds no usable month-grid table
    at all. PORTED 2026-11-25 from dashboard/code/wa_trueblood.py, where it was added
    2026-09-11; this tree never received it, so Trueblood-Report-2018-11/12.pdf and
    -2019-01.pdf contributed ZERO rows to the paper panel.

    Those three reports' INPATIENT-table pages (WSH/ESH/TOTALS) use a font whose character-
    width metrics are wide enough that the default extract_words() (x_tolerance=3) reads
    nearly every character as its own word -- e.g. "Oct-17" comes back as ['O','ct-1','7'].
    UNGATED: runs on every page whose find_tables() yields no month-grid, not on a fixed list
    of filenames. It was a three-file override until 2026-11-27; the override's justification
    was measured and found false, so the gate was removed rather than widened.

    x_tolerance=7 was confirmed by word-coordinate inspection to re-merge the split tokens on
    the three originally gated vintages (including "Mar-18", which x_tolerance=5 still splits)
    without over-merging genuinely distinct values, stable through x_tolerance=20. That
    measurement covers those three files only; it has not been repeated across all 158.

    An inpatient-table page can carry TWO sub-tables (evaluation then restoration) under one
    title. The rotated "Restoration" side-label cannot be used as the boundary: it sits at the
    vertical CENTRE of its own sub-table, so that sub-table's earliest months print ABOVE it
    and would be folded into the evaluation segment. The layout-independent signal is a PERIOD
    REPEATING -- both sub-tables cover the same month range in the same order, so the row after
    the first table's last month repeats a period already seen. The label is used only to
    confirm that a second segment really is the restoration table. Scanning stops at
    "Data Notes:" so footnote prose mentioning "restoration" cannot be mistaken for it.

    Returns a list of (title, data) tuples, one per grid found on the page, in top-to-bottom
    order. `title` is the header block read from that grid's OWN region of the page, to be
    passed straight to _classify(); the caller refuses any segment whose title does not yield
    a facility and a stage. `data` is row token-lists in the shape _parse_grid expects."""
    rows = _x7_rows(pg)
    # Reconstruct the page's text lines from the SAME x_tolerance=7 words as the grid, rather
    # than from _page_lines() (which uses the default x_tolerance=3). This function exists
    # precisely because default word extraction is broken on these pages, so reading the title
    # with it is self-defeating: on 2019-04 p.8 the default splits the in-table "TABLE 1b. Class
    # Member Status Western State Hospital - Inpatient Competency Services (Inpatient
    # Evaluations)" header into fragments, so no reconstructed line contains the contiguous
    # phrase and the ONLY match left on the page is the dangling Table 1c heading at the foot.
    # The docstring's old claim that the title line is unaffected by the font issue held for the
    # three originally gated vintages and does not hold corpus-wide.
    lines = [(y, " ".join(toks)) for y, toks in rows]

    # Title resolution is PER SEGMENT, not per page: a page can carry two grids under two
    # different titles, and the old code resolved one page-level title and then GUESSED that a
    # second grid must be the restoration half of an evaluation/restoration pair. That guess is
    # wrong on the combined WSH+RTF restoration pages, where the pair is WSH then RTF and both
    # halves are restoration -- 2019-03 p.9 and 2019-09 p.10 each produced two grids that both
    # classified as WSH/restoration/inpatient, which build_panel()'s own pre-dedup assertion
    # correctly rejected. The second table's real title is printed on the page between the two
    # grids ("TABLE 1c. ... Residential Treatment Facilities - Inpatient Competency Services
    # (Restorations)"), so it can be READ rather than guessed, exactly as the main
    # find_tables() path reads per-table title bands from the region above each table.
    #
    # Four rules, each load-bearing; the grid must be located FIRST because rule (1) is
    # expressed relative to it.
    #
    # (1) ABOVE THE GRID. A DSHS page routinely ends with the NEXT table's title as a dangling
    #     heading, so "last match on the page" can name a table that is not here. Real case:
    #     2019-04 p.8 carries the Table 1b grid (WSH, Inpatient EVALUATIONS) and then prints
    #     "TABLE 1c. ... Western State Hospital and Residential Treatment Facilities -
    #     Inpatient Competency Restoration Services" at the foot of the page as the heading for
    #     p.9's table. Taking the last match labelled correct 1b evaluation data as
    #     WSH/RESTORATION. (This page is the one the old three-filename gate cited as a
    #     "WSH+RTF-COMBINED grid whose rows carry an extra numeric token"; that was a
    #     misreading of the same symptom -- the grid is an ordinary 14-token Table 1b, verified
    #     against the rendered page, and only its title was being taken from the wrong table.)
    # (2) LAST qualifying match, not the first: page 7 of several vintages carries a generic
    #     section-intro line ("Class Member Status Data Tables") well above the real per-table
    #     title, with none of the keywords _classify() needs.
    # (3) THE WHOLE HEADER BLOCK from the title down to the grid, not the title line alone.
    #     DSHS prints the title twice (a document heading and an in-table header) and wraps it,
    #     and the wrap can land OUT OF READING ORDER: on 2019-03 p.12 the disambiguating
    #     "(Restorations)1" sits at y=82.21 while the header line it belongs to is at y=83.83,
    #     so "the title line plus the next line" picks up the one copy that lost the keyword and
    #     an ESH RESTORATION table classifies as evaluation. A small upward lookback plus
    #     everything down to the first data row makes no wrap order able to hide a keyword.
    # (4) LAST qualifying match WITHIN THE SEGMENT'S OWN REGION, so grid 2 is named by the title
    #     printed above grid 2, never by grid 1's. The region's lower bound is the previous
    #     grid's last data row, which keeps the search off the earlier table's territory; the
    #     "last match" rule then skips the intervening footnote block (whose prose can mention
    #     another facility) and lands on the real per-table header.
    LOOKBACK = 4.0          # points; re-joins a title wrap emitted out of reading order

    segments_raw = []       # [(first_y, last_y, [toks, ...])]
    current, seen_periods = [], set()
    first_y = last_y = None
    saw_restoration_label = False
    for y, toks in rows:
        if toks and toks[0].lower() == "data" and any("notes" in t.lower() for t in toks[1:2]):
            break
        per = _period(toks[0] if toks else "")
        if per and not _looks_like_data_row(toks):
            per = None                      # a month-led footnote, not a grid row
        if not per:
            if any(re.fullmatch(r'restoration\d*', t, re.I) for t in toks):
                saw_restoration_label = True
            continue
        if per in seen_periods:
            segments_raw.append((first_y, last_y, current))
            current, seen_periods, first_y = [], set(), None
        if first_y is None:
            first_y = y
        last_y = y
        current.append(toks)
        seen_periods.add(per)
    if current:
        segments_raw.append((first_y, last_y, current))

    segments = []
    prev_bottom = 0.0
    for idx, (seg_first_y, seg_last_y, data) in enumerate(segments_raw):
        region = [(y, txt) for y, txt in lines if prev_bottom < y < seg_first_y]
        hits = [y for y, txt in region if re.search(r'class member status', txt, re.I)]
        # The grid's OWN header rows must travel with its data: _parse_grid asks
        # _has_completed_col() whether this table carries a "Court Orders Completed" column,
        # and that reads the non-period rows ABOVE the data. Passing period rows alone made it
        # answer False unconditionally, so every recovered row lost orders_completed -- and
        # because recovered rows are often the LATEST vintage for their month, they then won
        # dedup and nulled correct values (e.g. TOTAL/evaluation/jail 2018-05 completed=345,
        # independently hand-read in verification/handread/ledger.jsonl, became NaN).
        # Bounded at the title so the PREVIOUS table's footnote block cannot leak in: footnote
        # 4 of these reports literally reads "Court Orders Completed is the number of cases
        # completed in the month specified", which would answer the question for the wrong
        # table.
        # Bounded below by the previous segment's last row: without max(), a title sitting
        # above prev_bottom drags that grid's final data row into THIS segment, which emits it
        # under this segment's facility. Different facilities means no duplicate key, so the
        # pre-dedup assert cannot catch it. Measured worst margin across all 12 multi-segment
        # pages: +9.88 pt, about 1.5 row pitches -- real, not hypothetical.
        cut = max((hits[-1] - LOOKBACK) if hits else seg_first_y, prev_bottom)
        header_rows = [toks for y, toks in rows if cut <= y < seg_first_y]
        data = header_rows + data
        if hits:
            title = " ".join(txt for y, txt in region if y >= hits[-1] - LOOKBACK)
        elif idx and segments and saw_restoration_label:
            # No per-table title above this grid. This is the ORIGINAL documented shape
            # (2018-11/12, 2019-01): one title over two sub-tables, evaluation then
            # restoration, where the restoration half is identified only by a rotated
            # side-label. The label cannot be used as the segment BOUNDARY -- it sits at the
            # vertical centre of its own sub-table, so that table's earliest months print above
            # it -- but it is sound as CONFIRMATION that an untitled second grid is the
            # restoration half. Inherit the page's title and append the stage.
            title = segments[0][0] + " Restoration"
        else:
            title = ""
        segments.append((title, data))
        prev_bottom = seg_last_y
    return segments


# Tiers of damage tolerance for the page gate, widest last. THIS GATE DECIDES WHAT THE REST
# OF THE FILE EVER SEES: a page it drops reaches no later stage, the unparsed-page census
# INCLUDED, so a caption the gate cannot read is a silent loss by construction -- the exact
# failure mode the census exists to rule out, reappearing one line above the census.
#
# Tier 2 exists because the font defect that defeats find_tables() also shatters words into
# per-glyph tokens, so an exact-phrase test dropped the very pages the recovery path exists to
# read: 2019-04 p.15 prints "C la ss M e m b e r S ta tu s" and carries TABLE 3c (Totals)
# Inpatient Services (Restorations), 13 month rows. Skipping it left a printed 111 as NaN.
#
# WHAT TIER 2 ACTUALLY IS. Not "a text layer broken enough to split a header mid-word": it
# lowercases and strips ALL whitespace, so it is a case- and whitespace-insensitive substring
# test. It therefore also fires on uppercase section dividers and on ordinary prose. Glyph
# tolerance is a consequence of squashing whitespace, not the definition of the tier.
#
# That breadth is harmless HERE and deliberately left alone -- the extra pages yield no rows,
# because find_tables() plus the month-row requirement reject them downstream, and narrowing
# the test risks losing the p.15 recovery. What the breadth is NOT is evidence about a page's
# contents. ANY CHECK THAT USES THIS GATE AS ITS FRAME inherits those contentless pages:
# build_manifest.py calls _caption_tier for row ATTRIBUTION and must never read gate admission
# as "this page holds data".
#
# The frame for what a human reviews comes from the publisher's own List of Tables instead --
# which NOT every report prints. Counts live in frame.corpus_facts(), never in this comment.
# Because that coverage is short of the full corpus, build_manifest's second frame component
# ("every page the pipeline produced rows from") is the only thing keeping the reports that
# lack a list off a frame drawn from our own output. DO NOT DELETE IT.
#
# Tier 3 is STRICTLY more permissive than tier 2 -- it strips every non-alphanumeric rather
# than whitespace alone, and repairs the broken "ti" ligature that 2024-12+ vintages carry.
# That ordering is what keeps this from being a vacuous check: a page can satisfy tier 3 while
# failing tier 2, so the test can fire. Measured with an INDEPENDENT text engine (pdftotext,
# not pdfplumber, so the oracle is not this extractor's own output): no page tiers 1-2 reject
# carries the caption under tier 3's normalisation. It admits nothing today and is a tripwire
# for a future vintage that prints the caption in a form tiers 1-2 cannot read.
#
# The rejected pages are not unexamined. Every grid-shaped one was identified BY ITS OWN
# CAPTION, and none is a Class Member Status page. Most print data indexed by the month the
# court order was SIGNED, not the month the order packet was COMPLETED -- not our inference,
# the reports say so themselves: these tables "are based on the month that the Court Order was
# signed and will therefore be different from the data shown previously in Tables 2-10, which
# are based on the month the order packet was completed". That cited range IS the family this
# panel reads, and a publisher-authored statement that the two are different constructs is a
# rare oracle that does not depend on our output at all. The census is deliberately NOT
# extended to all 6,095 pages: its categories are defined relative to a page this extractor
# is meant to read, and applying them corpus-wide would manufacture "defects" out of tables
# that are a different construct on purpose.
#
# The shorter probe "classmember" was tried and REJECTED as a gate: "class members" is the
# litigation's own term and runs through every report's narrative, so it fires on ~1,600
# innocent pages. A check that noisy gets switched off within a month. Do not widen to it.
_TARGET_CAPTION = "classmemberstatus"

# Pages admitted ONLY by tier 3, as (report, page). Empty on this corpus; recorded rather than
# silent, because the first entry means a vintage has changed shape and this file's measured
# claims above need re-measuring before its numbers are trusted.
_CAPTION_WIDENED: list[tuple] = []


def _caption_tier(text: str) -> int:
    """0 = not a Class Member Status page; 1 exact, 2 whitespace-squashed, 3 damage-tolerant."""
    if "Class Member Status" in text:
        return 1
    if _TARGET_CAPTION in re.sub(r"\s+", "", text).lower():
        return 2
    if _TARGET_CAPTION in re.sub(r"[^a-z0-9]", "", text.replace("\ufffd", "ti").lower()):
        return 3
    return 0


def _rows_from_segments(segments, name, pgno, sha, url) -> list[dict]:
    """Classify and parse the grids _broken_font_fallback() recovered from one page.

    One implementation, two callers (2026-11-29). parse_report reaches this both when
    find_tables() reads NOTHING usable on the page and when it reads strictly FEWER grids
    than the page prints; the two used to be separate code, and only the first branch had
    the squashed-title retry and the refuse-rather-than-guess rule. A classification rule
    that applies on one route into the same data and not the other is a defect waiting for
    a page to find it.
    """
    out = []
    for title, data in segments:
        # No squashed-title retry here any more: _classify() is whitespace-insensitive, so a
        # title split mid-token ("W estern", "Restorati on") resolves on the first call. The
        # retry this replaced was a ratchet -- see _classify's docstring.
        fac, stage, setting = _classify(title)
        # Refuse rather than guess. An unclassifiable header means the page has a shape this
        # recovery path has not been verified against, and a wrongly attributed grid is far
        # worse than a missing one -- every misattribution defect in this file's history
        # (2018-09..11 WSH/RTF; 2019-04 p.8) shipped real numbers under the wrong label.
        # Recorded, never silent: a page that cannot be read is a reported fact, which is
        # precisely what the old three-filename gate failed to be.
        if fac == "?" or stage == "?":
            _FALLBACK_UNPARSED.append((name, pgno, f"{CENSUS_TITLE}: {title[:90]!r}"))
            continue
        out += _parse_grid(data, fac, stage, setting, name, sha, url)
    return out


def parse_report(path: Path, page_sink: dict | None = None) -> list[dict]:
    """Extract every month-grid row from one report.

    page_sink (2026-11-29), when given, is filled as {pdf_page_number: [row, ...]} recording
    which page each row was read from. It exists so the hand-read work plan can aim a camera
    at the right page WITHOUT re-implementing the routing below.

    That duplication was not hypothetical. verification/handread/build_manifest.py carried its
    own `locate()` which replayed only the find_tables() branch, so every page reached through
    _broken_font_fallback was invisible to it -- and a coverage check built on that replay
    reported 119 declared-but-unread tables across 16 reports, all of them false, because it
    was measuring the weaker reader against the publisher. The sink makes the hand-read frame
    the pipeline's OWN routing by construction, which is the only version of that check that
    cannot drift.

    The sink is write-only and never read here: nothing about the returned rows depends on
    whether it was passed.
    """
    sha = _util.sha12(path)
    url = f"(local) {path.name}"
    rows = []

    def _emit(pgno, new_rows):
        if page_sink is not None and new_rows:
            page_sink.setdefault(pgno, []).extend(new_rows)
        return new_rows
    with pdfplumber.open(path) as pdf:
        for pg in pdf.pages:
            text = pg.extract_text() or ""
            _tier = _caption_tier(text)
            if not _tier:
                continue
            if _tier == 3:
                _CAPTION_WIDENED.append((path.name, pg.page_number))
            lines = _page_lines(pg)
            # Attribute each table using ONLY text that provably belongs to it: the region
            # strictly between the previous table's bottom edge and this table's own top,
            # never another table's territory.
            #
            # This replaces a fixed "-70px above this table" band with a whole-page-text
            # fallback on miss. That fallback was the defect: when a page carries two
            # back-to-back grids, the lower grid's band lands entirely inside the upper
            # grid's FOOTNOTES and contains no "class member status" line, so the old code
            # substituted a page-wide join of EVERY title on the page -- which on WA's
            # combined "Western State Hospital and Residential Treatment Facilities"
            # restoration pages names both facilities, and _classify()'s elif chain resolves
            # "western" before "residential" regardless of which grid is actually being read.
            # Net effect in every panel built before 2026-11-24: WSH/restoration/inpatient for
            # 2018-09/10/11 carried the RTF grid's values in all seven extracted fields, and
            # RTF's own rows for 2018-08..11 were never written at all. (Diagnosed and fixed in
            # this project's dashboard tree on 2026-08-31; this is the port that was missed.)
            #
            # Within the region, search LINE BY LINE for the title and take the LAST match,
            # not the first: a page can carry a generic section-intro line ("...refer to
            # Appendix A", "Class Member Status Data Tables") well above the real per-table
            # title, and for a first-table-on-page the region reaches back over unrelated
            # prior prose that may mention a facility or "jail" in passing.
            tables = sorted(pg.find_tables(), key=lambda ft: ft.bbox[1])
            # UNGATED 2026-11-27. This fallback was previously restricted to the 3 filenames it
            # was first built against, on the stated grounds that gating "costs nothing real".
            # A corpus census disproved that. Measured by instrumenting this path over the full
            # offline build (2026-11-27), separating its two call sites -- they are easy to
            # conflate and this comment did until the split was measured. As the SOURCE OF ROWS
            # for pages find_tables() cannot read, it is reached by 532 pages and reads 158 of
            # them across 24 report vintages. It is ALSO invoked as a comparison oracle on all
            # 826 normal-path pages, to detect grids find_tables() missed; those calls produce
            # no rows. 1,358 invocations per build in total.
            #
            # Of the 158 pages it reads, 140 across 21 vintages were previously dropped in
            # silence. The other 18 (6 each on 2018-11, 2018-12 and 2019-01) are the files the
            # old allowlist admitted and were already being read.
            #
            # The loss was mostly PARTIAL, not total, and the earlier draft of this comment said
            # "eight vintages lost their ENTIRE data section", which is wrong. Re-measured
            # directly against the committed extractor: 2020-03 and 2020-04 yield 0 rows at HEAD
            # against 130 with this path (those two, and only those two, lost everything);
            # 2019-09 yields 26 of 130, 2020-08 13 of 131, 2024-07 26 of 143. Partial loss is
            # the more dangerous shape, because a report that emits SOME rows passes every
            # per-report presence check while still stranding most of its restatements, which
            # is why latest-vintage-wins never saw DSHS's restatements -- e.g. WSH/evaluation/jail
            # 2018-08 shipped 2019-01's 14.3 days / 71% -- not a "first look" (that report
            # labels only its own newest month that way; Aug-18 is its 5th-oldest), but simply
            # the latest vintage the gated extractor could read -- when 2019-09 p.8 prints the
            # matured 10.4 / 94%, an error of 23 percentage points in a SHA-pinned artifact.
            # The same silent drop is what forced the two hand-typed 2022-06 overrides below.
            #
            # The counterexample the old comment cited (2019-04 p.8, "a WSH+RTF-COMBINED grid
            # with an extra numeric token") was a misdiagnosis: that page holds an ordinary
            # Table 1b WSH inpatient-evaluation grid, verified against the rendered page. What
            # went wrong there was title resolution, now fixed in _broken_font_fallback -- see
            # its rules (1) and (3) and _looks_like_data_row.
            usable = any(any(_period((r or [""])[0]) for r in ft.extract() if r)
                         for ft in tables)
            if not usable:
                segments = _broken_font_fallback(pg)
                if not segments:
                    _FALLBACK_UNPARSED.append(
                        (path.name, pg.page_number, _census_reason(pg)))
                rows += _emit(pg.page_number,
                              _rows_from_segments(segments, path.name, pg.page_number,
                                                  sha, url))
                continue
            # A page can reach the NORMAL path -- find_tables() returned at least one usable
            # month-grid -- and still lose a grid, because find_tables() saw only some of what
            # the page prints. That loss was invisible to this census, which until now was
            # appended only when the recovery path ran AND found nothing. Measured: 2 pages,
            # 2019-07 p.9 and 2019-08 p.10, where the page prints a WSH restoration grid above
            # an RTF one and only the RTF grid is detected, dropping 13 WSH rows each. Later
            # vintages re-report those months so no panel row is lost today, but a census whose
            # stated purpose is that an unread page "must be a RECORDED fact, not an absence"
            # cannot be silent about them. Compared against the recovery path on the same page,
            # which reads both.
            _ngrid = sum(1 for ft in tables
                         if any(_period((r or [""])[0]) for r in ft.extract() if r))
            _segs = _broken_font_fallback(pg)
            if len(_segs) > _ngrid:
                # RECOVER, not merely record. This branch used to announce the partial
                # loss and then read only what find_tables() had seen, so a page printing two
                # grids contributed one. The recovery path reads both; on the pages that reach
                # here it agrees with the normal path on EVERY shared value and supplies the
                # grid that was being dropped. Both are the combined "Western State Hospital
                # and Residential Treatment Facilities" restoration page, which the
                # publisher's List of Tables declares as ONE table -- see
                # verification/handread/coverage.declared_classes.
                #
                # ADDITIVE PER PAGE, NOT AT PANEL LEVEL. latest-vintage-wins re-attributes two
                # rows that already existed, because the newly readable grids outrank the
                # vintage that had been supplying them. No measured value moves, but `report`,
                # `source_url` and `source_sha` do, and all three are inside the frame
                # _gate_core.dfhash covers -- so derived_hash changes while every number in it
                # stays the same. Expected, not a defect.
                #
                # The census entry stays: find_tables alone was still not enough here.
                _FALLBACK_UNPARSED.append((path.name, pg.page_number, CENSUS_PARTIAL))
                rows += _emit(pg.page_number,
                              _rows_from_segments(_segs, path.name, pg.page_number,
                                                  sha, url))
                continue
            prev_bottom = 0.0
            prev_classification = None
            for ft in tables:
                data = ft.extract()
                if not any(_period((r or [""])[0]) for r in data if r):
                    continue                                  # not a month-grid table
                ttop = ft.bbox[1]
                region = [(y, txt) for y, txt in lines if prev_bottom <= y <= (ttop + 6)]
                title_idx = next((i for i, (y, txt) in reversed(list(enumerate(region)))
                                  if re.search(r'class member status', txt, re.I)), None)
                # title + the next line, to catch a wrapped "(Restorations)" subtitle
                band = (" ".join(txt for _, txt in region[title_idx:title_idx + 2])
                        if title_idx is not None else "")
                # Some tightly-packed grids absorb their own title AS a leading row, and
                # pdfplumber then puts the table's bbox top ABOVE that title -- so the title
                # sits a few points INSIDE the table and the region window above it cannot
                # reach it however it is tuned (real cases: 2019-09 p.10 t1, title at y=392.4
                # vs bbox top 384.9; 2019-05 p.9 t1; 2019-06 p.9 t1 -- each missed by 1-2pt).
                # Scan the table's own leading rows up to the first month row. This is the
                # table's OWN extracted content, so it cannot cross-contaminate; checking
                # only data[0][0] is not enough because the first row is often blank and the
                # title lands in data[1][0].
                own_title = ""
                for r in data[:4]:
                    if not r:
                        continue
                    if _period((r or [""])[0]):
                        break                                 # reached the month grid
                    if re.search(r'class member status', r[0] or "", re.I):
                        own_title = r[0]
                        break
                # OWN TITLE OUTRANKS THE BAND (reordered 2026-11-25). The band is page text
                # ABOVE the table, so it can legitimately hold a section heading that spans two
                # facilities -- WA's combined "Western State Hospital and Residential Treatment
                # Facilities" restoration pages are exactly that -- and _classify() then resolves
                # it by keyword priority rather than by which grid is being read. The own title
                # is INSIDE the table, so it cannot be contaminated by a neighbour.
                #
                # Found by a corpus-wide own-title audit: Trueblood-Report-2019-07.pdf p.9 and
                # -2019-08.pdf p.10 each expose ONE grid whose own title says Residential
                # Treatment Facilities, under a combined band; band-first labelled both WSH. This
                # is the variant NO other guard can see -- the real WSH grid is not detected on
                # those pages, so there is no duplicate key for the pre-dedup assert to catch and
                # no second row for additivity to contradict. Measured effect of the reorder
                # across all 833 month-grid tables: exactly these 2 tables change class, both
                # from wrong to right; the other 726 own-titled tables already agreed, and the
                # 105 with no own title are untouched.
                if own_title:
                    header = own_title
                elif band:
                    header = band
                elif prev_classification is not None:
                    header = None                             # signal: inherit, below
                else:
                    header = " ".join(txt for _, txt in region)   # nothing to go on -> "?"
                fac, stage, setting = (_classify(header) if header is not None
                                       else prev_classification)
                prev_classification = (fac, stage, setting)
                rows += _emit(pg.page_number,
                              _parse_grid(data, fac, stage, setting, path.name, sha, url))
                prev_bottom = ft.bbox[3]
    return rows

def build_panel(periods: list[tuple[int, int]], offline: bool = False) -> pd.DataFrame:
    """Build the panel from monthly reports.

    offline=True uses ONLY the PDFs already in data/raw/ and never touches the network.
    The verify gate must always pass offline=True: its job is to re-execute against the
    SHA-pinned raw inputs recorded in canonical.json, and a gate that fetches is neither
    deterministic nor reproducible — a few months (e.g. 2022-12, 2023-03) were never
    published, so every online build retried them and, worse, a later backfill by the
    publisher would silently change a panel we claim is content-addressed.
    """
    # Reset the unparsed-page census so it describes THIS build and nothing else. The list is
    # module-level (parse_report appends to it per page), so without this any earlier
    # parse_report call in the same process -- a test, a probe, a second build -- leaves
    # entries behind and inflates whatever gate reads it.
    _FALLBACK_UNPARSED.clear()
    _CONSTANT_MEAN_REJECTED.clear()
    _CAPTION_WIDENED.clear()
    allrows = []
    for (y, m) in periods:
        if offline:
            p = C.RAW / "wa" / f"Trueblood-Report-{y:04d}-{m:02d}.pdf"
            p = p if p.exists() else None
        else:
            p = download_report(y, m)
        if not p:
            print(f"  [miss] {y}-{m:02d}"); continue
        rr = parse_report(p)
        # A single report must never emit two rows for the same series-month. When it does,
        # one of its tables has been misattributed -- which is exactly how RTF restoration
        # data shipped under facility="WSH" for 2018-09/10/11 while WSH's own values for
        # those months went missing entirely. Assert here, PRE-dedup: once drop_duplicates
        # has run, the evidence is gone, which is why checks.py's own duplicate assert (it
        # runs on the already-deduped frame) could never fail and never caught this.
        d1 = pd.DataFrame(rr)
        if not d1.empty:
            dup = d1[d1.duplicated(KEY_COLS, keep=False)]
            if not dup.empty:
                raise AssertionError(
                    f"{p.name}: {d1.duplicated(KEY_COLS).sum()} duplicate "
                    f"(facility,stage,setting,period) key(s) within ONE report -- a table was "
                    f"misattributed. Offending rows:\n"
                    f"{dup[KEY_COLS + ['orders_signed', 'orders_completed']].to_string(index=False)}")
        print(f"  [ok]   {y}-{m:02d}: {len(rr)} rows from {p.name}")
        allrows += rr
    # Report the census. Printing is not gating -- see the module-scope note -- but an
    # absence that is announced on every build is categorically different from one that is
    # not, and this is what makes the next step (a gate) checkable rather than speculative.
    if True:
        import collections as _c
        _by = _c.Counter(r.split(":")[0] for _, _, r in _FALLBACK_UNPARSED)
        # WORDING FIXED 2026-11-29. This line said "page(s) yielded no grid" and printed
        # DEFECT for every CENSUS_PARTIAL entry. That became false the moment the partial
        # branch started RECOVERING those pages: 2019-07 p.9 and 2019-08 p.10 are in this
        # census and yield 24 and 25 rows. A CENSUS_PARTIAL entry records that find_tables
        # alone was not enough on the page, which is worth keeping -- it is how a future
        # vintage that breaks the normal reader announces itself -- but it is not a page we
        # failed to read, and a gate written against "census entry => unread page" would
        # inherit two false positives from it. So the two are now counted and named apart.
        _recovered = sum(1 for _, _, r in _FALLBACK_UNPARSED
                         if r.startswith(CENSUS_PARTIAL))
        print(f"  [census] {len(_FALLBACK_UNPARSED)} page(s) the normal reader did not fully "
              f"read: " + (", ".join(f"{k}={v}" for k, v in sorted(_by.items())) or "none")
              + (f"  ({_recovered} of them recovered in full by the fallback)"
                 if _recovered else ""))
        for _rep, _pg, _why in _FALLBACK_UNPARSED:
            if _why.startswith((CENSUS_LOSS, CENSUS_TITLE)):
                print(f"  [census] DEFECT {_rep} p.{_pg}: {_why}")
            elif _why.startswith(CENSUS_PARTIAL):
                print(f"  [census] RECOVERED {_rep} p.{_pg}: {_why} "
                      f"(read by the fallback; no data lost)")
    for _rep, _pgno in _CAPTION_WIDENED:
        print(f"  [caption] {_rep} p.{_pgno}: admitted only by the damage-tolerant caption "
              f"match -- tiers 1-2 could not read the heading. The measured claims in "
              f"_caption_tier's note were made on a corpus where this list was EMPTY; "
              f"re-measure before trusting this report's rows.")
    for _rep, _f, _st, _sg, _v, _n in _CONSTANT_MEAN_REJECTED:
        print(f"  [mean-reject] {_rep} {_f}/{_st}/{_sg}: avg_days constant at {_v} "
              f"down {_n} month rows -- not a measurement; cell(s) recorded as NaN")
    df = pd.DataFrame(allrows)
    if df.empty: return df
    # dedup overlapping 13-mo windows: keep the value from the LATEST report (most mature)
    # kind="stable" is deliberate: pandas' default quicksort is NOT stable, so if two rows
    # ever tie on rep_ym the survivor would be an implementation detail of numpy's introsort
    # -- a silent reproducibility hazard for a panel published as content-addressed. The
    # pre-dedup assert above means same-vintage ties cannot reach this line today; this keeps
    # the outcome defined rather than merely lucky.
    df["rep_ym"] = df["report"].str.extract(r'(\d{4}-\d{2})')
    df = (df.sort_values("rep_ym", kind="stable")
            .drop_duplicates(KEY_COLS, keep="last")
            .drop(columns="rep_ym"))
    # Drop zero-activity months AFTER dedup, not at parse time. _parse_grid() deliberately
    # emits them (see its comment) so that a DSHS restatement down to zero can win the
    # latest-vintage-wins comparison and evict the earlier non-zero value. Dropping them
    # earlier made that impossible: the correction never entered the frame, so the stale
    # value was never compared against anything and survived indefinitely. A row with no
    # average AND no median carries no timeliness measurement, which is what this panel is
    # for, so it still does not belong in the output -- it just has to arrive first.
    #
    # DECLARE the drop (2026-11-29). Printing is not gating, but the rule the page census
    # follows applies here too: an absence announced on every build is categorically
    # different from one that is not. 22 of these 25 rows are the zero-activity marker rows
    # _parse_grid documents -- orders_signed 0 and every other field NaN, a month in which
    # DSHS printed "n/a" across the board -- and only 3 carry a non-zero orders_signed count,
    # 8 orders in total. (An earlier draft of this comment said "most carry an orders_signed
    # count", which measurement contradicts and which the print below already reported
    # correctly.) So a hole in a published series is a deliberate consequence of
    # what this panel measures, and a reader is entitled to learn that from the build log
    # instead of re-deriving it from the PDFs. Found 2026-11-29, when a publisher-framed
    # coverage check surfaced interior OCRP gaps and one WSH/evaluation/inpatient gap that
    # looked like reader defects and were not: every covering report does extract those
    # rows; they are removed here, and until now, in silence.
    #
    # Reported over the FIRST_PERIOD window only, so the counts describe the panel that
    # ships rather than the pre-floor frame. The drop itself is unchanged.
    _notime = (df["avg_days_to_completion"].isna()
               & df["median_days_to_completion"].isna())
    _nt = df[_notime & (df["period"] >= FIRST_PERIOD)]
    if len(_nt):
        _signed = int((_nt["orders_signed"].fillna(0) > 0).sum())
        print(f"  [no-timeliness] {len(_nt)} row(s) in the panel window dropped: no average "
              f"AND no median days-to-completion, so no timeliness measurement to panel. "
              f"{_signed} of them report a non-zero orders_signed count.")
        for _k, _g in _nt.groupby(["facility", "stage", "setting"]):
            print(f"  [no-timeliness]   {'/'.join(_k)}: {len(_g)} month(s), "
                  f"{_g['period'].min()}..{_g['period'].max()}")
    df = df[~_notime]
    # Floor the panel at FIRST_PERIOD (2026-11-25). Until _broken_font_fallback was ported into
    # this tree, the three earliest vintages (2018-11/12, 2019-01) contributed nothing and the
    # data window began 2018-01 purely as an artifact of what the extractor could parse. With
    # the fallback they parse, and the 2018-11 vintage's own 13-month lookback reaches back to
    # 2017-10 -- so the window would otherwise silently extend by three months because a parser
    # improved, which is not a defensible way to choose a study period.
    #
    # 2018-01 is kept as the declared window for a substantive reason, not just continuity: a
    # month's figures mature across report vintages, and this manuscript's own Data section
    # states values are stable only "from the second report onward". Measured over the eight
    # earliest vintages, 2017-10 is covered by exactly ONE report, 2017-11 by two and 2017-12
    # by three, against 4 for 2018-01 and 8+ for every later month. 2017-10 is therefore a
    # pure first-look value that never matures -- precisely the kind DSHS labels subject to
    # change. Excluding the quarter keeps every analysed month past first look.
    df = df[df["period"] >= FIRST_PERIOD]
    df = df.sort_values(["facility", "stage", "setting", "period"])
    return df

def _months(start, end):
    return [(y, m) for y in range(start[0], end[0] + 1) for m in range(1, 13) if start <= (y, m) <= end]

def canonical_months():
    """FROZEN paper build axis -- report vintages 2018-11 .. 2026-10, yielding DATA periods
    2018-01 .. ~2026-09. A report carries the prior ~13 months, so the vintage range and the
    data range differ BY DESIGN; do not confuse them.

    CLOSED range on purpose, and it does a different job from build_panel's offline flag.
    offline=True pins HOW inputs are resolved (pinned files only, never the network); the
    closed range pins WHICH months are in the panel. With an open-ended axis the panel would
    silently grow the moment a new PDF landed in data/raw/, even offline. Both are needed for
    the gate to mean anything.

    THE COMMITTED PARQUET IS CURRENTLY STALE, and verify.py's re-execution step is EXPECTED
    to be red against this file until the panel is regenerated under sign-off. A green
    re-execution gate today would mean the 2026-11-27/29 extractor fixes had not been made.
    Do not "fix" it by regenerating without sign-off.

    Row counts, hashes and per-build cell diffs are NOT restated here. They were, in version
    blocks that went stale twice -- once because a commit regenerated the panel while editing
    this very docstring, and once because the figures quoted (39 cells / 137 citations) were
    superseded by a later fix. A number copied into prose has no way to notice. The build
    prints the current ones; CHANGELOG.md itemises them per version.
    """
    return _months((2018, 11), (2026, 10))

def current_months():
    """LIVING staging axis — the SAME code path, open-ended past the last published report.

    NOT gated, and not what the paper or the dashboard read: both now consume the frozen,
    gated panel above. This exists to stage the NEXT refresh — when a new monitor report
    lands, build with `--current` to inspect it, then advance `canonical_months()` to a new
    closed range and re-gate. Open-ended, so it will attempt network fetches for months that
    do not exist yet."""
    return _months((2018, 11), (2027, 6))

if __name__ == "__main__":
    import sys
    current = "--current" in sys.argv                      # `python wa_trueblood.py --current` -> living panel
    months = current_months() if current else canonical_months()
    out = C.DERIVED / ("wa_trueblood_panel_current.parquet" if current else "wa_trueblood_panel.parquet")
    print(f"Building WA {'CURRENT (living)' if current else 'CANONICAL (frozen)'} panel "
          f"from up to {len(months)} monthly reports -> {out.name}...")
    # The CANONICAL (frozen) panel rebuilds OFFLINE by default, exactly as the verify gate does.
    # Ported from src/wa_trueblood.py (M-8): this file previously defaulted to offline=False, so
    # the documented manual rebuild in THIS tree could fetch a report the gate never sees — the
    # dev-tree fix (2026-07-27) was never ported here. `--current` legitimately needs the network.
    df = build_panel(months, offline=not current)
    if df.empty:
        print("NO ROWS — parser needs adjustment"); sys.exit(1)
    df.to_parquet(out, index=False)
    print(f"\nsaved {out}  ({len(df)} rows, {df.period.min()}..{df.period.max()})")
    print("facility x stage coverage:")
    print(df.groupby(["facility", "stage", "setting"])["period"].agg(["count", "min", "max"]).to_string())
