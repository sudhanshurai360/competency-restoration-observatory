"""Washington: extracts orders, completions, waits and on-time shares from the monthly Trueblood reports.

Each report has 13 months per facility and service. Column positions change between years, so cells are found from the first
percentage column: the two numbers before it are the average and median days, and the one before those is the number of
completed orders. Where reports overlap, the latest is used.

Usage: python wa_trueblood.py             rebuild from data/raw/wa/
       python wa_trueblood.py --current   also download newer reports; writes a separate file"""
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

KEY_COLS = ["state", "facility", "stage", "setting", "period"]

FIRST_PERIOD = "2018-01"

def _period(cell: str):
    """'JAN-24' to '2024-01'."""
    m = MONTH_RE.match(cell or "")
    if not m: return None
    return f"20{m.group(2)}-{MON[m.group(1).upper()]:02d}"

def _num(cell):
    """A number cell, or None."""
    s = (cell or "").replace(",", "").replace("%", "").strip()
    return float(s) if NUM_RE.match(s) else None

COMPLETED_HDR_RE = re.compile(r'court\s*orders?\s*completed', re.I)

def _has_completed_col(data) -> bool:
    """Whether the table has a column of completed orders."""
    for r in data:
        if not r: continue
        if _period(r[0] or ""):
            continue
        for c in r:
            if c and COMPLETED_HDR_RE.search(c):
                return True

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
    """Certificates for downloads."""
    import ssl
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()

def download_report(year: int, month: int, force=False, verbose=True) -> Path | None:
    """Download one monthly report; print the reason if it fails."""
    out = C.RAW / "wa" / f"Trueblood-Report-{year:04d}-{month:02d}.pdf"
    if out.exists() and not force:
        return out
    import urllib.request as U, urllib.error as UE, subprocess, shutil
    ctx = _ssl_ctx()
    errors, http_status = [], []
    for url in C.wa_report_urls(year, month):
        try:
            req = U.Request(url, headers={"User-Agent": "Mozilla/5.0 (Competency Restoration Observatory research)"})
            data = U.urlopen(req, timeout=60, context=ctx).read()
            if data[:4] == b"%PDF":
                out.write_bytes(data); return out
            errors.append(f"{url}: HTTP 200 but not a PDF (starts {data[:12]!r})")
            continue
        except UE.HTTPError as e:
            http_status.append(e.code); errors.append(f"{url}: urllib HTTP {e.code}")
            continue
        except Exception as e:
            errors.append(f"{url}: urllib {type(e).__name__}: {e}")
        if shutil.which("curl"):
            try:
                r = subprocess.run(["curl", "-fsS", "--max-time", "60", "-o", str(out), url],
                                   capture_output=True, timeout=90)
                if r.returncode == 0 and out.exists() and out.read_bytes()[:4] == b"%PDF":
                    return out
                out.unlink(missing_ok=True)
                if r.returncode == 22:
                    http_status.append(404); errors.append(f"{url}: curl HTTP error (>=400)")
                else:
                    errors.append(f"{url}: curl rc={r.returncode} {r.stderr.decode()[:80]!r}")
            except Exception as e:
                errors.append(f"{url}: curl {type(e).__name__}: {e}")
    not_published = bool(http_status) and all(c and c >= 400 for c in http_status)
    if verbose:
        tag = "not found at the known addresses" if not_published else "DOWNLOAD FAILED"
        print(f"  [{tag}] {year:04d}-{month:02d}:")
        for e in errors:
            print(f"      - {e}")
    return None

