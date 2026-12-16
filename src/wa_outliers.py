"""WA Trueblood outlier / delay-reason extractor.

Builds two WA-specific series OFFLINE from the court-monitor PDFs in `data/raw/wa/`, on the
same contract as `wa_trueblood.build_panel`:
    build("outliers")  -> data/derived/wa_outliers.parquet       (threshold-censored outlier spans)
    build("delay")     -> data/derived/wa_delay_reasons.parquet  (DSHS admission-delay reason codes)

Each row is parsed directly from the source report tables and validated against `checks.py`'s
value anchors. The extractor VALIDATES rather than trusts: an implausible or incomplete value
is recorded in a rejection list, not silently dropped — see `_num()` and the `rejected` lists
below.

Both tables scan `data/raw/wa/` directly. This used to be a silent trap — these two tables were
NOT protected by any freeze, so a stray extra PDF in `data/raw/wa/` would change their row counts
and hashes without any gate catching it, even though downstream analysis reads both tables for
mechanism/robustness numbers the paper quotes. The risk was concrete: `data/raw/wa/` was extended
from 91 to 95 files to pull in newer Trueblood reports for a DIFFERENT purpose (extending the main
WA panel), and nothing below would have stopped these two tables from silently drifting the
next time someone ran `build()` for an unrelated reason.

Fixed with this module's OWN explicit frozen window, `FROZEN_REPORT_VINTAGE_END`, below —
deliberately NOT borrowed from `wa_trueblood.canonical_months()`, even though that function
freezes the main panel the same way, because the two freezes are independent facts: this
module's own committed outputs (`wa_outliers.parquet`/`wa_delay_reasons.parquet`) were last
actually regenerated against report vintages through 2026-06, one revision behind the main
panel's now-extended 2026-10 window. Reusing `wa_trueblood.canonical_months()` here would have
silently re-scoped these two tables to match the newer window too, which is a separate,
deliberate decision (re-deriving every quoted delay-reason/outlier number) that was explicitly
NOT made in this revision. Advance `FROZEN_REPORT_VINTAGE_END` only when actually regenerating
and re-committing these two tables' numbers in the manuscript.
"""
from __future__ import annotations
import re
from pathlib import Path
import pdfplumber, pandas as pd
import config as C
import _util

# See the module docstring above for why this is independent of wa_trueblood.canonical_months().
FROZEN_REPORT_VINTAGE_END = (2026, 6)

# ---- filename -> report (year, month); mature = report month - 2 --------------------
REPORT_RE = re.compile(r'Trueblood-Report-(\d{4})-(\d{2})\.pdf$')

# A single known edge case (a stale table-of-contents heading on Trueblood-Report-2025-02.pdf)
# is left as an explicit override point rather than silently applying the general rule; no
# override is currently needed.
MATURE_OFFSET_EXCEPTIONS: dict[str, str] = {}

def _report_ym(path: Path) -> tuple[int, int] | None:
    m = REPORT_RE.search(path.name)
    if not m: return None
    return int(m.group(1)), int(m.group(2))

def _mature_period(path: Path) -> str | None:
    """Report month minus 2 == the mature month it reports outlier/delay data for."""
    if path.name in MATURE_OFFSET_EXCEPTIONS:
        return MATURE_OFFSET_EXCEPTIONS[path.name]
    ym = _report_ym(path)
    if ym is None: return None
    y, m = ym
    m -= 2
    if m <= 0:
        m += 12; y -= 1
    return f"{y:04d}-{m:02d}"

# ---- service-label normalization (shared by both tables) ----------------------------
# NOTE ON MISDEMEANOR/FELONY SUB-ROWS:
# The earliest report vintages (confirmed: 2018-11, 2018-12, 2019-01) print RESTORATION as
# TWO separate rows — "Inpatient Restorations (Misdemeanor)" and "Inpatient Restorations
# (Felony)" — both real, both belonging to service=restoration_inpatient. Matching only a
# 2-word prefix ("Inpatient Restorations") for BOTH rows collides them onto one service
# key, after which a drop-duplicates step keeps one and silently discards the other — losing
# the larger of the two populations (Felony is 6-11x the Misdemeanor count in all 3 months).
# Fix: don't drop, AGGREGATE — both sub-rows are real and the single per-(month, service) row
# this schema requires is their sum, computed once in _aggregate_service_rows() below, not
# resolved by keeping one arbitrary label match. The map below deliberately still maps both
# full labels to the SAME key; aggregation is what makes that correct instead of lossy.
SERVICE_MAP = {
    "in-jail evaluations": "eval_jail",
    "inpatient evaluations": "eval_inpatient",
    "inpatient restorations": "restoration_inpatient",
    "restorations": "restoration_inpatient",              # bare label, pre-2024 vintage
    "inpatient restorations (misdemeanor)": "restoration_inpatient",
    "inpatient restorations (felony)": "restoration_inpatient",
    "restorations (misdemeanor)": "restoration_inpatient",
    "restorations (felony)": "restoration_inpatient",
}

def _service_key(label: str) -> str | None:
    s = (label or "").strip().lower()
    if s in SERVICE_MAP:
        return SERVICE_MAP[s]
    # Strip a trailing parenthetical (e.g. "(Misdemeanor)"/"(Felony)") and retry, so any
    # future sub-category this source adds is still captured under the right service key
    # instead of silently falling through to "unrecognised label".
    s2 = re.sub(r'\s*\([^)]*\)\s*$', '', s).strip()
    return SERVICE_MAP.get(s2)

# ---- numeric cell parsing ------------------------------------------------------------
NUM_RE = re.compile(r'^-?\d+(\.\d+)?$')

def _num(cell, _rejected: list | None = None, context: str = ""):
    """Parse a numeric cell. Records (not silently drops) anything implausible:
    MAX_PLAUSIBLE_COUNT catches an implausible value at the point of rejection rather than
    several stages later.

    Handles a trailing FOOTNOTE-REFERENCE DIGIT glued onto an otherwise-numeric cell
    (e.g. a superscript endnote marker). Does NOT handle a trailing asterisk — that is a
    DIFFERENT, semantically distinct marker (source-disclaimed value, not an endnote
    reference) and is handled separately by _num_disclaimed() below, deliberately not
    folded into this function. Conflating the two destroys disclaimed values: a disclaimed
    value ('601*') doesn't match NUM_RE, doesn't match the digit-strip retry either (its last
    character is '*', not a digit), and would otherwise silently become None."""
    s = (cell or "").replace(",", "").strip()
    if not NUM_RE.match(s) and len(s) > 1 and s[-1].isdigit() and NUM_RE.match(s[:-1]):
        s = s[:-1]
    if not NUM_RE.match(s):
        return None
    v = float(s)
    MAX_PLAUSIBLE_COUNT = 2000.0
    if v > MAX_PLAUSIBLE_COUNT:
        if _rejected is not None:
            _rejected.append((context, s, v))
        return None
    return v

