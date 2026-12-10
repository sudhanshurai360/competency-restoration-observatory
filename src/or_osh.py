"""OR extractor — Oregon State Hospital aid-and-assist (IST) waitlist, from the Mink-Bowman
court-monitor / neutral-expert (Pinals) reports.

Oregon = the 2nd clean FEDERAL 7-day-decree state (Disability Rights Oregon v. Mink,
3:02-cv-00339 D.Or.): OSH must admit aid-and-assist defendants within 7 DAYS. Directly
comparable to WA (decree-vs-decree, same admit-time logic). June-2025 contempt = $500/
class-member/day; Dr. Debra Pinals = neutral expert -> court monitor.

WHAT IS EXTRACTABLE (all PROSE/TABLE text — no chart-OCR needed):
  FLOW (monthly, decree-relevant):
    admits           = A&A patients admitted that month
    avg_wait_days    = avg days-to-admission for those ADMITTED that month
    pct_within_7day  = % of that month's admissions admitted within the 7-day decree
    orders_received  = new A&A restoration orders received that month (demand, Table 4)
  STOCK (as-of-1st-of-month snapshot, cross-validated across 4+ reports — Table 1 / Table 3):
    waitlist_stock          = # A&A on OSH admission list with signed order
    waitlist_stock_avg_days = avg days those people have currently been waiting
    census_aa / census_total= OSH census (A&A / all) bed occupancy
  Plus prose end-of-month waitlist_count (the original anchor metric; kept intact).
  ENFORCEMENT: contempt_fines_accrued_musd = cumulative fines accrued to date, in $millions
    (two source phrasings so far: "fines have accrued to approximately $X million", and
    "fines calculations total $X,XXX,XXX as of their Nth fines report" -- NOT extracted:
    a report-specific INCREMENTAL sub-period fines figure, see v2.1.0 note at its own pattern).
  THIRD READING (v2.1.0): waitlist_eom_avg_days / waitlist_eom_count -- a stock-style reading
    narrated for the LAST day of a month (distinct from Table 1's 1st-of-month convention and
    from the FLOW measure), kept under its own metric names rather than overwriting either.

FLOW vs STOCK is kept STRICTLY separate: avg_wait_days (flow, for the admitted cohort) is
NOT the same as waitlist_stock_avg_days (snapshot wait of those still waiting). Likewise
waitlist_count (prose, END-of-month, e.g. Aug-2025=34) differs from waitlist_stock (Table-1
1st-of-month snapshot, e.g. 8/1/25=33) — both are honest, different timepoints. And
waitlist_eom_avg_days/waitlist_eom_count (v2.1.0, last-day-of-month) are a THIRD, separate
reading from either -- three distinct timepoints/constructs, three distinct metric names,
never merged into one another.

NOTE: PLD-*.pdf are compliance ACTION PLANS (benchmark target dates, no measured wait data)
-> skipped. Long-trend "Figure" dashboards are chart IMAGES, but every number we use here
is also present as TEXT in Tables 1/3/4 + the narrative, so nothing is lost to OCR.

Files: data/raw/or/*.pdf (oregon.gov/oha/OSH/reports/). Decree threshold = 7 days.

============================ BUILD STATUS NOTE ============================
This note used to hardcode exact row counts and date ranges for every metric, and every single
one had gone stale as more reports were added — the "comment cites a computed number nothing
re-checks" failure mode. DO NOT re-add specific counts/date-ranges/point-values here. For the
CURRENT extraction coverage, run
`python or_osh.py` and read its own printed "SERIES COVERAGE" section, or query
`or_osh.parquet` directly — that is the canonical, always-current source, never this docstring.

SOURCES: parsed from whatever `data/raw/or/*.pdf` currently holds — a mix of dated
Court-Monitor reports and ordinal Neutral-Expert (Pinals) reports; `PLD-*.pdf` files are
skipped (benchmark ACTION PLANS, no measured wait data, not court-monitor/neutral-expert
reports).

QUALITATIVE TRAJECTORY (directionally stable, re-derive exact figures from the parquet before
quoting any number): an early crisis period gave way to a period of much better compliance,
which was then followed by a renewed backslide under demand pressure and a subsequent contempt
sanction — i.e. this is a genuine CONTRAST/BACKSLIDING case, not a one-way improvement story
the way Washington is. See `fig_or.py`'s own annotations for the specific anchor points it
plots, which ARE checked (via `checks.py`'s OR anchors) against source.

VERDICT (still holds as a design characterization, independent of any specific count): the
decree-relevant FLOW metric (avg_wait_days for admitted cases) has too few populated months to
support a clean second interrupted-time-series the way Washington's does. The STOCK series
(waitlist_stock / waitlist_stock_avg_days) is denser and longer-running, and is used instead as
(a) a sparse descriptive CONTRAST case and (b) a stock-based look around Oregon's own
mid-2023-ish compliance improvement — see `fig_or.py`, which is explicit in its own docstring
that this is NOT a formal ITS and NOT the same metric as Washington's flow series.

LOCKED/UNAVAILABLE: long-trend "Figure 1/3/4" dashboards in the source reports are chart IMAGES,
but every number used here also appears as TEXT in Tables 1/3/4 + narrative, so nothing is lost
to OCR. Oregon's State Library hosts weekly A&A census PDFs
(digitalcollections.library.oregon.gov/nodes/view/{ID}), but the download endpoint returns an
HTML viewer wrapper to scripts rather than the PDF itself — a true weekly stock series would
need a browser-driven fetch (not implemented; feasible if ever needed).

Re-run:  python src/or_osh.py   (cwd = src/, or set PYTHONPATH to src)
=============================================================================
"""
from __future__ import annotations
import re
from pathlib import Path
import pdfplumber, pandas as pd
import config as C
import _util