def _classify(title: str):
    """Facility, stage and setting named in a table title."""
    t = title.lower()
    ts = re.sub(r"\s+", "", t)
    def has(pat: str) -> bool:
        return pat in t or pat.replace(" ", "") in ts
    if has("total"):                       fac = "TOTAL"
    elif has("western"):                   fac = "WSH"
    elif has("eastern"):                   fac = "ESH"
    elif (has("residential") or has("bhtc")
          or has("behavioral health treatment")
          or (has("behavioral health") and has("treatment cent"))): fac = "RTF"
    elif has("ocrp") or has("outpatient competency restoration"):                  fac = "OCRP"
    else:                                  fac = "?"
    stage = "restoration" if has("restoration") else "evaluation" if has("evaluation") else "?"
    if stage == "?":
        if fac == "OCRP":
            stage = "restoration"
        elif has("inpatient competency services") or has("inpatient services"):
            stage = "evaluation"
    setting = ("outpatient" if has("outpatient") or has("ocrp")
               else "jail" if has("jail")
               else "inpatient" if has("inpatient") else "all")
    return fac, stage, setting

def _page_lines(pg):
    """Lines of text on a page, with their position from the top."""
    by_row = {}
    for w in pg.extract_words():
        by_row.setdefault(round(w["top"] / 3.0), []).append(w)
    lines = []
    for ws in by_row.values():
        ws = sorted(ws, key=lambda w: w["x0"])
        lines.append((min(w["top"] for w in ws), " ".join(w["text"] for w in ws)))
    return sorted(lines)

_CONSTANT_MEAN_REJECTED: list[tuple] = []

_CONSTANT_MEAN_MIN_ROWS = 4

def _reject_constant_mean(rows, name):
    """Drop the average days when a table prints the same average for every month, which is not a measurement."""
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
    """Rows of one table."""
    out = []
    has_completed = _has_completed_col(data)
    for r in data:
        if not r: continue
        period = _period(r[0])
        if not period: continue
        pct_idx = [i for i, c in enumerate(r) if c and "%" in c]
        if pct_idx:
            p0 = pct_idx[0]
            med = _num(r[p0 - 1]) if p0 - 1 >= 0 else None
            avg = _num(r[p0 - 2]) if p0 - 2 >= 0 else None
            completed = (_num(r[p0 - 3]) if (has_completed and p0 - 3 >= 0) else None)
            pct = _num(r[p0])
            pct2 = _num(r[pct_idx[1]]) if len(pct_idx) >= 2 else None
            pct3 = _num(r[pct_idx[2]]) if len(pct_idx) >= 3 else None
        else:
            med = avg = completed = pct = pct2 = pct3 = None
        signed = _num(r[1]) if len(r) > 1 else None
        out.append(dict(state="WA", period=period, facility=fac, stage=stage, setting=setting,
                        orders_signed=signed,
                        orders_completed=completed, avg_days_to_completion=avg,
                        median_days_to_completion=med, pct_within_deadline=pct,
                        pct_within_alt2=pct2, pct_within_alt3=pct3,
                        report=name, source_url=url, source_sha=sha))
    _reject_constant_mean(out, name)
    return out

_FALLBACK_UNPARSED: list[tuple[str, int, str]] = []

_DATA_TOKEN = re.compile(r'^(?:[\d,]+(?:\.\d+)?%?|n/?a|-{1,2}|\*)$', re.I)


def _looks_like_data_row(toks):
    """Whether a line is mostly numbers."""
    rest = toks[1:]
    if len(rest) < 3:
        return False
    return sum(bool(_DATA_TOKEN.match(t)) for t in rest) >= 0.8 * len(rest)


def _x7_rows(pg):
    """Lines of a page, joining letters that are spaced apart."""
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
            if t == "%" and toks:
                toks[-1] += "%"
            else:
                toks.append(t)
        rows.append((min(w["top"] for w in ws), toks))
    rows.sort(key=lambda r: r[0])
    return rows


CENSUS_LOSS     = "table-not-read"
CENSUS_TITLE    = "title-not-recognised"
CENSUS_NO_MONTH = "no-month-column"
CENSUS_RASTER   = "table-is-an-image"
CENSUS_FIGURE   = "figure"
CENSUS_NONDATA  = "no-data-on-page"
CENSUS_PARTIAL  = "read-by-word-position"


