"""Washington: extracts long-wait counts and delay reasons from the monthly Trueblood reports through June 2026.

The counts in a report refer to the month two months before it. Cells that are incomplete or implausible are left out; the
script prints how many and shows the first five.

Usage: python wa_outliers.py   writes data/derived/wa_outliers.parquet and wa_delay_reasons.parquet"""
from __future__ import annotations
import re
from pathlib import Path
import pdfplumber, pandas as pd
import config as C
import _util

LAST_REPORT = (2026, 6)

REPORT_RE = re.compile(r'Trueblood-Report-(\d{4})-(\d{2})\.pdf$')

def _report_ym(path: Path) -> tuple[int, int] | None:
    """Year and month from the file name."""
    m = REPORT_RE.search(path.name)
    if not m: return None
    return int(m.group(1)), int(m.group(2))

def _mature_period(path: Path) -> str | None:
    """Month the counts refer to."""
    ym = _report_ym(path)
    if ym is None: return None
    y, m = ym
    m -= 2
    if m <= 0:
        m += 12; y -= 1
    return f"{y:04d}-{m:02d}"

SERVICE_MAP = {
    "in-jail evaluations": "eval_jail",
    "inpatient evaluations": "eval_inpatient",
    "inpatient restorations": "restoration_inpatient",
    "restorations": "restoration_inpatient",
    "inpatient restorations (misdemeanor)": "restoration_inpatient",
    "inpatient restorations (felony)": "restoration_inpatient",
    "restorations (misdemeanor)": "restoration_inpatient",
    "restorations (felony)": "restoration_inpatient",
}

def _service_key(label: str) -> str | None:
    """Service named in a row label."""
    s = (label or "").strip().lower()
    if s in SERVICE_MAP:
        return SERVICE_MAP[s]
    s2 = re.sub(r'\s*\([^)]*\)\s*$', '', s).strip()
    return SERVICE_MAP.get(s2)

NUM_RE = re.compile(r'^-?\d+(\.\d+)?$')

def _num(cell, _rejected: list | None = None, context: str = ""):
    """A count, or None. A footnote digit attached to the number is removed; counts above 2,000 are rejected."""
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
    """A number, and whether an asterisk follows it."""
    s = (cell or "").strip()
    disclaimed = s.endswith("*")
    if disclaimed:
        s = s[:-1].strip()
    v = _num(s)
    return v, disclaimed

_FOOTNOTE_SUFFIX_RE = re.compile(r'\d+$')
_FOOTNOTE_PREFIX_RE = re.compile(r'^\d+\s+')

def _reason_key(label: str) -> str:
    """A delay reason without footnote numbers, spaces and hyphens."""
    s = (label or "").strip()
    s = _FOOTNOTE_PREFIX_RE.sub("", s)
    s = _FOOTNOTE_SUFFIX_RE.sub("", s)
    s = re.sub(r'[\s\-]', '', s)
    return s.lower()

OUTLIER_HEADING_RE = re.compile(r'Table\s*[12]a\.?\s*(Outlier|utlier)', re.I)
REASON_HEADING_RE = re.compile(r'Admission\s+Delay\s+Reasons', re.I)
_OUTLIER_CASES_RE = re.compile(r'outlier\s*cases', re.I)

_PAGE_LOOKAHEAD = 2

def _looks_like_outlier_row(row) -> bool:
    """Whether a row belongs to the long-wait table."""
    return bool(row and row[0] and _service_key(row[0]))

def _looks_like_reason_row(row, min_numeric_cells: int = 3) -> bool:
    """Whether a row belongs to the delay-reason table."""
    if not row or not row[0] or not row[0].strip():
        return False
    if _service_key(row[0]) is not None:
        return False
    if re.match(r'^\s*(type|reasons?\s+for\s+delay)', row[0], re.I):
        return False
    if re.match(r'^[A-Za-z]{3}-\d{2}$', row[0].strip()):
        return False
    numeric_cells = sum(1 for c in row[1:] if c and _num(c) is not None)
    return numeric_cells >= min_numeric_cells

def _heading_hit(pat: re.Pattern, text: str) -> bool:
    """Whether a page has a heading, ignoring spaces."""
    if pat.search(text):
        return True
    loose = re.compile(pat.pattern.replace(r"\s+", r"\s*"), pat.flags)
    return bool(loose.search(re.sub(r"\s+", "", text)))


def _find_table(pdf, heading_re, row_is_valid) -> list[list[str]] | None:
    """The table under a heading."""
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

