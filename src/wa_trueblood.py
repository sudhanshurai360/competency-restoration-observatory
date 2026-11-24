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

def _period(cell: str):
    m = MONTH_RE.match(cell or "")
    if not m: return None
    return f"20{m.group(2)}-{MON[m.group(1).upper()]:02d}"

def _num(cell):
    s = (cell or "").replace(",", "").replace("%", "").strip()
    return float(s) if NUM_RE.match(s) else None

# The "Court Orders Completed" count column was ADDED in the 2019-05 report. Older-format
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
    return False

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
    """Map a (concatenated) table title -> (facility, stage, setting)."""
    t = title.lower()
    if "total" in t:                       fac = "TOTAL"
    elif "western" in t:                   fac = "WSH"
    elif "eastern" in t:                   fac = "ESH"
    # RTF synonyms. DSHS renamed this facility class in the per-table titles from ~2025
    # ("Behavioral Health & Treatment Centers") while leaving the older "Residential Treatment
    # Facilities" wording in the section heading above them. The ampersand defeats a
    # "behavioral health treatment" substring test, so until 2026-11-25 those titles classified
    # as "?" on their own and were only rescued by the stale section heading in the band. A
    # corpus-wide own-title audit surfaced all 16 of them. Matching "treatment cent" rather than
    # bare "behavioral health" is deliberate: the reports' own page furniture says "Behavioral
    # Health Administration", and since this branch sits AFTER "total"/"western"/"eastern" but
    # BEFORE "ocrp", a loose test could capture an OCRP table whose band caught that header.
    elif ("residential" in t or "bhtc" in t
          or "behavioral health treatment" in t
          or ("behavioral health" in t and "treatment cent" in t)): fac = "RTF"
    elif "ocrp" in t or "outpatient competency restoration" in t:                  fac = "OCRP"
    else:                                  fac = "?"
    stage = "restoration" if "restoration" in t else "evaluation" if "evaluation" in t else "?"
    if stage == "?":
        if fac == "OCRP":                                 # OCRP = Outpatient Competency RESTORATION Program
            stage = "restoration"
        elif "inpatient competency services" in t:        # WA convention: the UNQUALIFIED inpatient table is
            stage = "evaluation"                          # the evaluation one (restoration always says 'Restoration')
    setting = ("outpatient" if "outpatient" in t or "ocrp" in t
               else "jail" if "jail" in t
               else "inpatient" if "inpatient" in t else "all")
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
    return out

def parse_report(path: Path) -> list[dict]:
    sha = _util.sha12(path)
    url = f"(local) {path.name}"
    rows = []
    with pdfplumber.open(path) as pdf:
        for pg in pdf.pages:
            text = pg.extract_text() or ""
            if "Class Member Status" not in text:
                continue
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
                rows += _parse_grid(data, fac, stage, setting, path.name, sha, url)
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
    df = df[~(df["avg_days_to_completion"].isna()
              & df["median_days_to_completion"].isna())]
    df = df.sort_values(["facility", "stage", "setting", "period"])
    return df

def _months(start, end):
    return [(y, m) for y in range(start[0], end[0] + 1) for m in range(1, 13) if start <= (y, m) <= end]

def canonical_months():
    """FROZEN paper build axis — report vintages 2018-11 .. 2026-10, yielding DATA periods
    2018-01 .. ~2026-09 (a report carries the prior ~13 months, so the vintage range and the
    data range differ by design; do not confuse them).

    v1.3 (2026-11-23): extended four months from (2026, 6) to (2026, 10), pulling in the four
    newer Trueblood monthly reports (2026-07 through 2026-10). Same method, no new extraction
    logic. Purpose: the paper's durability claim (now "held for 30 months") rests on more
    real, already-public data.

    Verified, so this note states a result rather than an instruction. The panel rebuilds
    entirely OFFLINE from data/raw/ to 1,080 rows across 105 distinct periods,
    2018-01 .. 2026-09, _dfhash 61b96ebeab0fd1ce, matching the committed file. (The window
    extension alone gave 1,077 rows / 0ccc2f2b54fcc7c9; the 2026-11-24 facility-attribution
    fix recovered 4 RTF rows and corrected 3, giving 1,081 / ff58eed24448670d; the 2026-11-25
    superseded-OCRP fix then evicted one stale row, giving the figures stated here.) The pre-2026-06
    rows were re-diffed against the prior frozen panel on the (period, facility, stage,
    setting) key rather than assumed to carry forward byte-identically -- v1.1's note made that
    assumption without checking, and v1.2's note asked for the check without recording it. The
    diff: 44 rows appended (2026-06..09), 0 dropped, and in the previously published rows
    7 measured cells changed (all in 2026-05: orders_signed +1/+2 on five rows, orders_completed
    +1 on two) plus 393 provenance cells across 131 rows in 2025-06..2026-05, where report /
    source_url / source_sha now name a newer report vintage. Both are the documented
    latest-vintage-wins rule operating as designed on months that matured; no wait-time or
    compliance-percentage value changed anywhere in the panel. Itemised in CHANGELOG.md.

    v1.1 (2026-07-26): extended one year from (2025, 6). The paper now analyses the same
    window the public dashboard displays, so the two cannot drift apart. Verified: this range
    reproduces the previously-separate `_current` panel byte-identically and entirely OFFLINE
    (1033 rows, _dfhash ea4008101920a3cb).

    CLOSED range on purpose, and it does a different job from build_panel's offline flag.
    offline=True pins HOW inputs are resolved (pinned files only, never the network); the
    closed range pins WHICH months are in the panel. With an open-ended axis the panel would
    silently grow the moment a new PDF landed in data/raw/, even offline. Both are needed for
    the gate to mean anything — which is why the living panel could not previously be gated.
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
