"""Case-level admission records (completions December 2024 to September 2026): how orders were completed, how long
admission took, and whether that differed by group, facility or county.

The state posts one workbook of individual cases a month. They hold no names, but they are records about individual
people, so they are not copied here: the script downloads them, checks each against the recorded checksum, deletes its
copies, and saves only summary figures. A county has its own row only if it has at least 20 admitted cases and at least
five people who waited longer than 7 days. The other counties with at least 20 cases are combined in one row. For counties
with fewer than 20 cases, only their number and their total number of cases are given. Percentages for other groups are
left out (null) where one to four people waited longer. County correlations are rounded to two decimals.

Usage: python case_records.py            Writes ../outputs/case_records.json
       CASE_RECORDS_DIR=folder python case_records.py     (uses and keeps workbooks in that folder)"""
import hashlib
import json
import os
import re
import signal
import sys
import tempfile
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
OUT = HERE.parent / "outputs" / "case_records.json"
FILES = pd.read_csv(HERE / "case_records_files.csv")
COUNTY = HERE / "county_data"
MIN_N = 20


def r(v, d=1): return round(float(v), d)


def workbooks(d):
    """Paths of the 21 workbooks in folder d, downloaded if needed, each matching its recorded checksum."""
    d.mkdir(parents=True, exist_ok=True); out = []
    for f in FILES.itertuples():
        p = d / f.filename
        if not p.exists():
            q = urllib.request.Request(f.source_url, headers={"User-Agent": "Mozilla/5.0"}); p.write_bytes(urllib.request.urlopen(q, timeout=120).read())
        if hashlib.sha256(p.read_bytes()).hexdigest() != f.sha256: raise SystemExit(f"{f.filename} does not match its recorded checksum; the state may have moved or replaced it")
        out.append(p)
    return out


def day(v):
    """A date cell: a date, or an Excel day number in the .xlsb workbooks."""
    if pd.isna(v): return pd.NaT
    try: return pd.Timestamp("1899-12-30") + pd.Timedelta(days=float(v))
    except (TypeError, ValueError): return pd.to_datetime(v, errors="coerce")


def load(p):
    """Restoration cases (Appendix C) of one workbook."""
    x = pd.ExcelFile(p); s = [n for n in x.sheet_names if "RESTORATION" in n.upper()]; s = [n for n in s if n.upper().startswith("APP. C")] or s
    raw = x.parse(s[0], header=None); h = raw.index[raw[0].astype(str).str.strip() == "OP or IP"]; assert len(h) == 1, p.name
    d = raw.iloc[h[0] + 1:].copy(); d.columns = [re.sub(r"\s+", " ", str(c)).strip() for c in raw.iloc[h[0]]]; d = d[d["OP or IP"].notna()]
    get = lambda k: d[[c for c in d.columns if c.lower().startswith(k)][0]]
    return pd.DataFrame({"case": get("courtorderid"), "signed": get("order signed").map(day), "done": get("completion date").map(day), "how": get("completion method").astype(str).str.strip(),
                         "authority": get("legal authority").astype(str), "offense": get("offense level").astype(str), "facility": get("hospital/").astype(str).str.strip(), "county": get("county").astype(str).str.strip(), "file": p.name})


def share(v, days):
    """Percent admitted within a number of days, or None if one to four people waited longer."""
    return None if 1 <= int((v > days).sum()) <= 4 else r(100 * (v <= days).mean())


def group(d, by): return {k: {"n": len(v), "median_days": r(v.median()), "within_7_pct": share(v, 7), "within_14_pct": share(v, 14)} for k, v in d.groupby(by).wait}