_FIGURE_MIN_ROW_MONTHS = 3
_FIGURE_MIN_BARE_ROW_MONTHS = 8
_BARE_MONTH_RE = re.compile(
    r'^(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|SEPT|OCT|NOV|DEC)\.?$', re.I)
_RASTER_MIN_INK        = 0.20
_GRID_MIN_ROWS         = 1
_SHATTERED_MIN         = 0.25
_FIGURE_DOMINANCE      = 2.0


def _image_fraction(pg):
    """Share of the page covered by images."""
    area = float(pg.width) * float(pg.height)
    if not area:
        return 0.0
    ink = sum(max(0.0, im["x1"] - im["x0"]) * max(0.0, im["bottom"] - im["top"])
              for im in (pg.images or []))
    return min(ink / area, 1.0)


def _census_classify(max_row_months, period_rows, numeric_rows, ink, frag_led,
                     glyph_frac=0.0, bare_row_months=0):
    """Why a page gave no table."""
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
    if (bare_row_months >= _FIGURE_MIN_BARE_ROW_MONTHS
            and bare_row_months > numeric_rows):
        return CENSUS_FIGURE
    if numeric_rows >= _GRID_MIN_ROWS:
        return CENSUS_LOSS if frag_led else CENSUS_NO_MONTH
    return CENSUS_NONDATA


def _census_selftest():
    """Check the categories on made-up pages."""
    cases = [
        (13, 0, 0, 0.00, 0),
        (0,  0, 0, 0.55, 0),
        (0,  13, 0, 0.00, 0),
        (0,  0, 13, 0.00, 0),
        (0,  0, 13, 0.00, 13),
        (0,  0, 0, 0.00, 0, 0.90),
        (0,  0, 0, 0.00, 0),
    ]
    got = {_census_classify(*c) for c in cases}
    want = {CENSUS_FIGURE, CENSUS_RASTER, CENSUS_LOSS, CENSUS_NO_MONTH, CENSUS_NONDATA}
    assert got == want, f"categories never reached: {want - got}"
    assert _census_classify(0, 0, 13, 0.00, 13) == CENSUS_LOSS
    assert _census_classify(0, 0, 13, 0.00, 0) == CENSUS_NO_MONTH
    assert _census_classify(0, 0, 0, 0.00, 0, 0.90) == CENSUS_LOSS
    assert _census_classify(0, 0, 4, 0.00, 4, 0.0, 13) == CENSUS_FIGURE
    assert _census_classify(0, 1, 4, 0.00, 4, 0.0, 13) == CENSUS_LOSS
    assert _census_classify(0, 0, 4, 0.55, 4, 0.0, 13) == CENSUS_RASTER
    assert _census_classify(0, 0, 4, 0.00, 4, 0.0, 7) == CENSUS_LOSS
    assert _census_classify(0, 0, 13, 0.00, 13, 0.0, 13) == CENSUS_LOSS
    assert _census_classify(0, 0, 20, 0.00, 20, 0.0, 13) == CENSUS_LOSS
    assert _census_classify(0, 0, 6, 0.00, 4, 0.0, 13) == CENSUS_FIGURE
    assert _census_classify(13, 0, 4, 0.00, 4, 0.0, 13) == CENSUS_FIGURE
    assert _census_classify(0, 0, 4, 0.00, 4, 0.90, 13) == CENSUS_LOSS
    return got


def _census_reason(pg):
    """Measure a page and classify it."""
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
            if any(c.isalpha() for c in toks[0]):
                frag_led += 1
    alltok = [x for tk in rows for x in tk]
    glyph_frac = (sum(1 for x in alltok if len(x) == 1 and x.isalpha()) / len(alltok)
                  if alltok else 0.0)
    bare_row_months = max([sum(1 for x in toks if _BARE_MONTH_RE.match(x))
                           for toks in rows] or [0])
    return _census_classify(max_row_months, period_rows, numeric_rows,
                            _image_fraction(pg), frag_led, glyph_frac, bare_row_months)