MONTHS = ["january", "february", "march", "april", "may", "june", "july",
          "august", "september", "october", "november", "december"]
MON = {m: i + 1 for i, m in enumerate(MONTHS)}
# Spelled-out small counts, for narrative sentences that give a headcount as a word rather than a
# digit (e.g. "There were only six people waiting..."). Deliberately bounded, not guessed past this
# range -- if a future report spells out a larger count this way, it will be silently skipped
# (not mis-parsed), consistent with this extractor's policy of never inventing a value it can't
# literally match.
WORDNUM = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
           "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
           "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
           "nineteen": 19, "twenty": 20}

def _period(month_year: str):
    m = re.match(r'(\w+)\s+(\d{4})', month_year.strip())
    if not m or m.group(1).lower() not in MON:
        return None
    return f"{int(m.group(2)):04d}-{MON[m.group(1).lower()]:02d}"

def _period_md(m: int, y: int):
    return f"{y:04d}-{m:02d}"

def _prior_period(named_month: str, ref_idx: int, ref_year: int):
    """Resolve a bare month name (e.g. 'March', 'July') referenced relative to an
    admit-statement at (ref_idx, ref_year): take the most recent occurrence of that
    month at or before the reference month."""
    nm = named_month.lower()
    if nm not in MON:
        return None
    idx = MON[nm]
    yr = ref_year if idx <= ref_idx else ref_year - 1
    return _period_md(idx, yr)

def _nums_run(tokens, n, want_float):
    """First maximal run of >=n numeric tokens (ints if want_float=False, decimals if True);
    returns (first n values, index just past that run) or (None, -1)."""
    run, start = [], None
    for i, t in enumerate(tokens):
        s = t.strip().rstrip("*")
        ok = (re.fullmatch(r'\d+\.\d+', s) is not None) if want_float else (re.fullmatch(r'\d+', s) is not None)
        if ok:
            if start is None:
                start, run = i, []
            run.append(float(s))
        else:
            if start is not None and len(run) >= n:
                return run[:n], i
            start, run = None, []
    if start is not None and len(run) >= n:
        return run[:n], len(tokens)
    return None, -1