def _num_disclaimed(cell) -> tuple[float | None, bool]:
    """Parse a cell that may carry a trailing asterisk marking a SOURCE-DISCLAIMED value
    (confirmed against Trueblood-Report-2024-02.pdf: 'Inpatient Restorations','17','41','601*').
    Returns (value, disclaimed). The value is kept, not thrown away — a disclaimed value is
    still the number the source printed; disclaiming it is metadata about confidence, not a
    reason to lose the figure entirely."""
    s = (cell or "").strip()
    disclaimed = s.endswith("*")
    if disclaimed:
        s = s[:-1].strip()
    v = _num(s)
    return v, disclaimed

# ---- reason_key normalization ---------------------------------------------------------
# Collapses whitespace/case/footnote-marker variants of the same reason label to one key.
# Deliberately keeps '/', '&', "'" (the normaliser strips '-' and spaces but keeps those three
# characters — confirmed against the source reports' own reason labels, e.g.
# "jail/outsidefacilitystaffingissues", "clientreleasedfromcustody&can'tbelocated").
_FOOTNOTE_SUFFIX_RE = re.compile(r'\d+$')  # trailing footnote-reference digit, e.g. "...2"
# A leading footnote-reference digit, e.g. a table cell whose text is literally
# "2\nNot Applicable" (superscript footnote marker rendered on its own line above the label
# within the same grid cell — extract_tables() preserves the embedded newline).
# Confirmed on 26 reports spanning 2020-10..2024-11: without this, "2\nnotapplicable" and
# "3\nunknown" surfaced as extra, uncollapsed reason_key values distinct from "notapplicable"/
# "unknown" — real rows for the right category, just not merged into it.
_FOOTNOTE_PREFIX_RE = re.compile(r'^\d+\s+')

def _reason_key(label: str) -> str:
    s = (label or "").strip()
    s = _FOOTNOTE_PREFIX_RE.sub("", s)          # "2\nNot Applicable" -> "Not Applicable"
    s = _FOOTNOTE_SUFFIX_RE.sub("", s)          # "Not Applicable2" -> "Not Applicable"
    s = re.sub(r'[\s\-]', '', s)                # strip hyphens AND all whitespace (incl. embedded \n)
    return s.lower()

# ---- table location: structural, not page-number hardcoded --------------------------
# Report vintages use "Table 1a."/"Table 1c." through late 2024 and "Table 2a."/"Table 2c."
# from report month 2024-12 onward (empirically confirmed against the raw PDFs on disk:
# 2024-09 still "Table 1a.", 2024-12 already "Table 2a."). Detected by heading regex per
# report rather than by date, so this is correct regardless of which vintage is being read.
OUTLIER_HEADING_RE = re.compile(r'Table\s*[12]a\.?\s*(Outlier|utlier)', re.I)
# Every report vintage from ~2020-08 onward carries TWO separate reason-coded tables on adjacent pages,
# both internally captioned "REASONS FOR DELAY IN DATA[BASE]" in their in-table column
# header — confirmed by directly reading Trueblood-Report-2024-06.pdf pp.10-11 and
# Trueblood-Report-2020-08/2025-06.pdf's own Table of Contents:
#   Table [12]b. Summary of EVALUATOR Delay Reasons   <- reasons an EVALUATION wasn't done
#   Table [12]c. Summary of ADMISSION   Delay Reasons  <- reasons an ADMISSION was delayed (the real target)
# Matching the generic in-table phrase would match BOTH tables; since page search stops at
# the first page that yields a structurally-valid row, WHICH of the two tables got parsed
# would vary report-by-report depending on incidental table-extraction quirks -- silently
# mixing two disjoint ~28-value reason vocabularies into one column and producing 55-67
# apparent reason_key values instead of the expected ~28. Anchored
# on the distinctive CAPTION text (present on the data page itself in every vintage checked,
# 2020-08 through 2025-06) instead, which the Table-1b page never contains.
REASON_HEADING_RE = re.compile(r'Admission\s+Delay\s+Reasons', re.I)
_OUTLIER_CASES_RE = re.compile(r'outlier\s*cases', re.I)

# How many pages past a heading match to search for the real data table.
# Confirmed against Trueblood-Report-2019-04.pdf and -2019-08.pdf: the heading and the
# numeric table can land on ADJACENT pages, not necessarily the same one. An exact same-page
# match would silently drop 2 fully-present, fully-readable months (2019-02, 2019-06) as if
# the table didn't exist at all. 2 pages of lookahead is enough
# to cover the confirmed cases with margin; it does not relax the "must find real data"
# requirement below, so it cannot start matching unrelated later tables.
_PAGE_LOOKAHEAD = 2

def _looks_like_outlier_row(row) -> bool:
    return bool(row and row[0] and _service_key(row[0]))

def _looks_like_reason_row(row, min_numeric_cells: int = 3) -> bool:
    """Validity guard for the delay-REASON table, structurally distinct from the outlier
    table's guard. The outlier table's rows are keyed by a closed, known SERVICE vocabulary
    (_service_key matches); the reason table's rows are keyed by an open-ended REASON label
    ('Bed availability', 'Medical clearance needed', ...) that cannot be matched against a
    fixed vocabulary the same way — the whole point of this table is that the reason set is
    large and evolves. Reusing _looks_like_outlier_row's guard here can never be true for a
    reason-labelled row, so _find_table() would return None on every page and build('delay')
    would silently produce an empty (not erroring) result — indistinguishable from "correctly
    nothing to find" without opening the PDFs directly.
    Structural signal used instead: row[0] is a real non-empty label (not blank, not
    purely a header word), and at least `min_numeric_cells` of the remaining cells parse
    as plausible numbers — true for real reason-count rows, false for header rows and
    for legend/definition text accidentally captured as a 1-column pseudo-table.

    A second trap: this guard is ALSO satisfied by the OUTLIER table's own SERVICE rows
    ('In-Jail Evaluations', 'Inpatient Evaluations', 'Restorations') — they too have a label
    plus 3 numeric cells. When both tables sit on the same PDF page (the common case),
    extract_tables() sometimes returns the OUTLIER table first, and this guard would accept it
    as if it were the reason table — silently returning the wrong table's 3 rows instead of
    continuing to search for the real ~28-40-row reason table, and short-circuiting the
    word-position fallback entirely (the caller never falls back once _find_table returns
    something non-None). A row whose label IS a recognised service label can never legitimately
    be a reason row — reason labels and service labels are drawn from disjoint vocabularies by
    construction — so such rows are explicitly rejected here."""
    if not row or not row[0] or not row[0].strip():
        return False
    if _service_key(row[0]) is not None:
        return False   # this is an outlier-table SERVICE row, not a reason row — see docstring
    if re.match(r'^\s*(type|reasons?\s+for\s+delay)', row[0], re.I):
        return False
    # A third trap: also satisfied by rows of the unrelated "TABLE 2. Class Member Status..."
    # monthly trend table, which has a
    # "Mon-YY" row label (e.g. "Jan-24") plus a dozen numeric columns of its own — easily clears
    # min_numeric_cells. Confirmed on Trueblood-Report-2024-06.pdf: that table sits within this
    # heading's own page-lookahead window and was accepted as the reason table, short-circuiting
    # the search before it ever reached the real ~28-row table further down. No genuine DSHS
    # reason label is ever a bare month-year abbreviation, so this reject is safe and narrow.
    if re.match(r'^[A-Za-z]{3}-\d{2}$', row[0].strip()):
        return False
    numeric_cells = sum(1 for c in row[1:] if c and _num(c) is not None)
    return numeric_cells >= min_numeric_cells