def main():
    for s in (signal.SIGTERM, signal.SIGHUP): signal.signal(s, lambda *_: sys.exit(1))
    if os.environ.get("CASE_RECORDS_DIR"): a = pd.concat([load(p) for p in workbooks(Path(os.environ["CASE_RECORDS_DIR"]))], ignore_index=True)
    else:
        with tempfile.TemporaryDirectory() as d: a = pd.concat([load(p) for p in workbooks(Path(d))], ignore_index=True)
    c = a.assign(o=a.done.notna()).sort_values(["o", "file"], kind="stable").drop_duplicates("case", keep="last")
    done = c[c.done.notna()].copy(); adm = done[done.how == "ADMITTED"].copy(); n, k = len(done), len(adm)
    open_ = set(a.case.dropna()) - set(done.case); last = set(a[a.file == a.file.max()].case.dropna()); gone = len(open_ - last)
    out = {"completions": {"completed": n, "admitted": k, "admitted_pct": r(100 * k / n), "other": n - k, "other_kinds": sorted(done[done.how != "ADMITTED"].how.unique()),
           "never_completed": len(open_), "still_pending_in_last_file": len(open_ & last), "not_in_last_file_without_completion": gone, "largest_nonadmission_share": {"n": n - k + gone, "of": n + gone, "pct": r(100 * (n - k + gone) / (n + gone), 2)}}}
    p = pd.read_parquet(ROOT / "data/derived/wa_trueblood_panel.parquet"); p = p[(p.stage == "restoration") & (p.setting == "inpatient") & (p.facility == "TOTAL")].set_index("period").orders_completed
    m = pd.DataFrame({"completed": done.groupby(done.done.dt.strftime("%Y-%m")).size(), "admitted": adm.groupby(adm.done.dt.strftime("%Y-%m")).size()}); m["panel"] = p.reindex(m.index); m["difference"] = m.admitted - m.panel; f = m[m.completed >= .5 * m.panel]
    out["against_monthly_table"] = {"by_month": {i: {x: int(w[x]) for x in ("admitted", "panel", "difference")} for i, w in m.iterrows()}, "full_months": len(f), "largest_difference": int(f.difference.abs().max()), "mean_difference": r(f.difference.mean(), 2), "sd_difference": r(f.difference.std()),
                                    "total_difference": int(f.difference.sum()), "months_equal": list(f.index[f.difference == 0]), "difference_from_other_dispositions_pct": r(100 * (f.completed - f.admitted).sum() / -f.difference.sum())}
    adm["wait"] = (adm.done - adm.signed).dt.days; adm = adm[adm.wait >= 0]; within = 100 * (adm.wait <= 7).mean(); adm["level"] = np.where(adm.offense.str.contains("Misdemeanor"), "misdemeanor", np.where(adm.offense.str.contains("Felony"), "felony", "other"))
    adm["type"] = np.select([adm.authority.str.contains("Misdemeanor"), adm.authority.str.contains("Second|Subsequent"), adm.authority.str.contains("Felony")], ["misdemeanor", "felony, later", "felony, first or 180-day final"], "other")
    out["wait_to_admission"] = {"n": len(adm), "dropped": k - len(adm), "median_days": r(adm.wait.median()), "within_7_pct": r(within), "within_14_pct": r(100 * (adm.wait <= 14).mean()), "by_offense": group(adm, "level"), "by_type": group(adm, "type"), "by_facility": group(adm, "facility")}
    dec = lambda col: adm[adm[col].dt.strftime("%Y-%m") == "2024-12"].wait
    out["median_wait_december_2024"] = {"by_month_of_order": {"n": len(dec("signed")), "days": r(dec("signed").median())}, "by_month_of_completion": {"n": len(dec("done")), "days": r(dec("done").median())}}
    e = adm[adm.done.dt.strftime("%Y-%m").between("2025-02", "2025-07")].wait; out["wait_by_day_feb_jul_2025"] = {"n": len(e), "pct_by_day": {**{int(i): r(100 * v) for i, v in e.value_counts(normalize=True).sort_index().items() if i <= 8}, "9 or more": r(100 * (e > 8).mean())}}
    big = adm[adm.county.map(adm.county.value_counts()) >= MIN_N]; g = {x: {"n": len(v), "median_days": r(v.median()), "within_7_pct": share(v, 7)} for x, v in big.groupby("county").wait}; real = {x: 100 * (v <= 7).mean() for x, v in big.groupby("county").wait}; hits = {x: int((big[big.county == x].wait <= 7).sum()) for x in g}
    pv = {x: stats.binomtest(hits[x], g[x]["n"], within / 100).pvalue for x in g}; o = sorted(pv, key=pv.get); holm, top = {}, 0
    for i, x in enumerate(o): top = max(top, min(1, pv[x] * (len(o) - i))); holm[x] = top
    own = [x for x in g if g[x]["n"] - hits[x] >= 5]; rest = [x for x in g if x not in own]
    out["counties"] = {"with_20_or_more": len(g), "share_of_cases_pct": r(100 * len(big) / len(adm)), "in_smaller_counties": len(adm) - len(big), "smaller_counties": int(adm.county[~adm.county.isin([*g, "Unknown", "Sovereign Nation"])].nunique()), "highest_within_7_pct": r(max(real.values())), "rows": {x: {**g[x], "p_vs_overall_holm": r(holm[x], 4) or float(f"{holm[x]:.1e}")} for x in sorted(own, key=lambda x: -g[x]["n"])},
                       "other_counties_combined": {"counties": len(rest), "n": int(sum(g[x]["n"] for x in rest)), "within_7_pct": r(100 * sum(hits[x] for x in rest) / sum(g[x]["n"] for x in rest)), "lowest_p_vs_overall_holm": r(min(holm[x] for x in rest), 2)}}
    out["county_measures"] = counties({x: {"within": real[x], "n": g[x]["n"]} for x in g})
    OUT.write_text(json.dumps(out, indent=1) + "\n"); print("wrote", OUT)