_census_selftest()


def _broken_font_fallback(pg):
    """Tables of a page whose grid cannot be read, from the position of its words."""
    rows = _x7_rows(pg)
    lines = [(y, " ".join(toks)) for y, toks in rows]

    LOOKBACK = 4.0

    segments_raw = []
    current, seen_periods = [], set()
    first_y = last_y = None
    saw_restoration_label = False
    for y, toks in rows:
        if toks and toks[0].lower() == "data" and any("notes" in t.lower() for t in toks[1:2]):
            break
        per = _period(toks[0] if toks else "")
        if per and not _looks_like_data_row(toks):
            per = None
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
        cut = max((hits[-1] - LOOKBACK) if hits else seg_first_y, prev_bottom)
        header_rows = [toks for y, toks in rows if cut <= y < seg_first_y]
        data = header_rows + data
        if hits:
            title = " ".join(txt for y, txt in region if y >= hits[-1] - LOOKBACK)
        elif idx and segments and saw_restoration_label:
            title = segments[0][0] + " Restoration"
        else:
            title = ""
        segments.append((title, data))
        prev_bottom = seg_last_y
    return segments


_TARGET_CAPTION = "classmemberstatus"

_CAPTION_WIDENED: list[tuple] = []


def _caption_tier(text: str) -> int:
    """How the table heading was recognised: 1 exact, 2 without spaces, 3 with damaged characters, 0 not found."""
    if "Class Member Status" in text:
        return 1
    if _TARGET_CAPTION in re.sub(r"\s+", "", text).lower():
        return 2
    if _TARGET_CAPTION in re.sub(r"[^a-z0-9]", "", text.replace("\ufffd", "ti").lower()):
        return 3
    return 0


def _rows_from_segments(segments, name, pgno, sha, url) -> list[dict]:
    """Rows of tables read by word position."""
    out = []
    for title, data in segments:
        fac, stage, setting = _classify(title)
        if fac == "?" or stage == "?":
            _FALLBACK_UNPARSED.append((name, pgno, f"{CENSUS_TITLE}: {title[:90]!r}"))
            continue
        out += _parse_grid(data, fac, stage, setting, name, sha, url)
    return out


def parse_report(path: Path, page_sink: dict | None = None) -> list[dict]:
    """All rows in one report."""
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
            tables = sorted(pg.find_tables(), key=lambda ft: ft.bbox[1])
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
            _ngrid = sum(1 for ft in tables
                         if any(_period((r or [""])[0]) for r in ft.extract() if r))
            _segs = _broken_font_fallback(pg)
            if len(_segs) > _ngrid:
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
                    continue
                ttop = ft.bbox[1]
                region = [(y, txt) for y, txt in lines if prev_bottom <= y <= (ttop + 6)]
                title_idx = next((i for i, (y, txt) in reversed(list(enumerate(region)))
                                  if re.search(r'class member status', txt, re.I)), None)
                band = (" ".join(txt for _, txt in region[title_idx:title_idx + 2])
                        if title_idx is not None else "")
                own_title = ""
                for r in data[:4]:
                    if not r:
                        continue
                    if _period((r or [""])[0]):
                        break
                    if re.search(r'class member status', r[0] or "", re.I):
                        own_title = r[0]
                        break
                if own_title:
                    header = own_title
                elif band:
                    header = band
                elif prev_classification is not None:
                    header = None
                else:
                    header = " ".join(txt for _, txt in region)
                fac, stage, setting = (_classify(header) if header is not None
                                       else prev_classification)
                prev_classification = (fac, stage, setting)
                rows += _emit(pg.page_number,
                              _parse_grid(data, fac, stage, setting, path.name, sha, url))
                prev_bottom = ft.bbox[3]
    return rows

