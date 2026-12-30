"""The segmented-regression specification applied to Colorado's court-monitoring data from January 2023. The four earlier
readings for each tier (January to April 2020) are left out, because nothing between them and 2023 was extracted.
The Tier 1 values for February, March, May and June 2025 were not reissued after the state found data errors, and the break in
the series with monthly readings only falls there. Writes ../outputs/co_its_results.json."""
from __future__ import annotations
import json
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm

HERE = Path(__file__).resolve().parent
DATA = HERE.parents[1] / "data" / "derived" / "co_special_master.parquet"

TRIM_FRACTION = 0.15


def _pround(p):
    p = float(p)
    return round(p, 4) if p >= 5e-5 else float(f"{p:.1e}")


def load_series(tier: int, min_period: str = "2023-01", exclude_multi_avg: bool = False) -> pd.DataFrame:
    """Colorado series for one tier."""
    df = pd.read_parquet(DATA)
    s = df[(df.metric == "tier_wait_days_restoration") & (df.tier == tier)
           & (df.period >= min_period)].copy()
    if exclude_multi_avg:
        s = s[~s.is_multi_month_avg]
    s = s.sort_values("period").reset_index(drop=True)
    s["date"] = pd.to_datetime(s["period"] + "-01")
    s["t"] = (s.date.dt.year - s.date.dt.year.iloc[0]) * 12 + (s.date.dt.month - s.date.dt.month.iloc[0])
    return s


def seg_fit(t, y, b):
    """Segmented regression, HAC standard errors."""
    D = (t >= b).astype(float)
    tsb = np.where(t >= b, t - b, 0.0)
    X = sm.add_constant(np.column_stack([t, D, tsb]))
    return sm.OLS(y, X).fit(cov_type="HAC", cov_kwds={"maxlags": 4})


def seg_fit_ols(t, y, b):
    """The same with classical standard errors."""
    D = (t >= b).astype(float)
    tsb = np.where(t >= b, t - b, 0.0)
    X = sm.add_constant(np.column_stack([t, D, tsb]))
    return sm.OLS(y, X).fit()


def candidates(t, trim=TRIM_FRACTION, min_obs=6):
    """Candidate break months."""
    u = np.unique(t)
    n = len(u)
    k = max(min_obs, int(np.ceil(trim * n)))
    if 2 * k >= n:
        k = min_obs
    cand = u[k: n - k + 1] if n - 2 * k > 0 else u[min_obs: max(min_obs, n - min_obs)]
    return [c for c in cand if (t >= c).sum() >= min_obs and (t < c).sum() >= min_obs]


def grid_break(t, y, trim=TRIM_FRACTION, min_obs=6):
    """Break month with the smallest residual sum of squares."""
    cand = candidates(t, trim, min_obs)
    ssrs = {b: seg_fit(t, y, b).ssr for b in cand}
    best = min(ssrs, key=ssrs.get)
    return best, cand, ssrs


def sup_wald(t, y, trim=TRIM_FRACTION, min_obs=6):
    """Largest joint F over the candidate months."""
    cand = candidates(t, trim, min_obs)
    R = np.array([[0, 0, 1, 0], [0, 0, 0, 1]])
    Fs = {b: float(np.ravel(seg_fit(t, y, b).f_test(R).fvalue)[0]) for b in cand}
    q = R.shape[0]
    bmax = max(Fs, key=Fs.get)
    return {"sup_F_max_joint": round(Fs[bmax], 2),
            "sup_Wald_max_joint": round(Fs[bmax] * q, 2),
            "sup_F_break_t": float(bmax),
            "n_candidate_breaks": len(cand)}


def tdate(d: pd.DataFrame, t_val: float) -> str:
    row = d.loc[d.t == t_val]
    return row.date.iloc[0].strftime("%Y-%m") if len(row) else f"t={t_val}"