def parse_report(path: Path) -> list[dict]:
    sha = _util.sha12(path)
    with pdfplumber.open(path) as pdf:
        flat = re.sub(r'\s+', ' ', " ".join((pg.extract_text() or "") for pg in pdf.pages))
    rows = []

    def add(period, metric, value):
        if period and value is not None:
            rows.append(dict(state="OR", period=period, metric=metric, value=float(value),
                             report=path.name, source_sha=sha))

    # ---------------- FLOW (narrative) ----------------
    # (A) canonical admit form (allow a parenthetical between 'patients' and 'with an average...')
    for m in re.finditer(r'In\s+(\w+\s+\d{4}),?\s+OSH admitted\s+(\d+)\s+A\s*&\s*A patients'
                         r'[^.]{0,90}?with an average wait time of\s+([\d.]+)\s+days', flat, re.I):
        p = _period(m.group(1))
        add(p, "admits", m.group(2))
        add(p, "avg_wait_days", m.group(3))

    # (A2) prior-month flow refs co-stated with an admit sentence. Resolve the year of the
    # bare prior-month name from the NEAREST "In <Month YYYY>, OSH admitted" statement.
    admit_stmts = [(a.start(), MON[a.group(1).lower()], int(a.group(2)))
                   for a in re.finditer(r'In\s+(\w+)\s+(\d{4}),?\s+OSH admitted', flat, re.I)
                   if a.group(1).lower() in MON]
    def _nearest_ref(pos):
        return min(admit_stmts, key=lambda s: abs(s[0] - pos)) if admit_stmts else None
    for pat in (r'\(down from\s+([\d.]+)\s+days in\s+(\w+)\)',          # "...(down from 25.4 days in March)"
                r'increased from\s+(\w+)\s+\(which was at\s+([\d.]+)\s+days\)'):  # "...from July (which was at 9.7 days)"
        for m in re.finditer(pat, flat, re.I):
            ref = _nearest_ref(m.start())
            if not ref:
                continue
            # group order differs between the two patterns -> detect which group is the month name
            g1, g2 = m.group(1), m.group(2)
            month, val = (g2, g1) if re.fullmatch(r'[\d.]+', g1) else (g1, g2)
            add(_prior_period(month, ref[1], ref[2]), "avg_wait_days", val)

    # ==============================================================================================
    # Patterns (A3)-(A6) and (B2) parse alternate report phrasings for the flow/stock metrics,
    # added after the newest reports switched wording; every metric used until then
    # (waitlist_stock, waitlist_stock_avg_days) is untouched by these five patterns.
    #
    # The gap showed up on the FLOW measure: a recent report's wait-time figure was present in the
    # source PDF but absent from the gated panel, because the pattern that matches that report's
    # phrasing (A3) was not yet in the extractor. The number was correct against the source PDF and
    # wrong against the gated panel -- exactly the un-gated-numeral failure mode the whole
    # placeholder apparatus exists to prevent.
    #
    # These patterns carry only the metric capture, not any `pos=` / `cite_table=` page/table
    # citation arguments, because this panel's schema does not carry pdf_page/table_ref columns.
    # ==============================================================================================

    # (A3) "...waited an average of X days as of the end of <Month>": the newest report (2026.03.16)
    # switched to this phrasing entirely -- it has no "In <Month YYYY>, OSH admitted" sentence at
    # all, so `admit_stmts` above is empty and can't anchor the bare month name's year. The same
    # sentence also names an admits count (90, for the "Admitted During the Month" box in Figure
    # 1), but confirmed directly against the extracted page text that this box is a raster image,
    # not real text -- unlike Table 1 immediately below it on the same page, which extracted
    # cleanly. Recovering avg_wait_days (genuinely present as text) without guessing admits (not
    # present as text, would need OCR this pipeline deliberately doesn't do) is the honest split.
    # Year resolved from the report's OWN filename date, not a nearby admit statement, since none
    # exists in this report -- "the end of <Month>" with no year always means the most recent such
    # month at or before the report's own issue date.
    #
    # Only fill a genuine gap: this same "Background Data" paragraph recurs
    # near-verbatim across several reports, and an EARLIER report can already have captured this
    # exact (period, metric) via a different pattern. Since this pattern is checked last, it would
    # otherwise win ties and silently move an already-correct row to a different, equally-correct
    # source for no real reason. Skip if this exact (period, metric) is already covered by an
    # earlier pattern in THIS SAME report's own parse -- this block only exists to fill periods
    # nothing else found.
    rd = re.search(r'(20\d\d)\.(\d\d)\.(\d\d)', path.name)
    if rd:
        report_year, report_month = int(rd.group(1)), int(rd.group(2))
        for m in re.finditer(r'waited an average of\s+([\d.]+)\s+days as of the end of\s+(\w+)', flat, re.I):
            per = _prior_period(m.group(2), report_month, report_year)
            if per and any(r["period"] == per and r["metric"] == "avg_wait_days" for r in rows):
                continue
            if per:
                add(per, "avg_wait_days", m.group(1))

        # (A3b) "...was X days on the last day in <Month>. There were only <N-spelled-out> people
        # waiting for admission by the end of <Month>." -- new phrasing, September 2026 report.
        # This is a genuine THIRD reading, distinct from both the flow measure (A3, admitted-cohort
        # wait) and the Table-1 stock snapshot (which is always dated to the 1ST of a month): this
        # one is a stock-style reading taken on the LAST day of the month. Deliberately given its
        # OWN metric names (waitlist_eom_avg_days / waitlist_eom_count, "eom" = end of month)
        # rather than overwriting waitlist_stock_avg_days/waitlist_stock for the same period --
        # those two series have always meant "as of the 1st" throughout this corpus's history, and
        # a public, already-cited figure (the August 2026 1st-of-month stock reading this release's
        # own CHANGELOG entry reports) should not silently change meaning or value because a later
        # report also happens to give a different, later-in-month reading. Both readings are kept,
        # clearly distinguished, rather than one silently overriding the other.
        m = re.search(r'was\s+([\d.]+)\s+days\s+on\s+the\s+last\s+day\s+in\s+(\w+)', flat, re.I)
        if m:
            per = _prior_period(m.group(2), report_month, report_year)
            if per:
                add(per, "waitlist_eom_avg_days", m.group(1))
        m = re.search(r'(\w+)\s+people\s+waiting\s+for\s+admission\s+by\s+the\s+end\s+of\s+(\w+)', flat, re.I)
        if m:
            per = _prior_period(m.group(2), report_month, report_year)
            count = WORDNUM.get(m.group(1).lower())
            if per and count is not None:
                add(per, "waitlist_eom_count", count)

    # (A4) "...on M/D/YY, the average time people are waiting was at X days".
    # This is the SAME flow metric as (A3), not the snapshot-average stock metric --
    # confirmed directly against the full sentence, which explicitly distinguishes the two right
    # next to each other: "...for individuals who were admitted the month prior (which is
    # different from the snapshot average), defendants waited an average of 19.1 days as of the
    # end of November. This number continues to increase and on 12/3/25, the average time people
    # are waiting was at 22.7 days." Both numbers describe the same admitted-cohort wait time the
    # report is tracking; this is simply a second, more recent reading than the just-completed
    # month's own "as of the end of <Month>" figure, given by exact date rather than month-end.
    # Dated to the numeric date's own month (2025-12 for "12/3/25") -- CAVEAT, disclosed here since
    # the schema has no separate column for it: unlike every other avg_wait_days row, which the
    # report frames as a completed calendar month's average, this one is a snapshot only 3 days
    # into its month, so it may not be directly comparable to a full-month figure the way Nov/Feb
    # are to each other. The report itself never resolves this ambiguity, and neither does this
    # extractor -- shipped as the real printed number, not smoothed into a false equivalence.
    for m in re.finditer(r'on\s+(\d{1,2})/(\d{1,2})/(\d{2}),\s+the average time people are waiting was at\s+([\d.]+)\s+days', flat, re.I):
        yr = 2000 + int(m.group(3))
        per = _period_md(int(m.group(1)), yr)
        if any(r["period"] == per and r["metric"] == "avg_wait_days" for r in rows):
            continue
        add(per, "avg_wait_days", m.group(4))

    # (A5) "As of M/D/YY, ... the average days a person waited prior to admission was X days".
    # This is the FLOW metric (admitted-
    # cohort wait time, i.e. avg_wait_days), not the stock snapshot -- the same sentence gives
    # BOTH figures side by side and explicitly distinguishes them: "...the average numbers of
    # days people ordered for restoration were waiting for admission was 12.6 days [stock,
    # already captured as the Table-1 snapshot for this same date], and the average days a
    # person waited prior to admission was 26.9 days [flow, this pattern]." Dated to the "as of"
    # date's own month (2024-10 for "10/31/24") since the sentence frames it as a completed
    # month's figure ("prior to admission" = for people already admitted), not a partial-month
    # snapshot the way (A4) is.
    for m in re.finditer(r'[Aa]s of\s+(\d{1,2})/(\d{1,2})/(\d{2}),.*?average days a person waited prior to admission was\s+([\d.]+)\s+days', flat):
        yr = 2000 + int(m.group(3))
        per = _period_md(int(m.group(1)), yr)
        if any(r["period"] == per and r["metric"] == "avg_wait_days" for r in rows):
            continue
        add(per, "avg_wait_days", m.group(4))

    # (A6) "...up to N days on M/D/YY... For those admitted during the prior month of <Month>,
    # the average wait time was X days". A single, narrowly-targeted one-off pattern (confirmed via
    # full-corpus grep this exact phrasing occurs nowhere else) -- the bare month name "<Month>"
    # (no year) is resolved from a nearby M/D/YY date, since this report (the 6th) never uses the
    # "OSH admitted <Month> <YYYY>" phrasing (A2)'s admit_stmts anchor depends on.
    #
    # The original version matched the date and the "For those admitted..." clause in ONE regex
    # with `[^.]*?` between them -- this claimed to anchor to the NEAREST preceding date, but
    # `re.finditer` actually anchors to the LEFTMOST one: the real 6th-report sentence has TWO
    # dates before the clause ("...on 4/1/23, and ... on 7/1/23 (see also Figure 3 for trends).
    # For those admitted..."), and the old regex silently used 4/1/23 (farther), not 7/1/23
    # (nearer) -- harmless only because both share a year. Fixed by matching the (unambiguous)
    # clause FIRST, then independently scanning a bounded window immediately before it for every
    # M/D/YY date and taking the LAST one found (nearest to the clause), rather than letting
    # regex backtracking silently decide. Also fixed a second bug the naive "reuse the nearest
    # date's own year" approach would have introduced: the target bare month can be chronologically
    # AFTER the reference date's month (e.g. a "prior month of December" referenced from a
    # January date), which needs the PRIOR calendar year, not the reference date's own year --
    # reuses the same `_prior_period` helper A2/A2b already rely on for exactly this, rather than
    # a second, subtly-different year computation.
    for cm in re.finditer(r'For those admitted during the prior month of\s+(\w+),\s*the average wait time was\s+([\d.]+)\s+days', flat, re.I):
        mon = cm.group(1).lower()
        if mon not in MON:
            continue
        window = flat[max(0, cm.start() - 300):cm.start()]
        dates = list(re.finditer(r'(\d{1,2})/(\d{1,2})/(\d{2})', window))
        if not dates:
            continue
        d = dates[-1]
        per = _prior_period(mon, int(d.group(1)), 2000 + int(d.group(3)))
        if not per:
            continue
        if any(r["period"] == per and r["metric"] == "avg_wait_days" for r in rows):
            continue
        add(per, "avg_wait_days", cm.group(2))

    # (B2) "As of the end of <Month>, N people were on the waitlist" -- bare month, no year.
    # Same bare-month gap class already fixed for
    # avg_wait_days by (A3)/(A4); (B) itself was never given the analogous fix. Year resolved
    # from the nearest "OSH admitted <Month> <YYYY>" statement (A2's own admit_stmts anchor),
    # since this report (the 11th) reports the SAME reporting month via that phrasing elsewhere
    # on a different page.
    for m in re.finditer(r'[Aa]s of the end of\s+(\w+),\s+(\d+)\s+people were on the waitlist', flat):
        mon = m.group(1).lower()
        if mon not in MON:
            continue
        ref = _nearest_ref(m.start())
        if not ref:
            continue
        per = _period_md(MON[mon], ref[2])
        if any(r["period"] == per and r["metric"] == "waitlist_count" for r in rows):
            continue
        add(per, "waitlist_count", m.group(2))

    # (B) prose END-of-month waitlist stock (the original anchor metric): "of <Month YYYY>, N people ... were on the waitlist"
    for m in re.finditer(r'(?:As of|of)\s+(\w+\s+\d{4}),?\s+(\d+)\s+(?:people|individuals)'
                         r'[^.]{0,60}?were on the waitlist', flat, re.I):
        add(_period(m.group(1)), "waitlist_count", m.group(2))

    # (C) 7-day compliance form 1: "(N) of the T admissions in <Month> were within the 7-day"
    for m in re.finditer(r'\(?(\d+)\)?\s+of the\s+(\d+)\s+admissions in\s+(\w+)\s+'
                         r'were within the 7[- ]day', flat, re.I):
        within, total, mon = int(m.group(1)), int(m.group(2)), m.group(3).lower()
        for r in rows:
            if r["metric"] == "admits" and r["value"] == total and r["period"][5:7] == f"{MON.get(mon, 0):02d}":
                add(r["period"], "pct_within_7day", round(100 * within / total, 1))
                break
    # (C2) 7-day compliance form 2 (9th report): "In <Month YYYY>, N of the T admissions were admitted within 7 days"
    for m in re.finditer(r'In\s+(\w+\s+\d{4}),\s+(\d+)\s+of the\s+(\d+)\s+admissions were admitted within 7 days',
                         flat, re.I):
        p = _period(m.group(1)); within, total = int(m.group(2)), int(m.group(3))
        add(p, "admits", total)
        add(p, "pct_within_7day", round(100 * within / total, 1))

    # ---------------- STOCK: Table 1 (A&A admission-list snapshot series) ----------------
    # scope to section 1 (A&A) only — section 2 is "found GEI" (excluded)
    aa = flat
    gi = re.search(r'Regarding individuals found GEI', flat, re.I)
    h1 = re.search(r'Regarding individuals on OSH admission list', flat, re.I)
    if h1:
        aa = flat[h1.end(): gi.start() if gi else len(flat)]
        toks = aa.split()
        # The column-date header is the LONGEST CONTIGUOUS run of M/D/YY tokens; isolated
        # footer dates (e.g. "9/5/25", "12/6/25") form runs of length 1 and are ignored.
        DATE_RE = re.compile(r'(\d{1,2})/(\d{1,2})/(\d{2})$')
        best, cur = (None, -1), []
        for i, t in enumerate(toks):
            if DATE_RE.match(t):
                if not cur:
                    cur_start = i
                cur.append(DATE_RE.match(t).groups())
            else:
                if len(cur) > len(best[0] or []):
                    best = (cur, cur_start + len(cur))
                cur = []
        if len(cur) > len(best[0] or []):
            best = (cur, cur_start + len(cur))
        dates, after_idx = best
        if dates and len(dates) >= 8:
            ndt = len(dates)
            tail = toks[after_idx:]
            totals, j = _nums_run(tail, ndt, want_float=False)
            avgs, _ = (_nums_run(tail[j:], ndt, want_float=True) if j >= 0 else (None, -1))
            dts = [(int(mm), int(_d), 2000 + int(yy)) for (mm, _d, yy) in dates]
            for met, vals in (("waitlist_stock", totals), ("waitlist_stock_avg_days", avgs)):
                if not vals:
                    continue
                # collapse same-MONTH snapshots to the LATEST day (e.g. 1/28/22 = 93 over 1/5/22 = 46),
                # matching the single-value convention the later reports use for that month
                best = {}
                for (mm, dd, yy), v in zip(dts, vals):
                    per = _period_md(mm, yy)
                    if per not in best or dd > best[per][0]:
                        best[per] = (dd, v)
                for per, (dd, v) in best.items():
                    add(per, met, v)

    # ---------------- STOCK: Table 3 (OSH census) ----------------
    # scope to Table 3 region ("OSH Census as of ..." up to the next Table) to avoid other
    # M/D/YYYY tables. Rows: "<M/D/YYYY> <A&A> <PSRB> <Civil> <Other> <Total>" (Total > A&A).
    cm = re.search(r'OSH Census as of', flat, re.I)
    if cm:
        nxt = re.search(r'Table\s*4', flat[cm.end():], re.I)
        region = flat[cm.end(): cm.end() + (nxt.start() if nxt else 4000)]
        for m in re.finditer(r'(\d{1,2})/(\d{1,2})/(\d{4})\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)', region):
            aa_n, total_n = int(m.group(4)), int(m.group(8))
            if total_n > aa_n:   # guard: real census rows have Total > A&A subset
                p = _period_md(int(m.group(1)), int(m.group(3)))
                add(p, "census_aa", aa_n)
                add(p, "census_psrb", int(m.group(5)))
                add(p, "census_civil", int(m.group(6)))
                add(p, "census_other", int(m.group(7)))
                add(p, "census_total", total_n)

    # ---------------- FLOW: Table 4 (A&A orders received) ----------------
    mname = "(?:" + "|".join(MONTHS) + ")"
    for m in re.finditer(rf'({mname})\s+(20\d\d)\s+(\d+)\s+\d+\s*\(', flat, re.I):
        add(_period(f"{m.group(1)} {m.group(2)}"), "orders_received", m.group(3))

    # ---------------- CAPACITY: Table 2 (OSH bed capacities, as-of snapshot) ----------------
    for m in re.finditer(r'OSH Bed Capacities as of\s+(\d{1,2})/(\d{1,2})/(\d{2,4})\*?.{0,400}?OSH Total\s+(\d+)\s+(\d+)', flat, re.I):
        yy = m.group(3); yr = int(yy) if len(yy) == 4 else 2000 + int(yy)
        p = _period_md(int(m.group(1)), yr)
        add(p, "beds_licensed", int(m.group(4)))
        add(p, "beds_active", int(m.group(5)))

    # ---------------- ENFORCEMENT: contempt fines accrued (mapped to the report's census as-of month) ----------------
    mc = re.search(r'OSH Census as of\s+(\d{1,2})/\d{1,2}/(\d{2,4})', flat, re.I)
    if mc:
        yy = mc.group(2); asof = _period_md(int(mc.group(1)), int(yy) if len(yy) == 4 else 2000 + int(yy))
    else:
        asof = None
    for m in re.finditer(r'fines have accrued to approximately\s+\$?([\d.]+)\s*million', flat, re.I):
        add(asof, "contempt_fines_accrued_musd", float(m.group(1)))

    # (D2) "fines calculations total $X,XXX,XXX as of their Nth fines report" -- the June 2026
    # report's own phrasing, a genuine cumulative-to-date total (same semantics as D1 above, just
    # worded differently and given in raw dollars rather than "approximately $X million"). Dated
    # to the SAME report-level `asof` as D1, for consistency -- not to the fines sentence's own
    # embedded "through 5/14/26" sub-date, which is a reporting-cutoff detail, not this report's
    # own as-of period. Verified this phrasing appears in no other report in the corpus before
    # adding it (checked all OR PDFs directly).
    #
    # NOTE, deliberately NOT extracted: the next report (September 2026) switches to TWO
    # incremental dollar figures for narrower sub-periods ("$28,500 ... since 6/13/26" and
    # "$213,000 ... accumulated prior to 6/13/26"), not a single cumulative total -- forcing
    # either into this musd-accrued-to-date column would misrepresent it. See CHANGELOG.md
    # v2.1.0 for the disclosed gap; a real fix needs a new incremental-fines metric, not a regex
    # tweak to this one.
    for m in re.finditer(r'fines calculations total\s+\$([\d,]+(?:\.\d+)?)\s+as of their\s+\w+\s+fines report', flat, re.I):
        add(asof, "contempt_fines_accrued_musd", float(m.group(1).replace(',', '')) / 1_000_000)

    # ---------------- FLOW recovery (C3): "Of the N admissions in <Month YYYY>, X% (Y people) ... within the 7-day" ----------------
    for m in re.finditer(r'Of the\s+(\d+)\s+admissions in\s+(\w+\s+\d{4}),?\s+([\d.]+)%\s+\(\d+\s+people\)\s+were admitted within the 7[- ]day', flat, re.I):
        p = _period(m.group(2))
        add(p, "admits", int(m.group(1)))
        add(p, "pct_within_7day", float(m.group(3)))

    return rows

