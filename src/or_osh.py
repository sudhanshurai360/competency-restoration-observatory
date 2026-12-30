"""Oregon: extracts waits, waitlist, admissions, beds and census from the neutral-expert and court-monitor reports.

The metrics are defined in docs/PIPELINE.md. Waits of people admitted in a month, waits of people still on the list at the
start of a month (28 January for January 2022), and waits on the last day of a month are separate metrics. PLD-*.pdf are action plans without wait data
and are skipped.

Usage: python or_osh.py"""
from __future__ import annotations
import re
from pathlib import Path
import pdfplumber, pandas as pd
import config as C
import _util

MONTHS = ["january", "february", "march", "april", "may", "june", "july",
          "august", "september", "october", "november", "december"]
MON = {m: i + 1 for i, m in enumerate(MONTHS)}
WORDNUM = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
           "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
           "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
           "nineteen": 19, "twenty": 20}

def _period(month_year: str):
    """'March 2024' to '2024-03'."""
    m = re.match(r'(\w+)\s+(\d{4})', month_year.strip())
    if not m or m.group(1).lower() not in MON:
        return None
    return f"{int(m.group(2)):04d}-{MON[m.group(1).lower()]:02d}"

def _period_md(m: int, y: int):
    """Month and year to 'YYYY-MM'."""
    return f"{y:04d}-{m:02d}"

def _prior_period(named_month: str, ref_idx: int, ref_year: int):
    """Latest month with this name, not after the reference month."""
    nm = named_month.lower()
    if nm not in MON:
        return None
    idx = MON[nm]
    yr = ref_year if idx <= ref_idx else ref_year - 1
    return _period_md(idx, yr)

