"""Colorado: extracts average waits and waitlist counts by tier from the special-master reports.

Month headers can wrap over several lines, so months are matched to cells by their position on the page. Where a report
gives both a single month and a three-month average ending in it, the average is used.

Usage: python co_special_master.py"""
from __future__ import annotations
import re
from pathlib import Path
import pdfplumber, pandas as pd
import config as C
import _util

MON = {m[:3]: i + 1 for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
MONTH_TOK = re.compile(r'(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s*(\d{4})?', re.I)
TIER_ROW = re.compile(r'^\s*Tier\s*([12])\s+(.+)$', re.I)
VAL = re.compile(r'(N/?A|[\d]+(?:\.\d+)?)')
RECENT_WAIT_RE = re.compile(
    r'^([A-Za-z]+)\s+(\d{4})\s+(\d+)\s+(\d+)\s+([\d.]+)\s+([\d.]+)\s+(\d+)\*{0,3}\s+(\d+)\*{0,3}\s*$')

_MONTH_WORD = re.compile(r'^(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?[-–—]?$', re.I)
_YEAR_WORD = re.compile(r'^(\d{4}(?:/\d{2})?|\d{2})$')
_CELL_WORD = re.compile(r'^-?[\d.,]+\*{0,3}$|^N/?A\*{0,3}$', re.I)

def _header_periods_for_row(words, anchor_top, anchor_end_x, n_expected=None, exclude_tops=()):
    """Months above the cells of a table row, and whether each covers more than one month."""
    row_words = [w2 for w2 in words if abs(w2['top'] - anchor_top) < 2]
    cells = sorted((w2 for w2 in row_words if w2['x0'] > anchor_end_x and _CELL_WORD.match(w2['text'])),
                   key=lambda w2: w2['x0'])
    if n_expected is not None:
        cells = cells[:n_expected]
    if not cells:
        return None, None
    band = [w2 for w2 in words if anchor_top - 60 <= w2['top'] < anchor_top - 1 and w2['x0'] > 100
            and not any(abs(w2['top'] - t) < 2 for t in exclude_tops)]
    periods = []
    is_range = []
    cell_x0s = [c['x0'] for c in cells]
    assigned = [[] for _ in cells]
    for w2 in band:
        idx = min(range(len(cell_x0s)), key=lambda i: abs(cell_x0s[i] - w2['x0']))
        if abs(cell_x0s[idx] - w2['x0']) < 45:
            assigned[idx].append(w2)
    for c, near_words in zip(cells, assigned):
        near = sorted(near_words, key=lambda w2: (w2['top'], w2['x0']))
        months = [w2['text'] for w2 in near if _MONTH_WORD.match(w2['text'])]
        years = [w2['text'] for w2 in near if _YEAR_WORD.match(w2['text'])]
        if not months or not years:
            periods.append(None)
            is_range.append(False)
            continue
        mon = months[-1][:3].lower()
        y = years[-1]
        if '/' in y:
            first_mon = MON[months[0][:3].lower()] if len(months) > 1 else None
            if first_mon is not None and first_mon <= MON[mon]:
                yr = int(y.split('/')[0])
            else:
                yr = 2000 + int(y.split('/')[1])
        else:
            yr = int(y) if len(y) == 4 else 2000 + int(y)
        periods.append(f"{yr:04d}-{MON[mon]:02d}")
        distinct_months = {m[:3].lower() for m in months}
        is_range.append(len(distinct_months) >= 2)
    return periods, is_range

def _combined_row_periods(words):
    """Months of the waitlist table, from its 'Combined' row."""
    for w in words:
        if w['text'] != 'Combined':
            continue
        periods, is_range = _header_periods_for_row(words, w['top'], w['x1'])
        if periods and all(periods):
            return periods, is_range
    return None, None

_TIER_WORD_COMBINED = re.compile(r'^Tier\s*([12])$', re.I)

def _tier_word_anchors(words):
    """Positions of the 'Tier 1' and 'Tier 2' row labels."""
    anchors = []
    ws = sorted(words, key=lambda w: (w['top'], w['x0']))
    def _is_row(top, end_x):
        following = sorted((w2 for w2 in ws if abs(w2['top'] - top) < 2 and w2['x0'] > end_x),
                            key=lambda w2: w2['x0'])
        return bool(following) and _CELL_WORD.match(following[0]['text'])
    for i, w in enumerate(ws):
        m = _TIER_WORD_COMBINED.match(w['text'])
        if m:
            if _is_row(w['top'], w['x1']):
                anchors.append((w['top'], w['x1'], int(m.group(1))))
            continue
        if w['text'] == 'Tier':
            for w2 in ws[i + 1:i + 3]:
                if abs(w2['top'] - w['top']) < 2 and w2['text'] in ('1', '2') and 0 <= w2['x0'] - w['x1'] < 20:
                    if _is_row(w['top'], w2['x1']):
                        anchors.append((w['top'], w2['x1'], int(w2['text'])))
                    break
    return anchors

def _parse_period_header(line: str):
    """Months named in a header line."""
    toks = MONTH_TOK.findall(line)
    if not toks:
        return []
    periods = []
    for mon, y in toks:
        periods.append(f"{int(y):04d}-{MON[mon[:3].lower()]:02d}" if y else None)
    return periods

def _isna(c): return c.upper().replace("/", "") == "NA"

def parse_report(path: Path) -> list[dict]:
    """All values in one report."""
    sha = _util.sha12(path)
    with pdfplumber.open(path) as pdf:
        pages = [(pg.extract_text() or "", pg.extract_words()) for pg in pdf.pages]
    _pos_pairs = [_combined_row_periods(words) for _, words in pages]
    positional_axis = [p for p, _ in _pos_pairs]
    positional_is_range = [r for _, r in _pos_pairs]
    tier_anchors = [_tier_word_anchors(words) for _, words in pages]
    anchor_cursor = [0] * len(pages)
    raw = []
    for page_idx, (text, words) in enumerate(pages):
        lines = text.split("\n")
        for i, ln in enumerate(lines):
            mt = TIER_ROW.match(ln)
            if not mt:
                continue
            tier = int(mt.group(1))
            rest = mt.group(2)

            if "tier" in rest.lower():
                continue
            rest_no_dead = re.split(r'\d+\s*days', rest)[0]
            cells = VAL.findall(rest_no_dead)
            if not cells:
                continue
            has_star = "*" in rest_no_dead
            header = next((lines[j] for j in range(i - 1, max(i - 6, -1), -1)
                           if len(MONTH_TOK.findall(lines[j])) >= 2), "")
            periods = _parse_period_header(header)
            ctx = " ".join(lines[max(0, i - 22):i]).lower()
            has_decimal = any("." in c for c in cells)
            wait_ctx = "wait time" in ctx or "average wait" in ctx
            list_ctx = "waitlist" in ctx or "number of" in ctx or "individuals on" in ctx
            if wait_ctx and not list_ctx:        metric = "tier_wait_days_restoration"
            elif list_ctx and not wait_ctx:      metric = "tier_waitlist_count"
            elif has_decimal:                    metric = "tier_wait_days_restoration"
            elif all(_isna(c) or "." not in c for c in cells): metric = "tier_waitlist_count"
            else:                                continue

            word_top = word_x1 = None
            anchors = tier_anchors[page_idx]
            while anchor_cursor[page_idx] < len(anchors):
                a_top, a_x1, a_tier = anchors[anchor_cursor[page_idx]]
                anchor_cursor[page_idx] += 1
                if a_tier == tier:
                    word_top, word_x1 = a_top, a_x1
                    break

            verified = False
            if word_top is not None:
                anchor_cells = [w2['text'].rstrip('*')
                                 for w2 in sorted((w2 for w2 in words
                                                    if abs(w2['top'] - word_top) < 2 and w2['x0'] > word_x1
                                                    and _CELL_WORD.match(w2['text'])),
                                                   key=lambda w2: w2['x0'])[:len(cells)]]
                verified = ([c.replace(',', '') for c in anchor_cells] == [c.replace(',', '') for c in cells])
                if not verified:
                    word_top = word_x1 = None
            if not verified:
                continue

            other_tops = [a_top for a_top, _, _ in tier_anchors[page_idx] if word_top is None or abs(a_top - word_top) >= 2]
            word_periods, word_is_range = (_header_periods_for_row(words, word_top, word_x1, n_expected=len(cells),
                                                                     exclude_tops=other_tops)
                                            if word_top is not None else (None, None))
            raw.append(dict(tier=tier, metric=metric, cells=cells, periods=periods, word_is_range=word_is_range,
                             word_periods=word_periods, page=page_idx, has_star=has_star))

    for r in raw:
        if r["metric"] == "tier_waitlist_count":
            pos = positional_axis[r["page"]]
            r["is_range"] = [False] * len(r["cells"])
            if pos and len(pos) == len(r["cells"]):
                r["periods"] = pos
                r["is_range"] = positional_is_range[r["page"]]

    count_periods = {}
    for r in raw:
        if r["metric"] == "tier_waitlist_count":
            cp = [p for p, c in zip(r["periods"], r["cells"]) if p and not _isna(c)]
            if cp:
                count_periods[r["tier"]] = cp

    sibling_wp = {}
    for r in raw:
        if r["metric"] == "tier_wait_days_restoration":
            wp, wir = r.get("word_periods"), r.get("word_is_range")
            if wp and len(wp) == len(r["cells"]) and all(wp):
                sibling_wp[(r["page"], r["has_star"], len(r["cells"]))] = (wp, wir)

    rows = []
    def emit(period, tier, metric, value, has_star, pdf_page, is_multi_month_avg=None):
        if metric == "tier_waitlist_count" and float(value) != int(float(value)):
            return
        rows.append(dict(state="CO", period=period, tier=tier, metric=metric,
                         value=float(value), report=path.name, source_sha=sha, has_star=has_star,
                         pdf_page=pdf_page, is_multi_month_avg=is_multi_month_avg))
    for r in raw:
        if r["metric"] != "tier_wait_days_restoration":
            is_range = r.get("is_range") or [False] * len(r["cells"])
            for p, c, rng in zip(r["periods"], r["cells"], is_range):
                if r["metric"] == "tier_waitlist_count" and rng:
                    continue
                if p and not _isna(c):
                    emit(p, r["tier"], r["metric"], c, r["has_star"], r["page"] + 1, is_multi_month_avg=False)
            continue
        data = [c for c in r["cells"] if not _isna(c)]
        wp = r.get("word_periods")
        wir = r.get("word_is_range")
        if wp and len(wp) == len(r["cells"]) and all(wp):
            use = [p for p, c in zip(wp, r["cells"]) if not _isna(c)]
            rngs = ([rng for rng, c in zip(wir, r["cells"]) if not _isna(c)]
                    if wir and len(wir) == len(r["cells"]) else [None] * len(use))
        elif wp and len(wp) == len(r["cells"]) and any(wp):
            data = [c for p, c in zip(wp, r["cells"]) if not _isna(c) and p]
            use = [p for p, c in zip(wp, r["cells"]) if not _isna(c) and p]
            rngs = ([rng for p, rng, c in zip(wp, wir, r["cells"]) if not _isna(c) and p]
                    if wir and len(wir) == len(r["cells"]) else [None] * len(use))
        elif r["periods"] and len(r["periods"]) == len(r["cells"]) and all(r["periods"]):
            use = [p for p, c in zip(r["periods"], r["cells"]) if not _isna(c)]
            rngs = [False] * len(use)
        elif (r["page"], r["has_star"], len(r["cells"])) in sibling_wp:
            wp2, wir2 = sibling_wp[(r["page"], r["has_star"], len(r["cells"]))]
            use = [p for p, c in zip(wp2, r["cells"]) if not _isna(c)]
            rngs = ([rng for rng, c in zip(wir2, r["cells"]) if not _isna(c)]
                    if wir2 and len(wir2) == len(r["cells"]) else [None] * len(use))
        elif r["tier"] in count_periods:
            cp = count_periods[r["tier"]]
            use = cp[-len(data):] if len(cp) >= len(data) else cp
            data = data[-len(use):]
            rngs = [None] * len(use)
        else:
            continue
        for p, v, rng in zip(use, data, rngs):
            emit(p, r["tier"], r["metric"], v, r["has_star"], r["page"] + 1, is_multi_month_avg=rng)

    covered = {(r["period"], r["tier"]) for r in rows if r["metric"] == "tier_wait_days_restoration"}
    for page_idx, (text, words) in enumerate(pages):
        for ln in text.split("\n"):
            m = RECENT_WAIT_RE.match(ln.strip())
            if not m:
                continue
            mon = m.group(1)[:3].lower()
            if mon not in MON:
                continue
            period = f"{int(m.group(2)):04d}-{MON[mon]:02d}"
            for tier, days in ((1, m.group(5)), (2, m.group(6))):
                if (period, tier) in covered:
                    continue
                emit(period, tier, "tier_wait_days_restoration", days, False, page_idx + 1,
                     is_multi_month_avg=False)
                covered.add((period, tier))
    return rows

def _ocr_sm_2024_11_28(path: Path, sha: str) -> list[dict]:
    """Read pages 11 and 14 of this report by OCR; their font has no usable text."""
    import pytesseract
    out = []
    with pdfplumber.open(path) as pdf:
        page = pdf.pages[13]
        text = pytesseract.image_to_string(page.to_image(resolution=400).original, config="--psm 6")
    for tier in (1, 2):
        m = re.search(rf'Tier\s*{tier}\s+N/?A\s+[\d.]+\s+(\d+)\s+(\d+)\s+(\d+)', text, re.I)
        if not m:
            continue
        for period, val in (("2024-08", m.group(1)), ("2024-09", m.group(2)), ("2024-10", m.group(3))):
            out.append(dict(state="CO", period=period, tier=tier, metric="tier_waitlist_count",
                             value=float(val), report=path.name, source_sha=sha, has_star=False,
                             pdf_page=14, is_multi_month_avg=False))

    with pdfplumber.open(path) as pdf:
        page = pdf.pages[10]
        text2 = pytesseract.image_to_string(page.to_image(resolution=400).original, config="--psm 6")
    for ln in text2.split("\n"):
        m = RECENT_WAIT_RE.match(ln.strip())
        if not m:
            continue
        mon = m.group(1)[:3].lower()
        if mon not in MON:
            continue
        period = f"{int(m.group(2)):04d}-{MON[mon]:02d}"
        for tier, days in ((1, m.group(5)), (2, m.group(6))):
            out.append(dict(state="CO", period=period, tier=tier, metric="tier_wait_days_restoration",
                             value=float(days), report=path.name, source_sha=sha, has_star=False,
                             pdf_page=11, is_multi_month_avg=False))
    return out

def build() -> pd.DataFrame:
    """All reports in one table."""
    rows = []
    for p in sorted((C.RAW / "co").glob("sm_*.pdf")):
        rr = parse_report(p)
        if not rr and p.name == "sm_2024-11-28.pdf":
            rr = _ocr_sm_2024_11_28(p, _util.sha12(p))
            if rr:
                print(f"  [ocr] {p.name}: {len(rr)} Tier datapoints (pages 11 & 14, unreadable font)")
                rows += rr
                continue
        if not rr:
            with pdfplumber.open(p) as _pdf:
                _txt = "\n".join((pg.extract_text() or "") for pg in _pdf.pages)
            cause = "unreadable font" if "(cid:" in _txt[:2000] else "no table by tier in this document"
            print(f"  [WARN] {p.name}: 0 Tier datapoints -- {cause}")
            continue
        print(f"  [ok] {p.name}: {len(rr)} Tier datapoints")
        rows += rr
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    # The 2025-04 cell reads 52.06: the value is 52.0 and the 6 is a footnote number.
    _glued = (df.metric == "tier_wait_days_restoration") & (df.tier == 1) & \
             (df.period == "2025-04") & (df.value == 52.06)
    if _glued.any():
        df.loc[_glued, "value"] = 52.0
    for (period, tier, metric), g in df.groupby(["period", "tier", "metric"]):
        vals = g["value"].unique()
        if len(vals) > 1:
            detail = ", ".join(f"{v} ({r})" for v, r in zip(g["value"], g["report"]))
            print(f"  [conflict] ({period}, tier{tier}, {metric}): {detail}")
    df = df.sort_values(["period", "tier", "metric", "has_star", "report"],
                         ascending=[True, True, True, True, False])
    return (df.drop_duplicates(["period", "tier", "metric"])
              .drop(columns="has_star")
              .sort_values(["metric", "tier", "period"]))

if __name__ == "__main__":
    df = build()
    out = C.DERIVED / "co_special_master.parquet"
    df.to_parquet(out, index=False)
    print(f"\nsaved {out} ({len(df)} rows)\n")
    print(df.to_string(index=False))