def analyze(tier: int, label: str, exclude_multi_avg: bool = False) -> dict:
    """Break search and estimates for one tier."""
    d = load_series(tier, exclude_multi_avg=exclude_multi_avg)
    t, y = d.t.values.astype(float), d.value.values.astype(float)
    b, cand, ssrs = grid_break(t, y)
    m, m_ols = seg_fit(t, y, b), seg_fit_ols(t, y, b)
    names = ["const", "pre_slope_per_mo", "level_change", "slope_change_per_mo"]
    ci = m.conf_int()
    ci_ols = m_ols.conf_int()
    coefs = {names[i]: {"est": round(float(m.params[i]), 3),
                         "ci_lo": round(float(ci[i][0]), 3), "ci_hi": round(float(ci[i][1]), 3),
                         "ci_lo_ols": round(float(ci_ols[i][0]), 3), "ci_hi_ols": round(float(ci_ols[i][1]), 3),
                         "p_HAC": _pround(m.pvalues[i]),
                         "p_OLS": _pround(m_ols.pvalues[i])} for i in range(4)}
    bdate = tdate(d, b)
    sw = sup_wald(t, y)
    sw["sup_F_break_month"] = tdate(d, sw["sup_F_break_t"])
    n_pre, n_post = int((t < b).sum()), int((t >= b).sum())
    _periods = d.period.tolist()
    _pre_end = _periods[_periods.index(bdate) - 1] if bdate in _periods and _periods.index(bdate) > 0 else bdate
    cand_lc, _n_neg = [], 0
    for c in cand:
        _lc = float(seg_fit(t, y, c).params[2])
        if _lc < 0:
            _n_neg += 1
        cand_lc.append({"break": tdate(d, c), "level_change": round(_lc, 3)})
    return {
        "series": label,
        "n_total": int(len(d)),
        "n_multi_month_avg": int(d.is_multi_month_avg.sum()),
        "period_span": f"{d.period.iloc[0]}..{d.period.iloc[-1]}",
        "break_month_detected": bdate,
        "n_pre": n_pre, "n_post": n_post,
        "pre_period": f"{d.period.iloc[0]}..{_pre_end}",
        "post_period": f"{bdate}..{d.period.iloc[-1]}",
        "level_change_at_break": coefs["level_change"],
        "slope_change_per_month": coefs["slope_change_per_mo"],
        "pre_slope_per_month": coefs["pre_slope_per_mo"],
        "const": coefs["const"],
        "sup_wald_unadjusted": sw,
        "n_candidate_breaks_grid": len(cand),
        "candidates_level_change_negative": _n_neg,
        "candidates_level_change_positive": len(cand) - _n_neg,
        "candidate_break_level_changes": cand_lc,
        "pre_mean": round(float(y[t < b].mean()), 1),
        "post_mean": round(float(y[t >= b].mean()), 1),
        "pre_max": round(float(y[t < b].max()), 1),
        "post_min_after_break": round(float(y[t >= b].min()), 1),
    }


def main():
    results = {}
    for tier, label in [(1, "CO Tier-1 (7-day deadline) wait days"),
                         (2, "CO Tier-2 (phased deadline) wait days")]:
        results[f"tier{tier}_all_readings"] = analyze(tier, label, exclude_multi_avg=False)
        results[f"tier{tier}_monthly_readings_only"] = analyze(
            tier, label + ", monthly readings only",
            exclude_multi_avg=True)

    out_path = HERE.parent / "outputs" / "co_its_results.json"
    out_path.write_text(json.dumps(results, indent=2, default=str))

    for k, r in results.items():
        print(f"\n=== {k} ===")
        print(f"  series: {r['series']}")
        print(f"  n={r['n_total']} ({r['n_multi_month_avg']} multi-month-avg), span={r['period_span']}")
        print(f"  break detected: {r['break_month_detected']} "
              f"(n_pre={r['n_pre']}, n_post={r['n_post']})")
        lc = r["level_change_at_break"]
        sc = r["slope_change_per_month"]
        print(f"  level change at break: {lc['est']} days "
              f"[{lc['ci_lo']}, {lc['ci_hi']}], p_HAC={lc['p_HAC']}, p_OLS={lc['p_OLS']}")
        print(f"  slope change/month: {sc['est']} days/mo "
              f"[{sc['ci_lo']}, {sc['ci_hi']}], p_HAC={sc['p_HAC']}, p_OLS={sc['p_OLS']}")
        print(f"  pre_mean={r['pre_mean']}d, post_mean={r['post_mean']}d, "
              f"pre_max={r['pre_max']}d, post_min_after_break={r['post_min_after_break']}d")
        sw = r["sup_wald_unadjusted"]
        print(f"  sup-Wald: {sw['sup_Wald_max_joint']} at break {sw['sup_F_break_month']} "
              f"({sw['n_candidate_breaks']} candidates searched)")
        print(f"  per-candidate level change: {r['candidates_level_change_negative']}/"
              f"{r['n_candidate_breaks_grid']} negative, {r['candidates_level_change_positive']} positive")

    print(f"\nWrote {out_path}")


if __name__ == "__main__":
    main()