def _outlier_rows_from_words(pg) -> list[list[str]]:
    """Long-wait rows from word positions."""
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
    """Delay-reason rows from a page printed sideways."""
    words = [w for w in pg.extract_words() if w.get("upright") is False]
    if len(words) < 40:
        return []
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
    bands = bands[-3:]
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
    """Delay-reason rows from word positions."""
    words = pg.extract_words(x_tolerance=5)
    if not words:
        return []
    rows: dict[int, list] = {}
    for w in words:
        rows.setdefault(round(w["top"] / 4.0), []).append(w)
    parsed_rows = []
    for key in sorted(rows):
        ws = sorted(rows[key], key=lambda w: w["x0"])
        toks = [(w["x0"], w["text"]) for w in ws]
        if not toks:
            continue
        joined = " ".join(t for _, t in toks)
        if re.match(r'^(REASONS?\s+FOR\s+DELAY|Type\b)', joined, re.I):
            continue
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
        if not label.strip() or re.match(r'^\d+\s*\|\s*P', label):
            continue
        if re.match(r'^[A-Za-z]{3}-\d{2}$', label.strip()):
            continue
        parsed_rows.append((label, num_toks))

    ref_x0 = [sorted(x0 for x0, _ in nt)
              for _, nt in parsed_rows if len(nt) == 3]
    table = []
    if len(ref_x0) >= 3:
        col_ref = [sorted(c)[len(c) // 2] for c in zip(*ref_x0)]
        for label, num_toks in parsed_rows:
            if len(num_toks) == 3:
                table.append([label] + [t for _, t in num_toks])
                continue
            cells = [None, None, None]
            for x0, t in num_toks:
                i = min(range(3), key=lambda j: abs(x0 - col_ref[j]))
                if abs(x0 - col_ref[i]) <= 20:
                    cells[i] = t
            if any(c is not None for c in cells):
                table.append([label] + [c if c is not None else "" for c in cells])
    else:
        for label, num_toks in parsed_rows:
            if len(num_toks) >= 3:
                table.append([label] + [t for _, t in num_toks[-3:]])
    return table

_REASON_LABEL_MAX = 80
_REASON_LABEL_MIN_ALPHA = 0.5

def _reason_rows_only(rows: list) -> list:
    """Rows whose label looks like a reason."""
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
    """The delay-reason table from word positions."""
    pages = pdf.pages
    for i, pg in enumerate(pages):
        t = pg.extract_text() or ""
        if not _heading_hit(REASON_HEADING_RE, t):
            continue
        for j in range(i, min(i + 1 + _PAGE_LOOKAHEAD, len(pages))):
            pg = pages[j]
            _w = pg.extract_words()
            if _w and sum(1 for w in _w if w.get("upright") is False) > len(_w) * 0.5:
                rotated = _reason_rows_only(_rotated_delay_rows(pg))
                if len(rotated) >= 5:
                    return rotated
            table = _reason_rows_only(_delay_rows_from_words(pg))
            if len(table) >= 5:
                return table
    return None

def _find_outlier_table_by_words(pdf) -> list[list[str]] | None:
    """The long-wait table from word positions."""
    pages = pdf.pages
    for i, pg in enumerate(pages):
        t = pg.extract_text() or ""
        if not _heading_hit(_OUTLIER_CASES_RE, t):
            continue
        for j in range(i, min(i + 1 + _PAGE_LOOKAHEAD, len(pages))):
            table = _outlier_rows_from_words(pages[j])
            if table:
                return table
    return None

def _aggregate_service_rows(raw_rows: list[list[str]], path_name: str,
                             rejected: list) -> dict[str, dict]:
    """One row per service; misdemeanor and felony rows are added up."""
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
                  f"(misdemeanor and felony), n_spans={out[svc]['n_spans']}")
    return out

_TOC_DOTS_RE = re.compile(r'\.{5,}')
_TOC_MIN_DOT_RUNS = 3
_DELAY_TABLE_HEADER_RE = re.compile(r'REASONS\s*FOR\s*DELAY\s*IN\s*DATA', re.I)


def _heading_on_table_page(pdf, heading_re) -> bool:
    """Whether a heading appears outside the table of contents."""
    for pg in pdf.pages:
        t = pg.extract_text() or ""
        if not _heading_hit(heading_re, t):
            continue
        if len(_TOC_DOTS_RE.findall(t)) >= _TOC_MIN_DOT_RUNS:
            continue
        return True
    return False


def _parse_outliers(path: Path, mature: str, sha: str, rejected: list, gaps: list) -> list[dict]:
    """Long-wait rows of one report."""
    with pdfplumber.open(path) as pdf:
        tab = _find_table(pdf, OUTLIER_HEADING_RE, _looks_like_outlier_row)
        if not tab:
            tab = _find_outlier_table_by_words(pdf)
        if not tab:
            if _heading_on_table_page(pdf, OUTLIER_HEADING_RE):
                gaps.append((path.name, mature, "outlier table printed but not read"))
            return []

    agg = _aggregate_service_rows(tab, path.name, rejected)
    rows = []
    for svc, vals in agg.items():
        rows.append(dict(
            period_mature=mature, service=svc,
            n_spans=vals["n_spans"], min_days=vals["min_days"],
            max_days=vals["max_days_raw"],
            max_days_raw=vals["max_days_raw"],
            max_days_disclaimed=vals["max_days_disclaimed"],
            period_note=None,
            definition_era=None,
            report=path.name, source_sha=sha,
        ))
    if not rows:
        gaps.append((path.name, mature, "outlier table located but yielded no usable rows"))
    return rows

def _parse_delay_reasons(path: Path, mature: str, sha: str, rejected: list,
                         gaps: list) -> list[dict]:
    """Delay-reason rows of one report."""
    from_words = False
    with pdfplumber.open(path) as pdf:
        tab = _find_table(pdf, REASON_HEADING_RE, _looks_like_reason_row)
        if not tab:
            tab = _find_reason_table_by_words(pdf)
            from_words = tab is not None
        if not tab:
            if _heading_on_table_page(pdf, REASON_HEADING_RE):
                gaps.append((path.name, mature, "delay-reason table printed but not read"))
            elif _heading_on_table_page(pdf, _DELAY_TABLE_HEADER_RE):
                gaps.append((path.name, mature,
                             "earlier combined table of delay reasons, which this "
                             "script does not read"))
            return []
    header = None
    header_idx = -1
    if not from_words:
        for i, row in enumerate(tab):
            if row and len(row) >= 4 and sum(1 for c in row[1:4] if _service_key(c)) >= 2:
                header, header_idx = row, i
                break
    body = tab if from_words else tab[header_idx + 1:]
    if header is not None and len(header) >= 4:
        col_services = [_service_key(h) for h in header[1:4]]
    else:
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
        if rkey != "notapplicable" and any(v is None or v.strip() == "" for v in vals):
            rejected.append((f"{path.name}:{reason_raw}", "incomplete row", vals))
            continue
        for svc, cell in zip(col_services, vals):
            if svc is None:
                continue
            if cell is None or cell.strip() == "":
                continue
            n = _num(cell, rejected, f"{path.name}:{svc}:{rkey}")
            if n is None:
                continue
            rows.append(dict(
                period_mature=mature, service=svc,
                reason_key=rkey, reason_raw=reason_raw, n=n,
                period_note=None,
                report=path.name, source_sha=sha,
                reason=reason_raw,
            ))
    if not rows:
        gaps.append((path.name, mature,
                     "delay-reason table located but yielded no usable rows"))
    return rows

def build(kind: str = "outliers", strict: bool = True) -> pd.DataFrame:
    """One of the two tables, from all reports: 'outliers' or 'delay'."""
    if kind not in ("outliers", "delay"):
        raise ValueError(f"kind must be 'outliers' or 'delay', got {kind!r}")

    def _in_window(path: Path) -> bool:
        m = REPORT_RE.search(path.name)
        if not m:
            return False
        return (int(m.group(1)), int(m.group(2))) <= LAST_REPORT
    paths = sorted(p for p in (C.RAW / "wa").glob("Trueblood-Report-*.pdf") if _in_window(p))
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
        print(f"[wa_outliers] {kind}: {len(rejected)} implausible or incomplete cell(s) left out; "
              f"first 5: {rejected[:5]}")
    for _rep, _mat, _why in gaps:
        print(f"[wa_outliers] {kind}: no rows for {_mat} from {_rep}: {_why}")

    df = pd.DataFrame(all_rows)
    if not df.empty:
        key = ["period_mature", "service"] if kind == "outliers" else \
              ["period_mature", "service", "reason_key"]
        before = len(df)
        df = df.drop_duplicates(subset=key, keep="first")
        if len(df) != before:
            print(f"[wa_outliers] {kind}: dropped {before - len(df)} duplicate {'/'.join(key)} "
                  f"row(s)")
    if kind == "outliers" and not df.empty:
        df = df.astype({
            "n_spans": "float64", "min_days": "float64",
            "max_days": "float64", "max_days_raw": "float64",
            "max_days_disclaimed": "bool",
        })
    elif kind == "delay" and not df.empty:
        df = df.astype({"n": "float64"})
    return df


if __name__ == "__main__":
    for kind, name in (("outliers", "wa_outliers"), ("delay", "wa_delay_reasons")):
        df = build(kind)
        if kind == "delay":
            df = df.sort_values(["period_mature", "service", "reason_key"], kind="stable")
        df.to_parquet(C.DERIVED / f"{name}.parquet", index=False)
        print(f"saved {name}.parquet ({len(df)} rows)")
