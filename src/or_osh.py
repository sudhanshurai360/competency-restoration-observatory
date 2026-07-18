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

FLOW vs STOCK is kept STRICTLY separate: avg_wait_days (flow, for the admitted cohort) is
NOT the same as waitlist_stock_avg_days (snapshot wait of those still waiting). Likewise
waitlist_count (prose, END-of-month, e.g. Aug-2025=34) differs from waitlist_stock (Table-1
1st-of-month snapshot, e.g. 8/1/25=33) — both are honest, different timepoints.

NOTE: PLD-*.pdf are compliance ACTION PLANS (benchmark target dates, no measured wait data)
-> skipped. Long-trend "Figure" dashboards are chart IMAGES, but every number we use here
is also present as TEXT in Tables 1/3/4 + the narrative, so nothing is lost to OCR.

Files: data/raw/or/*.pdf (oregon.gov/oha/OSH/reports/). Decree threshold = 7 days.

============================ BUILD STATUS NOTE (2026-06) ============================
SOURCES: 7 reports parsed (2 Court-Monitor 2025.09/2025.12 + Pinals 9th/10th/11th; 7th = 0
data, narrative only). 9th Pinals (Oregon_Mink-Bowman_9th_...pdf) was fetched fresh via the
oregon.gov URL pattern (8th/5th 404'd). PLD-*.pdf skipped = benchmark ACTION PLANS, no data.
OUTPUT: 99 rows, 9 metrics, all 9 anchors PASS.
  waitlist_stock / _avg_days  12 pts  2022-01..2025-11  (Table-1 1st-of-month snapshots) <- SPINE
  orders_received             43 pts  2022-04..2025-10  (monthly demand, Table 4)
  census_aa / census_total    10 pts  2022-09..2025-11  (Table 3)
  avg_wait_days (FLOW)          5 pts  2025-03..2025-11  (decree-relevant; only 2025)
  admits                        4 pts  2024-04..2025-11
  pct_within_7day               2 pts  2024-04, 2025-08
  waitlist_count                1 pt   2025-08 (prose end-of-month anchor; kept intact)
TRAJECTORY = CONTRAST / BACKSLIDING. Crisis(2022)->near-compliance(2023-24, stock avg 3.5d,
90.6% within-7 in Apr-2024)->relapse under order surge + June-2025 contempt: FLOW avg_wait
25.4(Mar)->20.7(Apr)->9.7(Jul)->10.2(Aug)->RISING 19.1(Nov), 22.7 by 12/3/25. Stock waitlist
33(8/1)->54(11/1). So: decree+contempt yet waits RISING again = sparse contrast case.
VERDICT: NOT a clean 2nd ITS on the decree-relevant FLOW metric (avg_wait only 2025, 5 pts).
But the STOCK waitlist + avg-days-waiting is a genuine ~4yr/12-pt series -> usable as (b) a
sparse CONTRAST case and as a stock-based ITS around the 7/2023 compliance achievement.
LOCKED/UNAVAILABLE: long-trend "Figure 1/3/4" dashboards are chart IMAGES (but every number
used here also appears as TEXT, so nothing lost). State Library weekly-census nodes
(digitalcollections.library.oregon.gov/nodes/view/{ID}) are browsable & reference weekly A&A
census PDFs, but /nodes/download/{ID} returns an HTML viewer wrapper to scripts -> a true
weekly stock series needs a browser-driven fetch (deferred, feasible). 7th-report compliance
window (265/273 within-7, 7/20-10/15/23 = 97%) spans 3 months -> not coded to a single month.
Re-run:  python src/or_osh.py   (cwd = src/, or set PYTHONPATH to src)
====================================================================================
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
    df = build()
    out = C.DERIVED / "or_osh.parquet"
    df.to_parquet(out, index=False)
    print(f"\nsaved {out} ({len(df)} rows)\n")
    with pd.option_context("display.max_rows", None):
        print(df.to_string(index=False))

    def g(period):
        return df[df.period == period].set_index("metric")["value"].to_dict()

    print("\n=== ANCHOR CHECKS ===")
    aug = g("2025-08")
    checks = [
        ("Aug-2025 admits=107",            abs(aug.get("admits", 0) - 107) < 1,            aug.get("admits")),
        ("Aug-2025 avg_wait=10.2d (flow)", abs(aug.get("avg_wait_days", 0) - 10.2) < 0.1,  aug.get("avg_wait_days")),
        ("Aug-2025 waitlist_count=34",     abs(aug.get("waitlist_count", 0) - 34) < 1,     aug.get("waitlist_count")),
        ("Aug-2025 pct_within_7day=7.5",   abs(aug.get("pct_within_7day", 0) - 7.5) < 0.2, aug.get("pct_within_7day")),
        ("Nov-2025 avg_wait=19.1d (flow)", abs(g("2025-11").get("avg_wait_days", 0) - 19.1) < 0.1, g("2025-11").get("avg_wait_days")),
        ("baseline May-2022 stock~67",     abs(g("2022-05").get("waitlist_stock", 0) - 67) < 1, g("2022-05").get("waitlist_stock")),
        ("baseline May-2022 avg~16.2d",    abs(g("2022-05").get("waitlist_stock_avg_days", 0) - 16.2) < 0.1, g("2022-05").get("waitlist_stock_avg_days")),
        ("Apr-2025 admits=128",            abs(g("2025-04").get("admits", 0) - 128) < 1,   g("2025-04").get("admits")),
        ("Apr-2024 within7=90.6%",         abs(g("2024-04").get("pct_within_7day", 0) - 90.6) < 0.2, g("2024-04").get("pct_within_7day")),
        # --- enrichment 2026-07-11 (all verified against the source PDFs) ---
        ("2022-01 stock=93 (collision fix)",  abs(g("2022-01").get("waitlist_stock", 0) - 93) < 1, g("2022-01").get("waitlist_stock")),
        ("2025-10 orders=100 (dedup fix)",    abs(g("2025-10").get("orders_received", 0) - 100) < 1, g("2025-10").get("orders_received")),
        ("Nov-2023 admits=108 (recovered)",   abs(g("2023-11").get("admits", 0) - 108) < 1, g("2023-11").get("admits")),
        ("Nov-2023 within7=93.5 (recovered)", abs(g("2023-11").get("pct_within_7day", 0) - 93.5) < 0.2, g("2023-11").get("pct_within_7day")),
        ("2025-11 beds_licensed=738",         abs(g("2025-11").get("beds_licensed", 0) - 738) < 1, g("2025-11").get("beds_licensed")),
        ("2026-03 census_civil=35",           abs(g("2026-03").get("census_civil", 0) - 35) < 1, g("2026-03").get("census_civil")),
        ("2026-03 contempt=$3.19M",           abs(g("2026-03").get("contempt_fines_accrued_musd", 0) - 3.19) < 0.01, g("2026-03").get("contempt_fines_accrued_musd")),
    ]
    ok = True
    for name, cond, got in checks:
        ok = ok and cond
        print(f"  {'PASS' if cond else 'FAIL'}  {name:32s} (got {got})")
    print(f"  OVERALL: {'PASS' if ok else 'NEEDS REVIEW'}")

    print("\n=== SERIES COVERAGE ===")
    for met in sorted(df.metric.unique()):
        s = df[df.metric == met]
        print(f"  {met:24s} n={len(s):2d}  span {s.period.min()}..{s.period.max()}")