def _nums_run(tokens, n, want_float):
    """First run of n numbers in a list of words."""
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
    """All values in one report."""
    sha = _util.sha12(path)
    with pdfplumber.open(path) as pdf:
        flat = re.sub(r'\s+', ' ', " ".join((pg.extract_text() or "") for pg in pdf.pages))
    rows = []

    def add(period, metric, value):
        if period and value is not None:
            rows.append(dict(state="OR", period=period, metric=metric, value=float(value),
                             report=path.name, source_sha=sha))

    for m in re.finditer(r'In\s+(\w+\s+\d{4}),?\s+OSH admitted\s+(\d+)\s+A\s*&\s*A patients'
                         r'[^.]{0,90}?with an average wait time of\s+([\d.]+)\s+days', flat, re.I):
        p = _period(m.group(1))
        add(p, "admits", m.group(2))
        add(p, "avg_wait_days", m.group(3))

    admit_stmts = [(a.start(), MON[a.group(1).lower()], int(a.group(2)))
                   for a in re.finditer(r'In\s+(\w+)\s+(\d{4}),?\s+OSH admitted', flat, re.I)
                   if a.group(1).lower() in MON]
    def _nearest_ref(pos):
        return min(admit_stmts, key=lambda s: abs(s[0] - pos)) if admit_stmts else None
    for pat in (r'\(down from\s+([\d.]+)\s+days in\s+(\w+)\)',
                r'increased from\s+(\w+)\s+\(which was at\s+([\d.]+)\s+days\)'):
        for m in re.finditer(pat, flat, re.I):
            ref = _nearest_ref(m.start())
            if not ref:
                continue
            g1, g2 = m.group(1), m.group(2)
            month, val = (g2, g1) if re.fullmatch(r'[\d.]+', g1) else (g1, g2)
            add(_prior_period(month, ref[1], ref[2]), "avg_wait_days", val)


    rd = re.search(r'(20\d\d)\.(\d\d)\.(\d\d)', path.name)
    if rd:
        report_year, report_month = int(rd.group(1)), int(rd.group(2))
        for m in re.finditer(r'waited an average of\s+([\d.]+)\s+days as of the end of\s+(\w+)', flat, re.I):
            per = _prior_period(m.group(2), report_month, report_year)
            if per and any(r["period"] == per and r["metric"] == "avg_wait_days" for r in rows):
                continue
            if per:
                add(per, "avg_wait_days", m.group(1))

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

    for m in re.finditer(r'on\s+(\d{1,2})/(\d{1,2})/(\d{2}),\s+the average time people are waiting was at\s+([\d.]+)\s+days', flat, re.I):
        yr = 2000 + int(m.group(3))
        per = _period_md(int(m.group(1)), yr)
        if any(r["period"] == per and r["metric"] == "avg_wait_days" for r in rows):
            continue
        add(per, "avg_wait_days", m.group(4))

    for m in re.finditer(r'[Aa]s of\s+(\d{1,2})/(\d{1,2})/(\d{2}),.*?average days a person waited prior to admission was\s+([\d.]+)\s+days', flat):
        yr = 2000 + int(m.group(3))
        per = _period_md(int(m.group(1)), yr)
        if any(r["period"] == per and r["metric"] == "avg_wait_days" for r in rows):
            continue
        add(per, "avg_wait_days", m.group(4))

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

    for m in re.finditer(r'(?:As of|of)\s+(\w+\s+\d{4}),?\s+(\d+)\s+(?:people|individuals)'
                         r'[^.]{0,60}?were on the waitlist', flat, re.I):
        add(_period(m.group(1)), "waitlist_count", m.group(2))

    for m in re.finditer(r'\(?(\d+)\)?\s+of the\s+(\d+)\s+admissions in\s+(\w+)\s+'
                         r'were within the 7[- ]day', flat, re.I):
        within, total, mon = int(m.group(1)), int(m.group(2)), m.group(3).lower()
        for r in rows:
            if r["metric"] == "admits" and r["value"] == total and r["period"][5:7] == f"{MON.get(mon, 0):02d}":
                add(r["period"], "pct_within_7day", round(100 * within / total, 1))
                break
    for m in re.finditer(r'In\s+(\w+\s+\d{4}),\s+(\d+)\s+of the\s+(\d+)\s+admissions were admitted within 7 days',
                         flat, re.I):
        p = _period(m.group(1)); within, total = int(m.group(2)), int(m.group(3))
        add(p, "admits", total)
        add(p, "pct_within_7day", round(100 * within / total, 1))

    aa = flat
    gi = re.search(r'Regarding individuals found GEI', flat, re.I)
    h1 = re.search(r'Regarding individuals on OSH admission list', flat, re.I)
    if h1:
        aa = flat[h1.end(): gi.start() if gi else len(flat)]
        toks = aa.split()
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
                best = {}
                for (mm, dd, yy), v in zip(dts, vals):
                    per = _period_md(mm, yy)
                    if per not in best or dd > best[per][0]:
                        best[per] = (dd, v)
                for per, (dd, v) in best.items():
                    add(per, met, v)

    cm = re.search(r'OSH Census as of', flat, re.I)
    if cm:
        nxt = re.search(r'Table\s*4', flat[cm.end():], re.I)
        region = flat[cm.end(): cm.end() + (nxt.start() if nxt else 4000)]
        for m in re.finditer(r'(\d{1,2})/(\d{1,2})/(\d{4})\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)', region):
            aa_n, total_n = int(m.group(4)), int(m.group(8))
            if total_n > aa_n:
                p = _period_md(int(m.group(1)), int(m.group(3)))
                add(p, "census_aa", aa_n)
                add(p, "census_psrb", int(m.group(5)))
                add(p, "census_civil", int(m.group(6)))
                add(p, "census_other", int(m.group(7)))
                add(p, "census_total", total_n)

    mname = "(?:" + "|".join(MONTHS) + ")"
    for m in re.finditer(rf'({mname})\s+(20\d\d)\s+(\d+)\s+\d+\s*\(', flat, re.I):
        add(_period(f"{m.group(1)} {m.group(2)}"), "orders_received", m.group(3))

    for m in re.finditer(r'OSH Bed Capacities as of\s+(\d{1,2})/(\d{1,2})/(\d{2,4})\*?.{0,400}?OSH Total\s+(\d+)\s+(\d+)', flat, re.I):
        yy = m.group(3); yr = int(yy) if len(yy) == 4 else 2000 + int(yy)
        p = _period_md(int(m.group(1)), yr)
        add(p, "beds_licensed", int(m.group(4)))
        add(p, "beds_active", int(m.group(5)))

    mc = re.search(r'OSH Census as of\s+(\d{1,2})/\d{1,2}/(\d{2,4})', flat, re.I)
    if mc:
        yy = mc.group(2); asof = _period_md(int(mc.group(1)), int(yy) if len(yy) == 4 else 2000 + int(yy))
    else:
        asof = None
    for m in re.finditer(r'fines have accrued to approximately\s+\$?([\d.]+)\s*million', flat, re.I):
        add(asof, "contempt_fines_accrued_musd", float(m.group(1)))

    for m in re.finditer(r'fines calculations total\s+\$([\d,]+(?:\.\d+)?)\s+as of their\s+\w+\s+fines report', flat, re.I):
        add(asof, "contempt_fines_accrued_musd", float(m.group(1).replace(',', '')) / 1_000_000)

    for m in re.finditer(r'Of the\s+(\d+)\s+admissions in\s+(\w+\s+\d{4}),?\s+([\d.]+)%\s+\(\d+\s+people\)\s+were admitted within the 7[- ]day', flat, re.I):
        p = _period(m.group(2))
        add(p, "admits", int(m.group(1)))
        add(p, "pct_within_7day", float(m.group(3)))

    return rows

def _report_rank(name):
    """Order of reports, oldest first."""
    md = re.search(r'(20\d\d)\.(\d\d)\.(\d\d)', name)
    if md:
        return (2, int(md.group(1) + md.group(2) + md.group(3)))
    mo = re.search(r'_(\d+)(?:st|nd|rd|th)_Neutral', name, re.I)
    if mo:
        return (1, int(mo.group(1)))
    return (0, 0)

def build() -> pd.DataFrame:
    """All reports in one table; the latest report wins."""
    rows, prov = [], {}
    for p in sorted((C.RAW / "or").glob("*.pdf")):
        if "PLD" in p.name:
            continue
        rr = parse_report(p)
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
    df = df.reset_index().rename(columns={"index": "_i"})
    df["_r"] = df["report"].map(_report_rank)
    return (df.sort_values(["_r", "_i"])
              .drop_duplicates(["period", "metric"], keep="last")
              .drop(columns=["_i", "_r"])
              .sort_values(["metric", "period"]).reset_index(drop=True))

if __name__ == "__main__":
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