def build_panel(periods: list[tuple[int, int]], offline: bool = False) -> pd.DataFrame:
    """All reports in one table; the latest report wins."""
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
    import collections as _c
    _by = _c.Counter(r.split(":")[0] for _, _, r in _FALLBACK_UNPARSED)
    _recovered = sum(1 for _, _, r in _FALLBACK_UNPARSED
                     if r.startswith(CENSUS_PARTIAL))
    print(f"  [pages] {len(_FALLBACK_UNPARSED)} page(s) without a readable table grid"
          f": " + (", ".join(f"{k}={v}" for k, v in sorted(_by.items())) or "none")
          + (f"  ({_recovered} read in full by word position)"
             if _recovered else ""))
    for _rep, _pg, _why in _FALLBACK_UNPARSED:
        if _why.startswith((CENSUS_LOSS, CENSUS_TITLE)):
            print(f"  [pages] NOT READ {_rep} p.{_pg}: {_why}")
        elif _why.startswith(CENSUS_PARTIAL):
            print(f"  [pages] READ {_rep} p.{_pg}: {_why}")
    for _rep, _pgno in _CAPTION_WIDENED:
        print(f"  [caption] {_rep} p.{_pgno}: table heading has damaged characters; check this "
              f"report's rows by hand")
    for _rep, _f, _st, _sg, _v, _n in _CONSTANT_MEAN_REJECTED:
        print(f"  [mean-reject] {_rep} {_f}/{_st}/{_sg}: avg_days constant at {_v} "
              f"down {_n} month rows -- not a measurement, left empty")
    df = pd.DataFrame(allrows)
    if df.empty: return df
    df["rep_ym"] = df["report"].str.extract(r'(\d{4}-\d{2})')
    df = (df.sort_values("rep_ym", kind="stable")
            .drop_duplicates(KEY_COLS, keep="last")
            .drop(columns="rep_ym"))
    _notime = (df["avg_days_to_completion"].isna()
               & df["median_days_to_completion"].isna())
    _nt = df[_notime & (df["period"] >= FIRST_PERIOD)]
    if len(_nt):
        _signed = int((_nt["orders_signed"].fillna(0) > 0).sum())
        print(f"  [no-timeliness] {len(_nt)} row(s) in the panel window dropped: no average "
              f"and no median days to completion. "
              f"{_signed} of them report a non-zero orders_signed count.")
        for _k, _g in _nt.groupby(["facility", "stage", "setting"]):
            print(f"  [no-timeliness]   {'/'.join(_k)}: {len(_g)} month(s), "
                  f"{_g['period'].min()}..{_g['period'].max()}")
    df = df[~_notime]
    df = df[df["period"] >= FIRST_PERIOD]
    df = df.sort_values(["facility", "stage", "setting", "period"])
    return df

def _months(start, end):
    """Months from start to end."""
    return [(y, m) for y in range(start[0], end[0] + 1) for m in range(1, 13) if start <= (y, m) <= end]

def canonical_months():
    """Reports used for the published panel."""
    return _months((2018, 11), (2026, 10))

def current_months():
    """Reports to look for with --current."""
    return _months((2018, 11), (2027, 6))

if __name__ == "__main__":
    import sys
    current = "--current" in sys.argv
    months = current_months() if current else canonical_months()
    out = C.DERIVED / ("wa_trueblood_panel_current.parquet" if current else "wa_trueblood_panel.parquet")
    print(f"Building the Washington panel "
          f"from up to {len(months)} monthly reports -> {out.name}...")
    df = build_panel(months, offline=not current)
    if df.empty:
        print("no rows found"); sys.exit(1)
    df.to_parquet(out, index=False)
    print(f"\nsaved {out}  ({len(df)} rows, {df.period.min()}..{df.period.max()})")
    print("facility x stage coverage:")
    print(df.groupby(["facility", "stage", "setting"])["period"].agg(["count", "min", "max"]).to_string())