def _report_rank(name):
    """Recency rank for date-aware dedup: dated court-monitor reports are the most recent /
    authoritative consolidated source; among neutral-expert reports, higher ordinal = more recent."""
    md = re.search(r'(20\d\d)\.(\d\d)\.(\d\d)', name)
    if md:
        return (2, int(md.group(1) + md.group(2) + md.group(3)))
    mo = re.search(r'_(\d+)(?:st|nd|rd|th)_Neutral', name, re.I)
    if mo:
        return (1, int(mo.group(1)))
    return (0, 0)

def build() -> pd.DataFrame:
    rows, prov = [], {}
    for p in sorted((C.RAW / "or").glob("*.pdf")):
        if "PLD" in p.name:           # PLD = compliance ACTION PLANS, not measured data
            continue
        rr = parse_report(p)
        # cross-report consistency: flag (don't silently drop) disagreements on shared (period,metric)
        for r in rr:
            k = (r["period"], r["metric"])
            if k in prov and abs(prov[k][0] - r["value"]) > 1e-6:
                print(f"  [conflict] {k}: {prov[k][0]} ({prov[k][1]}) vs {r['value']} ({p.name})")
            prov.setdefault(k, (r["value"], p.name))
        print(f"  [ok] {p.name}: {len(rr)} datapoints")
        rows += rr
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    # date-aware dedup: keep the value from the MOST RECENT report (court-monitor > higher neutral
    # ordinal); ties (same report) break to later row order. Replaces the old keep-first-by-filename.
    df = df.reset_index().rename(columns={"index": "_i"})
    df["_r"] = df["report"].map(_report_rank)
    return (df.sort_values(["_r", "_i"])
              .drop_duplicates(["period", "metric"], keep="last")
              .drop(columns=["_i", "_r"])
              .sort_values(["metric", "period"]).reset_index(drop=True))

if __name__ == "__main__":
    # Anchor-checked in checks.py (both trees — single gated source of truth for all 16
    # anchors), not duplicated here. This block used to hold its own
    # copy of the same 16 checks, so the values could drift from checks.py's copy unnoticed.
    df = build()
    out = C.DERIVED / "or_osh.parquet"
    df.to_parquet(out, index=False)
    print(f"\nsaved {out} ({len(df)} rows)\n")
    with pd.option_context("display.max_rows", None):
        print(df.to_string(index=False))

    print("\n=== SERIES COVERAGE ===")
    for met in sorted(df.metric.unique()):
        s = df[df.metric == met]
        print(f"  {met:24s} n={len(s):2d}  span {s.period.min()}..{s.period.max()}")