def _heading_hit(pat: re.Pattern, text: str) -> bool:
    """Heading gate that survives a glyph-split text layer.

    Several Trueblood vintages render headings with a space inserted between every
    character, so extract_text() returns "A d m issio n D elay R easo ns" and a regex
    carrying \\s+ between words cannot match. Retry on the whitespace-stripped page with
    \\s+ relaxed to \\s*, which matches the spaced and the squashed form alike.

    MEASURED, over the frozen window through 2026-06: this admits exactly one page
    that would otherwise be skipped -- Trueblood-Report-2020-04.pdf p.9, whose admission-delay
    table is also a rotated page. Because the heading never matched, the page was never
    handed to the rotated-table path, so mature period 2020-02 contributed no delay rows
    at all while the series otherwise runs unbroken from 2020-03.
    """
    if pat.search(text):
        return True
    loose = re.compile(pat.pattern.replace(r"\s+", r"\s*"), pat.flags)
    return bool(loose.search(re.sub(r"\s+", "", text)))


def _find_table(pdf, heading_re, row_is_valid) -> list[list[str]] | None:
    """A page whose text matches the heading regex is not necessarily the DATA page — the
    Table of Contents lists every table's heading text too (as a dotted-leader index entry
    pointing at a page number), and a naive first-match stops there instead of continuing to
    the real table (fixed: requires an actually-valid row, per `row_is_valid`, not merely a
    heading-text match). ALSO searches up to `_PAGE_LOOKAHEAD` pages past each heading match
    (the heading and the table are not always on the same page)."""
    pages = pdf.pages
    for i, pg in enumerate(pages):
        t = pg.extract_text() or ""
        if not _heading_hit(heading_re, t):
            continue
        for j in range(i, min(i + 1 + _PAGE_LOOKAHEAD, len(pages))):
            for tab in pages[j].extract_tables():
                if any(row_is_valid(row) for row in tab):
                    return tab
    return None

# ---- word-position fallback for borderless/pre-2024 report vintages -----------------
# Pre-2020 reports render text with an inter-character space inserted between EVERY
# glyph ("T y p e", "In -Ja il E v a lu a tio n s"), which breaks both extract_text()'s
# heading match at the default tolerance and extract_tables()'s grid detection (there
# is no ruled grid in this vintage; layout is achieved by column position alone).
# Confirmed empirically: pdfplumber's own extract_words(x_tolerance=5)
# correctly re-merges the glyph run into real words/numbers for this font, e.g.
# 'In-Jail','Evaluations','5','21','37' instead of one letter per token at the default
# tolerance. wa_trueblood.py's `_page_lines` uses the same extract_words() primitive
# for its own row reconstruction (a different tolerance, tuned for its own tables) —
# this is the same technique, retuned for this table's specific font.
def _outlier_rows_from_words(pg) -> list[list[str]]:
    """One page's worth of candidate outlier rows via word-position reconstruction.
    Returns raw [label, n, min, max] rows WITHOUT service-collapsing — the caller
    aggregates (see _aggregate_service_rows), so a page containing BOTH a Misdemeanor
    and a Felony restoration row correctly yields two rows here, not one."""
    words = pg.extract_words(x_tolerance=5)
    if not words:
        return []
    rows: dict[int, list] = {}
    for w in words:
        rows.setdefault(round(w["top"] / 4.0), []).append(w)
    table = []
    for key in sorted(rows):
        ws = sorted(rows[key], key=lambda w: w["x0"])
        toks = [w["text"] for w in ws]
        # Try the longest label match first (up to 5 tokens, to cover e.g. "Inpatient
        # Restorations ( Misdemeanor )" tokenising as separate words), then shorter spans.
        label_end = None
        for span in (5, 4, 3, 2, 1):
            if span > len(toks):
                continue
            cand = " ".join(toks[:span])
            if _service_key(cand) is not None:
                label_end = span
                break
        if label_end is None:
            continue
        label = " ".join(toks[:label_end])
        nums = [tk for tk in toks[label_end:] if NUM_RE.match(tk.replace(",", ""))]
        if len(nums) >= 3:
            table.append([label, nums[0], nums[1], nums[2]])
    return table

def _rotated_delay_rows(pg) -> list[list[str]]:
    """Reason-table rows from a page whose text is drawn ROTATED.

    WHY: a handful of report vintages typeset Table 1c rotated 90 degrees. pdfplumber returns
    those words with upright=False, and the ordinary row reconstruction in
    _delay_rows_from_words() -- which clusters on `top` and reads tokens left-to-right -- produces
    character soup for the labels and misses most of the numeric cells. The result was NOT an
    empty table (which would have been obvious) but a nearly-empty one, which looked like a real
    month with almost no coded delays.

    HOW BAD, measured rather than estimated: for report 2021-02 (mature month 2020-12) this cost
    98 of 99 restoration delay rows and all 36 inpatient-evaluation rows. Independently
    corroborated -- wa_outliers.parquet, built from the SEPARATE outlier table on a different
    page, reports exactly 99 and 36 spans for those same two service-months, and those are
    precisely the two that reconcile() had been flagging as "outliers but no delay rows".

    HOW: the rotation is per-word, not per-layout -- the table's own grid is still normal, so a
    row is still a constant `top` and a column is still an x band. Rows are therefore rebuilt the
    same way as the upright path; the only differences are that label glyphs arrive space-separated
    ("B e d a v a ila b ility"), which _reason_key()'s existing whitespace-stripping already
    normalises correctly, and that a multi-digit cell arrives as separate digit tokens sharing one
    row, which are re-joined in x order.

    Returns rows in the same [label, n1, n2, n3] shape the callers expect."""
    words = [w for w in pg.extract_words() if w.get("upright") is False]
    if len(words) < 40:
        return []
    # Cluster words into rows by PROXIMITY, not by rounding a key: a label glyph and the digits
    # on its own row can sit ~2pt apart vertically (e.g. 640.0 vs 638.2), and any fixed rounding
    # will sometimes split them into different buckets -- which silently drops that row, since a
    # row is only kept when all three service cells are present. Row pitch here is ~18.5pt, so a
    # 6pt join tolerance groups a row together without ever merging two.
    _tops = sorted({round(w["top"], 1) for w in words})
    _clusters, _cur = [], [_tops[0]]
    for tp in _tops[1:]:
        if tp - _cur[-1] <= 6.0:
            _cur.append(tp)
        else:
            _clusters.append(_cur); _cur = [tp]
    _clusters.append(_cur)
    _row_of = {tp: i for i, cl in enumerate(_clusters) for tp in cl}
    rows: dict[int, list] = {}
    for w in words:
        rows.setdefault(_row_of[round(w["top"], 1)], []).append(w)

    # Numeric columns: x bands holding digit-only tokens on many rows. Derived from the page, not
    # hardcoded, so a different vintage's column positions still work.
    digit_x = sorted(w["x0"] for w in words if w["text"].strip().isdigit())
    if len(digit_x) < 12:
        return []
    bands, cur = [], [digit_x[0]]
    for x in digit_x[1:]:
        if x - cur[-1] <= 12:
            cur.append(x)
        else:
            bands.append((min(cur), max(cur))); cur = [x]
    bands.append((min(cur), max(cur)))
    bands = [b for b in bands if sum(1 for x in digit_x if b[0] <= x <= b[1]) >= 8]
    if len(bands) < 3:
        return []
    bands = bands[-3:]                       # the three service columns, left to right
    label_cut = bands[0][0] - 5

    out = []
    for key in sorted(rows):
        ws = rows[key]
        label = "".join(w["text"] for w in sorted([w for w in ws if w["x0"] < label_cut],
                                                  key=lambda w: w["x0"]))
        if not label.strip():
            continue
        cells = []
        for lo, hi in bands:
            digits = sorted([w for w in ws if lo - 2 <= w["x0"] <= hi + 2
                             and w["text"].strip().isdigit()], key=lambda w: w["x0"])
            cells.append("".join(w["text"] for w in digits))
        if not all(c for c in cells):
            continue
        out.append([label] + cells)
    return out


