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
    elif "residential" in t or "behavioral health treatment" in t or "bhtc" in t: fac = "RTF"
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
        if not pct_idx: continue
        p0 = pct_idx[0]
        med = _num(r[p0 - 1]) if p0 - 1 >= 0 else None
        avg = _num(r[p0 - 2]) if p0 - 2 >= 0 else None
        # only read the count when the table actually has the column; else NULL (never grab
        # the adjacent incomplete-referrals median that sits at p0-3 in the old format).
        completed = (_num(r[p0 - 3]) if (has_completed and p0 - 3 >= 0) else None)
        if avg is None and med is None: continue
        signed = _num(r[1]) if len(r) > 1 else None                 # demand = orders signed (col 1)
        pct2 = _num(r[pct_idx[1]]) if len(pct_idx) >= 2 else None
        pct3 = _num(r[pct_idx[2]]) if len(pct_idx) >= 3 else None
        out.append(dict(state="WA", period=period, facility=fac, stage=stage, setting=setting,
                        orders_signed=signed,
                        orders_completed=completed, avg_days_to_completion=avg,
                        median_days_to_completion=med, pct_within_deadline=_num(r[p0]),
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
            fallback = " ".join(ln.strip() for ln in text.split("\n")
                                if "class member status" in ln.lower())
            for ft in pg.find_tables():                       # per-table objects (with bboxes)
                data = ft.extract()
                if not any(_period((r or [""])[0]) for r in data if r):
                    continue                                  # not a month-grid table
                ttop = ft.bbox[1]
                # header BAND just above this table = title line(s) + wrapped "(Evaluation)/(Restoration)" subtitle
                band = " ".join(txt for y, txt in lines if (ttop - 70) <= y <= (ttop + 6))
                header = band if re.search(r'class member status', band, re.I) else fallback
                fac, stage, setting = _classify(header)
                rows += _parse_grid(data, fac, stage, setting, path.name, sha, url)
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
        print(f"  [ok]   {y}-{m:02d}: {len(rr)} rows from {p.name}")
        allrows += rr
    df = pd.DataFrame(allrows)
    if df.empty: return df
    # dedup overlapping 13-mo windows: keep the value from the LATEST report (most mature)
    df["rep_ym"] = df["report"].str.extract(r'(\d{4}-\d{2})')
    df = (df.sort_values("rep_ym")
            .drop_duplicates(["state", "facility", "stage", "setting", "period"], keep="last")
            .drop(columns="rep_ym")
            .sort_values(["facility", "stage", "setting", "period"]))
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
    entirely OFFLINE from data/raw/ to 1,077 rows across 105 distinct periods,
    2018-01 .. 2026-09, _dfhash 0ccc2f2b54fcc7c9, matching the committed file. The pre-2026-06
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