def counties(g):
    """County-level association of the within-7-day share with public county measures (25 counties, exploratory)."""
    key = lambda s: re.sub(r"\s+county.*$", "", str(s).strip().lower()); d = pd.DataFrame({"key": [key(x) for x in g], "within": [v["within"] for v in g.values()], "n": [v["n"] for v in g.values()]}).set_index("key")
    u = pd.read_excel(COUNTY / "Ruralurbancontinuumcodes2023.xlsx"); u = u[u.State == "WA"]; u = u.set_index(u.County_Name.map(key)); i = pd.read_excel(COUNTY / "Unemployment2023.xlsx", sheet_name="UnemploymentMedianIncome", header=4)
    i = i[i.State == "WA"]; i = i.set_index(i.Area_Name.map(key)); inc = sorted(c for c in i.columns if "Median_Household_Income" in str(c))[-1]
    w = json.loads((COUNTY / "acs_wa_counties_2023.json").read_text()); w = pd.DataFrame(w[1:], columns=w[0]); w = w.set_index(w.NAME.map(key))[["B03003_001E", "B03003_003E", "B02001_001E", "B02001_003E"]].astype(float)
    x = {"rural_urban_code": u.RUCC_2023, "log_population": np.log10(u.Population_2020), "median_income": pd.to_numeric(i[inc], errors="coerce"), "pct_hispanic": 100 * w.B03003_003E / w.B03003_001E, "pct_black": 100 * w.B02001_003E / w.B02001_001E}
    for c, s in x.items(): d[c] = s.reindex(d.index).astype(float)
    assert d.notna().all().all(); out = {"counties": len(d), "income_column": inc, "spearman": {c: dict(zip(("rho", "p"), (r(v, 2) for v in stats.spearmanr(d.within, d[c])))) for c in x}}
    sp, pe = (lambda q: stats.spearmanr(q.within, q.pct_hispanic)), (lambda q: stats.pearsonr(q.within, q.pct_hispanic)); z = d.drop(index=["chelan", "franklin", "yakima"]); one = [d.drop(index=k) for k in d.index]
    a, b = d.within - np.average(d.within, weights=d.n), d.pct_hispanic - np.average(d.pct_hispanic, weights=d.n); cov = a * b * d.n
    out["pct_hispanic"] = {"pearson": [r(pe(d)[0], 2), r(pe(d)[1], 3)], "without_chelan_franklin_yakima": {"spearman": [r(v, 2) for v in sp(z)], "pearson": [r(v, 2) for v in pe(z)]},
        "leaving_out_one_county": {"spearman_negative_and_not_significant": int(sum(sp(q)[0] < 0 and sp(q)[1] >= .05 for q in one)), "pearson_significant": int(sum(pe(q)[1] < .05 for q in one)), "of": len(one)},
        "share_of_weighted_covariance_from_the_three_pct": r(100 * cov[["chelan", "franklin", "yakima"]].sum() / cov.sum(), 0)}
    return out


if __name__ == "__main__":
    main()