def _delay_rows_from_words(pg) -> list[list[str]]:
    """One page's worth of candidate reason-table rows via word-position reconstruction,
    for the pre-2024 borderless vintage. The modern extract_tables() path only covers
    vintages with a ruled grid -- confirmed empirically, 4 of 91 reports. This fallback
    covers the rest, mirroring _outlier_rows_from_words's technique but adapted for an OPEN reason
    vocabulary: rather than matching a closed label set, take the LAST 3 tokens on a row
    that parse as plain numbers as the three service counts, and everything before them
    as the reason label -- confirmed against Trueblood-Report-2019-08.pdf p.6, e.g. row
    'Bed availability 0 19 48' and 'Client released from custody & can't be located 0 0 0'.

    A row with fewer than 3 trailing numeric tokens is not dropped whole, because that would
    silently lose a legible value sitting beside genuinely blank cells -- confirmed directly
    on Trueblood-Report-2020-05.pdf p.10's "Not Applicable2  7" row (words: 'Not', 'Applicable',
    '2' at x0=70.7, '7' at x0=302.3). A naive trailing-numeric-run scan sees two numbers ('2',
    '7') and would reject the row as having only 2 of 3. But '2' is a glued footnote-reference
    digit, not a column value: every ordinary row's three real columns sit at x0 ~302/~414/~525
    on this page (confirmed across 20+ rows below), and '2' sits nowhere near any of them. So
    this builds those three reference x0 positions per page from rows that DO have exactly 3
    trailing numbers, then matches each row's numeric tokens to the nearest reference column
    (keeping only tokens within 20pt of one), leaving any unmatched column blank rather than
    rejecting the row. A row with zero column matches is still dropped."""
    words = pg.extract_words(x_tolerance=5)
    if not words:
        return []
    rows: dict[int, list] = {}
    for w in words:
        rows.setdefault(round(w["top"] / 4.0), []).append(w)
    parsed_rows = []   # (label, [(x0, text), ...] numeric tokens only)
    for key in sorted(rows):
        ws = sorted(rows[key], key=lambda w: w["x0"])
        toks = [(w["x0"], w["text"]) for w in ws]
        if not toks:
            continue
        joined = " ".join(t for _, t in toks)
        if re.match(r'^(REASONS?\s+FOR\s+DELAY|Type\b)', joined, re.I):
            continue   # header/legend row, not a data row
        # find the trailing run of exactly-numeric tokens (not glued digit-strings —
        # this vintage's numbers ARE space-separated per-cell, confirmed above)
        numeric_run_start = len(toks)
        for i in range(len(toks) - 1, -1, -1):
            if NUM_RE.match(toks[i][1].replace(",", "")):
                numeric_run_start = i
            else:
                break
        num_toks = toks[numeric_run_start:]
        label_toks = toks[:numeric_run_start]
        if not num_toks or not label_toks:
            continue
        label = " ".join(t for _, t in label_toks)
        if not label.strip() or re.match(r'^\d+\s*\|\s*P', label):   # page-number furniture
            continue
        # A "Mon-YY" chart/axis date stamp (e.g. "Jan-24") sharing this page with 3 nearby
        # numeric-looking tokens (axis values, an adjacent chart's legend)
        # can satisfy every check above and be accepted as a spurious reason row. Confirmed on
        # 6 reports across 2020-2024; no genuine DSHS reason label is ever a bare month-year
        # abbreviation, so this is a safe, narrowly-targeted reject, not a guess at real content.
        if re.match(r'^[A-Za-z]{3}-\d{2}$', label.strip()):
            continue
        parsed_rows.append((label, num_toks))

    ref_x0 = [sorted(x0 for x0, _ in nt)
              for _, nt in parsed_rows if len(nt) == 3]
    table = []
    if len(ref_x0) >= 3:
        # Column reference = median x0 at each position, across every row that had all 3.
        col_ref = [sorted(c)[len(c) // 2] for c in zip(*ref_x0)]
        for label, num_toks in parsed_rows:
            if len(num_toks) == 3:
                table.append([label] + [t for _, t in num_toks])
                continue
            # Fewer than 3: match each numeric token to its nearest reference column
            # (within 20pt), dropping anything that matches none (a glued footnote digit).
            cells = [None, None, None]
            for x0, t in num_toks:
                i = min(range(3), key=lambda j: abs(x0 - col_ref[j]))
                if abs(x0 - col_ref[i]) <= 20:
                    cells[i] = t
            if any(c is not None for c in cells):
                table.append([label] + [c if c is not None else "" for c in cells])
    else:
        # Too few 3-number rows on this page to build a reliable reference grid -- fall back
        # to the original behaviour (require exactly 3 trailing numbers) rather than guess.
        for label, num_toks in parsed_rows:
            if len(num_toks) >= 3:
                table.append([label] + [t for _, t in num_toks[-3:]])
    return table

_REASON_LABEL_MAX = 80
_REASON_LABEL_MIN_ALPHA = 0.5

def _reason_rows_only(rows: list) -> list:
    """Keep only rows whose label can be a delay REASON; drop anything else.

    The word/rotated reconstruction paths previously accepted any page that yielded >=5
    rows, with no check that the rows were delay reasons at all. Because the search also
    looks up to _PAGE_LOOKAHEAD pages past the heading, a page whose heading matched could
    hand back a completely different table.

    MEASURED: admitting Trueblood-Report-2020-04.pdf p.9 -- which really does
    print SUMMARY OF ADMISSION DELAY REASONS -- makes the lookahead walk onto a neighbouring
    Class Member Status page and return it, fabricating 42 rows keyed on things like
    'mar193080.60.01.00.0n/an/a29411.912.' and on a run-together status-table header. Those
    are not reasons; nothing downstream could tell.

    Two structural tests, because the two kinds of junk differ. The run-together status-table
    HEADER is ~130 characters, so length catches it; a status DATA row is mostly digits and
    punctuation, so the alphabetic fraction catches it. Thresholds are loose on purpose -- the
    longest real reason_key the committed table carries is 40 characters.

    Not a "no digits" rule: real labels carry digits, both from
    footnote markers merged into the cell ("2\nNot Applicable") and from the reason text
    itself ("Client contracted or has been exposed to COVID-19"). A digit-based filter would
    silently drop 33 legitimate rows across five mature periods.

    Deliberately NOT a closed vocabulary -- this table's reason set is expected to grow, and a
    fixed list would reject new reasons silently, which is the failure mode this module
    already documents for _looks_like_outlier_row.
    """
    out = []
    for r in rows:
        if not r:
            continue
        lab = " ".join(str(r[0] or "").split())
        compact = lab.replace(" ", "")
        if not compact:
            continue
        alpha = sum(c.isalpha() for c in compact) / len(compact)
        if len(lab) <= _REASON_LABEL_MAX and alpha >= _REASON_LABEL_MIN_ALPHA:
            out.append(r)
    return out


def _find_reason_table_by_words(pdf) -> list[list[str]] | None:
    """Same TOC-skip and page-lookahead structure as _find_outlier_table_by_words, for the
    delay-reasons table specifically. Anchored on REASON_HEADING_RE (Admission Delay Reasons
    specifically, not the generic in-table phrase) for the same reason as the structured-table
    path — see REASON_HEADING_RE's own comment: the generic phrase also matches the Evaluator
    Delay Reasons table, a different reason vocabulary this table must not mix in."""
    pages = pdf.pages
    for i, pg in enumerate(pages):
        t = pg.extract_text() or ""
        if not _heading_hit(REASON_HEADING_RE, t):
            continue
        for j in range(i, min(i + 1 + _PAGE_LOOKAHEAD, len(pages))):
            pg = pages[j]
            # ROTATED-VINTAGE PATH. Checked BEFORE the upright reconstruction, not
            # as a fallback after it: on a rotated page the upright path does not fail loudly, it
            # SUCCEEDS with a nearly-empty table (19 label rows, almost every cell 0), which
            # passes the >=5 row test below and looks like a real month with no coded delays.
            # A fallback would therefore never have fired. Gated on the page actually being
            # majority-rotated, so the 87 unaffected reports take exactly the path they always
            # did. See _rotated_delay_rows() for the measured cost of not having this.
            _w = pg.extract_words()
            if _w and sum(1 for w in _w if w.get("upright") is False) > len(_w) * 0.5:
                rotated = _reason_rows_only(_rotated_delay_rows(pg))
                if len(rotated) >= 5:
                    return rotated
            table = _reason_rows_only(_delay_rows_from_words(pg))
            # require several valid rows, not just one, before trusting this page — a
            # stray legend line elsewhere could otherwise look like a 1-row "table"
            if len(table) >= 5:
                return table
    return None

def _find_outlier_table_by_words(pdf) -> list[list[str]] | None:
    """Same TOC-vs-data-page handling as _find_table, PLUS the same page-lookahead
    (heading and table can land on different pages in this vintage too)."""
    pages = pdf.pages
    for i, pg in enumerate(pages):
        t = pg.extract_text() or ""
        if not _heading_hit(_OUTLIER_CASES_RE, t):
            # A case-sensitive pattern on "Cases" misses 2019-06 (report
            # Trueblood-Report-2019-08.pdf): that report's heading prints ALL CAPS
            # ("OUTLIER CASES (MATURE) - JUNE 2019"), which a literal "Cases" never matches.
            # Full re.I handles this vintage and cannot regress the title-case vintages a
            # case-sensitive pattern would still match.
            continue
        for j in range(i, min(i + 1 + _PAGE_LOOKAHEAD, len(pages))):
            table = _outlier_rows_from_words(pages[j])
            if table:
                return table
        # this heading-matching page (and its lookahead window) yielded nothing real
        # (almost certainly the Table of Contents entry) — keep scanning
    return None

def _aggregate_service_rows(raw_rows: list[list[str]], path_name: str,
                             rejected: list) -> dict[str, dict]:
    """Collapse raw per-label rows to one row per SERVICE by SUMMING, not by dropping.
    `raw_rows` may contain 2 rows that both key to the same service (the
    Misdemeanor/Felony split) — both are real sub-populations of that service and the
    schema wants one row per (month, service), so the correct combination is:
      n_spans      = sum of the sub-rows' n_spans (total censored population)
      min_days     = min of the sub-rows' min_days (the tightest observed minimum)
      max_days_raw = max of the sub-rows' max_days_raw, WITH each sub-value's disclaimed
                     flag and asterisk parsed via _num_disclaimed
    Returns {service_key: {n_spans, min_days, max_days_raw, max_days_disclaimed}}."""
    buckets: dict[str, list[tuple]] = {}
    for r in raw_rows:
        if not r or not r[0]:
            continue
        svc = _service_key(r[0])
        if svc is None:
            continue
        n_spans = _num(r[1] if len(r) > 1 else None, rejected, f"{path_name}:{svc}:n_spans")
        min_days = _num(r[2] if len(r) > 2 else None, rejected, f"{path_name}:{svc}:min_days")
        max_days_raw, disclaimed = _num_disclaimed(r[3] if len(r) > 3 else None)
        buckets.setdefault(svc, []).append((n_spans, min_days, max_days_raw, disclaimed))

    out: dict[str, dict] = {}
    for svc, subs in buckets.items():
        spans = [s[0] for s in subs if s[0] is not None]
        mins = [s[1] for s in subs if s[1] is not None]
        maxs = [s[2] for s in subs if s[2] is not None]
        out[svc] = dict(
            n_spans=sum(spans) if spans else None,
            min_days=min(mins) if mins else None,
            max_days_raw=max(maxs) if maxs else None,
            max_days_disclaimed=any(s[3] for s in subs),
        )
        if len(subs) > 1:
            print(f"[wa_outliers] {path_name}: {svc} aggregated from {len(subs)} sub-rows "
                  f"(e.g. Misdemeanor/Felony split) — summed n_spans={out[svc]['n_spans']}, "
                  f"not dropped")
    return out

# ---- Table (1|2)a -> wa_outliers rows -------------------------------------------------
# ---- declared gaps: a report that prints the table but yields nothing ------------------
# `rejected` records implausible or incomplete CELLS. It cannot record a report that
# contributed no rows at all, because there is no cell to reject: the report simply adds
# nothing, the mature month is absent from the output, and that absence is indistinguishable
# from a month the publisher never printed. Same silent-absence shape this project has now
# found in three separate places, so it is recorded here rather than left to inference.
#
# The distinction that makes the record worth anything is between "the source never printed
# this table" and "the source printed it and WE could not read it". Only the second is ours.
# Decided by whether the heading appears on a real table page rather than merely in the table
# of contents -- a contents entry matches the heading regex too (see _find_table's docstring),
# so without this guard every report would look as though it printed the table.
#
# MEASURED over the 151 corpus pages whose text matches the heading: the 77 real
# table pages carry ZERO dotted-leader runs; the 74 contents/cross-reference pages carry 27-31.
# Any threshold in 1..27 separates them, so 3 is read off an empirical gap rather than tuned.
#
# The other 18 zero-row reports are NOT genuine source absences, a distinction worth being
# careful about: checking only against REASON_HEADING_RE (the LATE-era caption) proves only
# that the late caption is absent, which is a check whose domain is the regex itself, not the
# source document. Measured against the reports directly instead:
#
#   16 of the 19 (2018-11..2020-03, less 2019-02) print an EARLY-era delay table -- 14 of them
#      under the caption "SUMMARY OF DELAY REASONS", and 2 (2019-07, 2019-09) with no caption
#      that survives into the text layer at all, which is why detection keys on the column
#      header instead (see _DELAY_TABLE_HEADER_RE). This is the era before the publisher split
#      the vocabulary into Table b (evaluator) and Table c (admission). None of it is extracted,
#      and it is NOT a source absence. It is also not one shape but TWO, which matters for
#      whether it can be recovered at all:
#        13 reports (2019-03..2020-03) print a single COMBINED 3-column table, columns
#           "In-Jail Evaluations / Inpatient Evaluations / Restorations" (note: not "Inpatient
#           Restorations"). 2019-08 p.7 is a worked example -- outlier rows 3/25/67, 21/23/89,
#           48/41/205 and delay rows including "Bed availability 0 / 19 / 48". Measured on an
#           independent pdftotext parse: 286 reason rows, so ~858 rows in this table's long
#           shape. Restoration bed-availability share runs 95.8-100% in every one of these
#           months, ABOVE the committed series' mean, so recovering them would not soften the
#           mechanism claim.
#         3 reports (2018-11, 2018-12, 2019-01) print something else again: per-service
#           single-column tables ("...OUTLIER CASES"), one of them captioned "SUMMARY OF DELAY
#           REASONS FOR INPATIENT EVALUATIONS AND RESTORATIONS" -- it LUMPS two of this
#           module's three services into one count. Those cannot be mapped onto the three-service
#           schema without inventing a split, so they are not recoverable as-is at any effort.
#    1 is 2020-04 (mature 2020-02): prints the late caption, rotated text our reconstruction
#      cannot read. Its admission columns are entirely "n/a" on the rendered page, so no VALUE
#      is lost there; what was lost was the record of why the month is missing.
#    2 (2016-05, 2019-02) print no delay table at all and ARE genuine absences. 2019-02 says so
#      in its own words: "The Outlier table that is normally includ[ed]" is absent that month.
#
# Whether to EXTRACT the early combined table is deliberately not decided here. Appending it to
# this series would mix two constructs: the committed series is admission-only, so an early row
# carrying evaluator reasons would silently change what the bed-availability share is a share
# OF. That needs a separate series or a populated definition_era, plus a decision about the
# manuscript's stated delay-reason window. Until then the 16 are DECLARED below, not silent.
#
# Note the matching limitation, stated rather than hidden: a gap can only be declared for a
# caption some regex here recognises. A table printed under a caption none of them matches is
# still invisible, and no check in this file can currently rule that out.
_TOC_DOTS_RE = re.compile(r'\.{5,}')
_TOC_MIN_DOT_RUNS = 3
# Detection signal for "a delay table is printed here that this module does not read".
#
# The obvious choice -- the pre-2020 caption "SUMMARY OF DELAY REASONS" -- was tried FIRST and
# is NOT used, because it has a hole that only showed up when the counts were checked against
# the measurement: it declared 14 of the 16 early reports, not 16. Trueblood-Report-2019-07 p.6
# and 2019-09 p.7 print the delay table with NO caption pdfplumber can read -- only the column
# header and the footnote survive into the text layer. A caption is a TITLE and can simply be
# absent; the table's own COLUMN HEADER cannot be absent while the table is present. So the
# structural signal is used instead of the decorative one.
#
# \s* rather than \s+ throughout, so _heading_hit's squashed retry matches the glyph-split
# vintages (2019-09 renders its own running head as "SEPTEMB ER 2019 MONTHLY REPORT").
#
# MEASURED over the 19 in-window reports that yield no delay rows: this fires on exactly 17 --
# the 16 early-era ones plus 2020-04 -- and correctly does NOT fire on 2016-05 or 2019-02, the
# two genuine source absences. Complete and clean on this corpus, where the caption test was
# neither.
_DELAY_TABLE_HEADER_RE = re.compile(r'REASONS\s*FOR\s*DELAY\s*IN\s*DATA', re.I)


def _heading_on_table_page(pdf, heading_re) -> bool:
    """Is this table's heading printed on a real table page, not just a contents entry?"""
    for pg in pdf.pages:
        t = pg.extract_text() or ""
        if not _heading_hit(heading_re, t):
            continue
        if len(_TOC_DOTS_RE.findall(t)) >= _TOC_MIN_DOT_RUNS:
            continue
        return True
    return False


def _parse_outliers(path: Path, mature: str, sha: str, rejected: list, gaps: list) -> list[dict]:
    with pdfplumber.open(path) as pdf:
        tab = _find_table(pdf, OUTLIER_HEADING_RE, _looks_like_outlier_row)
        if not tab:
            tab = _find_outlier_table_by_words(pdf)   # pre-2024 borderless vintage
        if not tab:
            # Tested while the PDF is still open, so this costs no second open.
            if _heading_on_table_page(pdf, OUTLIER_HEADING_RE):
                gaps.append((path.name, mature, "outlier table printed but not read"))
            return []

    agg = _aggregate_service_rows(tab, path.name, rejected)
    rows = []
    for svc, vals in agg.items():
        rows.append(dict(
            period_mature=mature, service=svc,
            n_spans=vals["n_spans"], min_days=vals["min_days"],
            max_days=vals["max_days_raw"],       # max_days == max_days_raw: the source prints
                                                   # no separate "cleaned" value distinct from
                                                   # the raw printed max
            max_days_raw=vals["max_days_raw"],
            max_days_disclaimed=vals["max_days_disclaimed"],
            period_note=None,          # at most one non-null value across the whole table; its
                                        # location is not structurally determined, so left null
            definition_era=None,       # semantics not resolved from the source; left null
            report=path.name, source_sha=sha,
        ))
    if not rows:
        gaps.append((path.name, mature, "outlier table located but yielded no usable rows"))
    return rows

# ---- Table (1|2)c -> wa_delay_reasons rows (melt: 1 row per reason -> 3 long rows) ----
def _parse_delay_reasons(path: Path, mature: str, sha: str, rejected: list,
                         gaps: list) -> list[dict]:
    from_words = False
    with pdfplumber.open(path) as pdf:
        tab = _find_table(pdf, REASON_HEADING_RE, _looks_like_reason_row)
        if not tab:
            tab = _find_reason_table_by_words(pdf)   # pre-2024 borderless vintage
            from_words = tab is not None
        if not tab:
            # See _heading_on_table_page: separates a table the source never printed (18
            # reports, genuine absences) from one it printed and we could not read (2020-04).
            if _heading_on_table_page(pdf, REASON_HEADING_RE):
                gaps.append((path.name, mature, "delay-reason table printed but not read"))
            elif _heading_on_table_page(pdf, _DELAY_TABLE_HEADER_RE):
                gaps.append((path.name, mature,
                             "early-era combined 'SUMMARY OF DELAY REASONS' table printed; "
                             "this module reads only the later admission-only table"))
            return []
    # The word-fallback path's rows are already pure data rows (its header-row regex skip
    # happens inside _delay_rows_from_words itself) — there is no separate header row to
    # strip here, unlike the extract_tables() path.
    #
    # tab[0] is NOT always the header row. Confirmed on Trueblood-Report-2019-10.pdf:
    # extract_tables() returns a title/caption row first ("SUMMARY OF DELAY REASONS1"), with the
    # real header ("REASONS FOR DELAY IN DATABASE", In-Jail, Inpatient Evaluations, Restorations)
    # at index 1. Assuming index 0 would make col_services = [None, None, None] (from trying
    # to _service_key() the caption row's None cells), so EVERY row would be skipped — the table
    # found correctly but producing zero rows, indistinguishable from "nothing there" without
    # tracing it directly. Handled by searching for the row that actually contains recognised
    # service labels, wherever it sits, rather than assuming a fixed position.
    header = None
    header_idx = -1
    if not from_words:
        for i, row in enumerate(tab):
            if row and len(row) >= 4 and sum(1 for c in row[1:4] if _service_key(c)) >= 2:
                header, header_idx = row, i
                break
    body = tab if from_words else tab[header_idx + 1:]
    # Column order observed on disk: [reason label, In-Jail, Inpatient-Eval, Inpatient-Restoration]
    if header is not None and len(header) >= 4:
        col_services = [_service_key(h) for h in header[1:4]]
    else:
        # positional fallback: the header row's own cells don't always carry recognisable
        # service labels (e.g. when extract_tables() merges the header into the heading
        # text, or there is no header row at all, as on the word-fallback path) — the
        # column ORDER itself is a stable convention across vintages, so falling
        # back to it beats discarding the table.
        col_services = ["eval_jail", "eval_inpatient", "restoration_inpatient"]
    rows = []
    for r in body:
        if not r or not r[0]:
            continue
        reason_raw = r[0].strip()
        if not reason_raw:
            continue
        vals = r[1:1 + len(col_services)]
        if len(vals) < len(col_services):
            rejected.append((f"{path.name}:{reason_raw}", "incomplete row", vals))
            continue
        rkey = _reason_key(reason_raw)
        # A reason row without all 3 counts is normally dropped whole, not zero-filled — a
        # genuinely missing cell (parse/merge defect) is a different thing from a real 0. The
        # one confirmed exception is "Not Applicable": read directly off the source page
        # (Trueblood-Report-2020-05/06.pdf), this row prints a legible count in exactly one
        # service column and leaves the other two genuinely blank (not a parse defect) —
        # e.g. pdfplumber returns ['2\nNot Applicable', '12', '', '']. Rejecting the whole row
        # there silently dropped the populated cell along with the blank ones. Every other
        # reason label keeps the original whole-row rejection, since a missing cell elsewhere
        # has not been individually verified against a source page the way this one has.
        if rkey != "notapplicable" and any(v is None or v.strip() == "" for v in vals):
            rejected.append((f"{path.name}:{reason_raw}", "incomplete row", vals))
            continue
        for svc, cell in zip(col_services, vals):
            if svc is None:
                continue
            if cell is None or cell.strip() == "":
                continue   # notapplicable: a genuinely blank cell for this service, not a 0
            n = _num(cell, rejected, f"{path.name}:{svc}:{rkey}")
            if n is None:
                continue
            rows.append(dict(
                period_mature=mature, service=svc,
                reason_key=rkey, reason_raw=reason_raw, n=n,
                period_note=None,      # at most one non-null value; location not structurally determined
                report=path.name, source_sha=sha,
                reason=reason_raw,     # `reason` retained alongside reason_raw/reason_key: all
                                       # three reason columns are kept rather than collapsed
            ))
    if not rows:
        gaps.append((path.name, mature,
                     "delay-reason table located but yielded no usable rows"))
    return rows

# ---- entry point -----------------------------------------------------------------------
def build(kind: str = "outliers", strict: bool = True) -> pd.DataFrame:
    """Build offline from data/raw/wa/ only — same contract as wa_trueblood.build_panel.

    kind: "outliers" -> wa_outliers.parquet (11 cols; one row per mature month x service)
          "delay"     -> wa_delay_reasons.parquet (9 cols; one row per month x service x reason)
    """
    if kind not in ("outliers", "delay"):
        raise ValueError(f"kind must be 'outliers' or 'delay', got {kind!r}")

    # Filter to this module's own frozen report-vintage window (see module
    # docstring) rather than blindly globbing every PDF physically present in data/raw/wa/.
    def _in_frozen_window(path: Path) -> bool:
        m = REPORT_RE.search(path.name)
        if not m:
            return False
        return (int(m.group(1)), int(m.group(2))) <= FROZEN_REPORT_VINTAGE_END
    paths = sorted(p for p in (C.RAW / "wa").glob("Trueblood-Report-*.pdf") if _in_frozen_window(p))
    rejected: list = []
    gaps: list = []
    all_rows: list[dict] = []

    for path in paths:
        mature = _mature_period(path)
        if mature is None:
            continue
        sha = _util.sha12(path)
        try:
            if kind == "outliers":
                all_rows.extend(_parse_outliers(path, mature, sha, rejected, gaps))
            else:
                all_rows.extend(_parse_delay_reasons(path, mature, sha, rejected, gaps))
        except Exception as e:
            msg = f"[wa_outliers] {path.name}: {kind} parse failed: {e}"
            if strict:
                raise RuntimeError(msg) from e
            print(f"[warn] {msg}")

    if rejected:
        print(f"[wa_outliers] {kind}: {len(rejected)} implausible/incomplete cell(s) rejected "
              f"(not silently dropped) — first 5: {rejected[:5]}")
    for _rep, _mat, _why in gaps:
        print(f"[wa_outliers] {kind}: DECLARED GAP {_rep} (mature {_mat}): {_why} — this month "
              f"is absent from the table for OUR reason, not the publisher's")

    df = pd.DataFrame(all_rows)
    if not df.empty:
        # Cross-REPORT duplicate safety net. Within-report Misdemeanor/Felony-style splits
        # are aggregated at parse time (_aggregate_service_rows), so this should not fire for
        # that reason. Kept as defense-in-depth for a
        # genuinely different report re-stating the same mature month (the situation
        # wa_trueblood.py's own docstring documents for its table) — if this DOES fire,
        # it now indicates something worth looking at again, not an expected occurrence.
        key = ["period_mature", "service"] if kind == "outliers" else \
              ["period_mature", "service", "reason_key"]
        before = len(df)
        df = df.drop_duplicates(subset=key, keep="first")
        if len(df) != before:
            print(f"[wa_outliers] {kind}: dropped {before - len(df)} duplicate {'/'.join(key)} "
                  f"row(s) AFTER per-report aggregation — unexpected post-fix; worth investigating")
    if kind == "outliers" and not df.empty:
        df = df.astype({
            "n_spans": "float64", "min_days": "float64",
            "max_days": "float64", "max_days_raw": "float64",
            "max_days_disclaimed": "bool",
        })
    elif kind == "delay" and not df.empty:
        df = df.astype({"n": "float64"})
    return df


def reconcile() -> int:
    """Cross-check the two WA tables against each other. Expected output shape:

        [warn] reconcile: 4 service-month(s) with outliers but no delay rows (missing extraction,
               not disagreement): eval_jail/2020-04(outliers=12, no delay rows), ...
        [ok]   reconcile: 2a<->2c agree within tolerance (floor 5, 2% of count) on every shared
               service-month

    Called by the dev-tree gate's reconcile step as `chk(wa_outliers.reconcile() == 0, ...)`.
    (The release-scoped gate does not run this step; see verify.py.)

    WHAT THIS CHECKS, AND WHY:
    Both tables ultimately come from the SAME pair of adjacent source-PDF tables per report
    (the outlier-spans table and the admission-delay-reasons table, printed for the same
    service-months) — wa_delay_reasons's rows, summed per (service, period_mature), count the
    same underlying delayed-admission population that wa_outliers.n_spans counts for that
    service-month, just extracted via two different column sets. A real, useful reconciliation
    check therefore asks: for a service-month present in BOTH tables, do the two counts roughly
    agree? -- catching the two extractors silently drifting apart on what should be the same
    underlying rows, exactly the failure class this gate exists to catch.

    JUDGMENT CALLS, made explicit rather than silently baked in:
    - Join key: (service, period_mature) -- both tables carry these two columns with an identical
      service-value domain (confirmed directly: {'eval_inpatient', 'eval_jail',
      'restoration_inpatient'} on both sides), so this is the only sensible join key, not really
      an open choice.
    - "count" on the delay-reasons side = n summed across ALL reason_key values for that
      service-month (the natural total; the "2% of count" tolerance implies one summary number
      per service-month, not a per-reason breakdown).
    - Tolerance base for "2% of count": the LARGER of the two side's counts, so the tolerance is
      never tighter than 2% of whichever side has more rows to potentially disagree over. Not
      independently evidenced; the conservative, defensible reading of an otherwise-unspecified
      "2% of count" against two possibly-different counts.
    - One-sided missingness (present in one table, absent from the other) WARNS, does not FAIL:
      a one-sided coverage gap is "missing extraction, not disagreement", and that framing
      applies equally to either direction, so both are treated the same way.
    - FAILURE (return 1, not just warn) is reserved for a service-month present in BOTH tables
      where the counts disagree by MORE than tolerance -- the direct complement of "one-sided
      absence is not disagreement": a two-sided presence with a real gap between the counts IS a
      disagreement, and is exactly what "2a<->2c agree within tolerance" being printed as an [ok]
      line implies would otherwise print as a problem.
    """
    o = pd.read_parquet(C.DERIVED / "wa_outliers.parquet")
    d = pd.read_parquet(C.DERIVED / "wa_delay_reasons.parquet")
    o_counts = o.groupby(["service", "period_mature"])["n_spans"].sum()
    d_counts = d.groupby(["service", "period_mature"])["n"].sum()
    all_keys = sorted(set(o_counts.index) | set(d_counts.index))

    one_sided_o = []   # outliers present, delay side carries no usable coded signal
    one_sided_d = []   # delay rows present, no outlier rows
    disagree = []      # both present and populated, counts differ by more than tolerance
    for key in all_keys:
        svc, per = key
        has_o, has_d = key in o_counts.index, key in d_counts.index
        oc = float(o_counts[key]) if has_o else 0.0
        dc = float(d_counts[key]) if has_d else 0.0
        # "no delay rows" means the delay side carries NO USABLE SIGNAL, not strict row absence.
        # eval_jail/2020-04, for example, HAS delay rows -- 18 of them, every one n=0.0 -- so an
        # all-zero delay side must count as "no delay rows" too. The threshold reuses the one
        # numeric constant already in play (2% of count): a delay side contributing <=2% of the
        # outlier count carries no usable signal for that service-month.
        #
        # Within the coded-coverage window the excused set is four service-months (eval_jail/
        # 2020-04 through 2020-07); the remaining warns are all <=2020-03, outside that window.
        # Two distinct phenomena land in this same bucket, neither a disagreement about counts:
        #   (a) Rotated Table 1c -- its numeric cells did not survive text extraction before the
        #       rotated-row extractor (_rotated_delay_rows) existed; 2021-02 now extracts cleanly.
        #   (b) Real DSHS zeros -- extraction works fine and the source genuinely reports no coded
        #       delay reasons for that service. 2020-06 and 2020-07 have zero rotated words;
        #       2020-07's Table 1c extracts cleanly as "Bed availability 0 2 4 / Unknown 0 11 68",
        #       i.e. the In-Jail Evaluations column is a true 0 for every reason.
        if has_o and oc > 0 and dc <= 0.02 * oc:
            one_sided_o.append((svc, per, oc))
        elif has_d and not has_o:
            one_sided_d.append((svc, per, dc))
        elif has_o and has_d:
            tol = max(5.0, 0.02 * max(oc, dc))
            if abs(oc - dc) > tol:
                disagree.append((svc, per, oc, dc))

    if one_sided_o:
        detail = ", ".join(f"{s}/{p}(outliers={int(c)}, no delay rows)" for s, p, c in one_sided_o)
        print(f"[warn] reconcile: {len(one_sided_o)} service-month(s) with outliers but no delay "
              f"rows (missing extraction, not disagreement): {detail}")
    if one_sided_d:
        detail = ", ".join(f"{s}/{p}(delay n={int(c)}, no outlier rows)" for s, p, c in one_sided_d)
        print(f"[warn] reconcile: {len(one_sided_d)} service-month(s) with delay rows but no "
              f"outliers (missing extraction, not disagreement): {detail}")
    if disagree:
        detail = ", ".join(f"{s}/{p}(outliers={o:.0f}, delay={d:.0f})" for s, p, o, d in disagree)
        print(f"[FAIL] reconcile: {len(disagree)} service-month(s) where 2a/2c disagree beyond "
              f"tolerance (floor 5, 2% of count): {detail}")
        return 1
    print("[ok]   reconcile: 2a<->2c agree within tolerance (floor 5, 2% of count) on every "
          "shared service-month")
    return 0


if __name__ == "__main__":
    import sys
    kind = sys.argv[1] if len(sys.argv) > 1 else "outliers"
    out = build(kind, strict=False)
    print(f"{kind}: {len(out)} rows x {len(out.columns)} cols")
    print(list(out.columns))
