"""Further checks: second break, long waits, capacity and demand, delay reasons, the Bed Management System change,
and the difference between restoration and jail evaluation. Run after its_analysis.py.
Writes ../outputs/further_checks_results.json."""
from __future__ import annotations
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import fisher_exact

sys.path.insert(0, str(Path(__file__).resolve().parent))
import its_analysis as ITS

_here = Path(__file__).resolve().parent
REPO = _here.parent.parent

PANEL = REPO / "data" / "derived" / "wa_trueblood_panel.parquet"
DELAY = REPO / "data" / "derived" / "wa_delay_reasons.parquet"
OUTLIERS = REPO / "data" / "derived" / "wa_outliers.parquet"
BMS_ATTR = _here.parent / "outputs" / "bms_attribution.json"

def _results_dir() -> Path:
    """Folder for results."""
    here = Path(__file__).resolve().parent
    return (here.parent / "outputs") if here.name == "code" else here


def _series(stage, setting, facility="TOTAL"):
    """Monthly series for one service, setting and facility."""
    p = pd.read_parquet(PANEL)
    g = p[(p.stage == stage) & (p.setting == setting) & (p.facility == facility)].copy()
    return g.sort_values("period").reset_index(drop=True)


def yearly_median_by_service() -> dict:
    """Yearly median days by service, against each service's own deadline."""
    out = {}
    for lbl, (st, se, dl) in {
        "jail_eval_14d": ("evaluation", "jail", 14),
        "inpatient_eval_7d": ("evaluation", "inpatient", 7),
        "restoration_7d": ("restoration", "inpatient", 7),
    }.items():
        g = _series(st, se)
        g["yr"] = g.period.str[:4]
        yearly = g.groupby("yr")["median_days_to_completion"].median().round(1).to_dict()
        last12 = g.sort_values("period").tail(12)["median_days_to_completion"].median()
        out[lbl] = {
            "deadline_days": dl,
            "yearly_median": yearly,
            "last_12mo_median": round(float(last12), 1),
            "last_12mo_pct_of_deadline": round(float(last12 / dl * 100), 1),
        }
    return out


def ocrp_analysis(search_break: str) -> dict:
    """Outpatient restoration program, which starts in August 2020. In fisher_exact_2x2 the inpatient count before April 2024 starts in
January 2018."""
    p = pd.read_parquet(PANEL)
    o = p[(p.facility == "OCRP") & (p.stage == "restoration") & (p.setting == "outpatient")].copy()
    pre = o[o.period < search_break]
    post = o[o.period >= search_break]
    n_pre = int(pre.orders_completed.sum())
    n_post = int(post.orders_completed.sum())
    w_pre = float((pre.pct_within_deadline * pre.orders_completed).sum())
    w_post = float((post.pct_within_deadline * post.orders_completed).sum())

    total_ocrp = int(o.orders_completed.sum())
    tot = p[(p.facility == "TOTAL") & (p.stage == "restoration") & (p.setting == "inpatient")]
    total_inpatient_TOTAL_row = int(tot.orders_completed.sum())

    tot_pre = int(tot[tot.period < search_break].orders_completed.sum())
    tot_post = int(tot[tot.period >= search_break].orders_completed.sum())
    a, b_ = n_pre, n_post
    c, d_ = tot_pre, tot_post
    _, pval = fisher_exact([[a, b_], [c, d_]])

    comp_pre, comp_post = round(w_pre / 100), round(w_post / 100)
    noncomp_pre, noncomp_post = n_pre - comp_pre, n_post - comp_post
    own_rate_table = [[comp_pre, comp_post], [noncomp_pre, noncomp_post]]
    _, own_rate_p = fisher_exact(own_rate_table)
    return {
        "fisher_own_rate_2x2": own_rate_table, "fisher_p_own_rate": round(float(own_rate_p), 3),
        "window": {"pre_first_period": str(pre.period.min()), "pre_last_period": str(pre.period.max()),
                   "post_first_period": str(post.period.min()), "post_last_period": str(post.period.max())},
        "pre_months_with_data": int(len(pre)), "post_months_with_data": int(len(post)),
        "pre_completions": int(n_pre), "post_completions": int(n_post),
        "pre_pct_within_person_weighted": round(float(w_pre / n_pre), 1) if n_pre else None,
        "post_pct_within_person_weighted": round(float(w_post / n_post), 1) if n_post else None,
        "pre_pct_within_month_averaged": round(float(pre.pct_within_deadline.mean()), 1),
        "post_pct_within_month_averaged": round(float(post.pct_within_deadline.mean()), 1),
        "fisher_exact_2x2": [[a, b_], [c, d_]], "fisher_p": round(float(pval), 4),
        "significant_at_05": bool(pval < 0.05),
        "total_ocrp_completions_full_panel": total_ocrp,
        "total_inpatient_completions_TOTAL_row": total_inpatient_TOTAL_row,
        "sum_of_WSH_ESH_RTF_rows": int(p[p.facility.isin(["WSH", "ESH", "RTF"]) & (p.stage == "restoration")
                                         & (p.setting == "inpatient")].orders_completed.sum()),
        "enrollment_note": ("Counts here are completions, not people enrolled."),
    }


def second_break(search_break: str, reps: int = 250) -> dict:
    """Search for a second break after April 2024."""
    g = ITS.series()
    full = g[g.period >= search_break].copy().reset_index(drop=True)
    full["date"] = pd.to_datetime(full["period"] + "-01")
    full["t"] = (full.date.dt.year - full.date.dt.year.min()) * 12 + \
                (full.date.dt.month - full.date.dt.month.iloc[0])
    d = full.dropna(subset=["comp"]).reset_index(drop=True)
    t, y = d.t.values.astype(float), d.comp.values.astype(float)

    def _tdate(tv):
        s = d.loc[d.t == tv, "period"]
        return s.iloc[0] if len(s) else f"t={tv}"

    sw = ITS.sup_wald(t, y, min_obs=5, t_to_period=_tdate)
    b_ssr, b_f = sw["minSSR_break_t"], sw["sup_F_break_t"]

    def _lvl(b):
        m = ITS.seg_fit(t, y, b)
        return round(float(m.params[2]), 2), ITS._pround(m.pvalues[2])

    lvl_ssr, p_ssr_naive = _lvl(b_ssr)
    lvl_supf = round(sw["level_change_at_sup_F_break"], 2)
    p_supf_naive = sw["level_change_p_at_sup_F_break"]
    p_supf_ols = sw["level_change_p_at_sup_F_break_OLS"]
    slope_supf = round(sw["slope_change_at_sup_F_break"], 4)
    p_supf_slope_ols = sw["slope_change_p_at_sup_F_break_OLS"]
    R = np.array([[0, 0, 1, 0], [0, 0, 0, 1]])
    observed_wald = float(np.ravel(ITS.seg_fit(t, y, b_f).f_test(R).fvalue)[0]) * 2
    crit = ITS.sup_wald_critical(t, y, observed_wald, reps=reps, min_obs=5)
    return {
        "subsample": f"{d.period.iloc[0]}..{d.period.iloc[-1]} ({len(d)} months, from the April 2024 break)",
        "minSSR_break": _tdate(b_ssr), "minSSR_level_change_pp": lvl_ssr,
        "minSSR_p_unadjusted": p_ssr_naive,
        "supF_argmax_break": _tdate(b_f), "supF_argmax_wald": round(observed_wald, 1),
        "supF_level_change_pp": lvl_supf,
        "supF_level_change_p_OLS": p_supf_ols,
        "supF_slope_change_pp": slope_supf,
        "supF_slope_change_p_OLS": p_supf_slope_ols,
        "supF_p_unadjusted": p_supf_naive,
        "criteria_agree": bool(b_ssr == b_f),
        "search_adjusted_null": crit,
        "post_break_mean_pct": round(float(y.mean()), 1),
        "post_break_min_pct": round(float(y.min()), 1),
        "last_12mo_mean_pct": round(float(y[-12:].mean()), 1) if len(y) >= 12 else None,


    }


def tail_summary(search_break: str) -> dict:
    """Long-wait counts and longest waits."""
    o = pd.read_parquet(OUTLIERS)
    rest = o[o.service == "restoration_inpatient"].set_index("period_mature")["n_spans"].sort_index()
    maxd = o[o.service == "restoration_inpatient"].set_index("period_mature")["max_days"].sort_index()
    post = rest[rest.index >= search_break]
    nonzero = {m: {"n_spans": int(v), "max_days": (None if pd.isna(maxd.get(m)) else float(maxd.get(m)))}
               for m, v in post.items() if v > 0}
    zero_months = [m for m, v in post.items() if v == 0]
    first_zero_at_or_after_break = min(zero_months) if zero_months else None
    most_recent_nonzero = max(nonzero) if nonzero else None
    peak_period = str(rest.idxmax())
    peak_n = int(rest.max())
    peak_max_days = None if pd.isna(maxd.get(peak_period)) else float(maxd.get(peak_period))
    post_break_mean_n_spans = float(post.mean()) if len(post) else None
    pct_fall = (round((peak_n - post_break_mean_n_spans) / peak_n * 100, 1)
                     if post_break_mean_n_spans is not None else None)
    n_2023_11 = int(rest.get("2023-11", 0))
    n_2023_12 = int(rest.get("2023-12", 0))
    out = {
        "search_break": search_break,
        "post_break_months": int(len(post)),
        "post_break_nonzero_months": nonzero,
        "post_break_zero_months_count": int(len(zero_months)),
        "first_zero_month_within_post_break_window": first_zero_at_or_after_break,
        "most_recent_period_in_outliers": str(rest.index.max()) if len(rest) else None,
        "most_recent_nonzero_period": most_recent_nonzero,
        "most_recent_nonzero_n_spans": (nonzero[most_recent_nonzero]["n_spans"]
                                         if most_recent_nonzero else None),
        "most_recent_nonzero_max_days": (nonzero[most_recent_nonzero]["max_days"]
                                          if most_recent_nonzero else None),
        "peak_period": peak_period, "peak_n_spans": peak_n, "peak_max_days": peak_max_days,
        "post_break_mean_n_spans": (round(post_break_mean_n_spans, 2)
                                     if post_break_mean_n_spans is not None else None),
        "pct_fall_from_peak": pct_fall,
        "long_waits_2023_11": n_2023_11, "long_waits_2023_12": n_2023_12,
    }
    return out


def net_flow(search_break: str) -> dict:
    """Orders signed minus orders completed."""
    p = pd.read_parquet(PANEL)
    dp = p[(p.stage == "restoration") & (p.setting == "inpatient") & (p.facility == "TOTAL")]
    m = (dp.groupby("period")
           .agg(signed=("orders_signed", "sum"), completed=("orders_completed", "sum"))
           .sort_index())
    cum = (m["signed"] - m["completed"]).cumsum()

    o = pd.read_parquet(OUTLIERS)
    spans = (o[o.service == "restoration_inpatient"]
             .set_index("period_mature")["n_spans"].sort_index())

    common = sorted(set(cum.index) & set(spans.index))
    a = cum.reindex(common).astype(float)
    b = spans.reindex(common).astype(float)
    msk = a.notna() & b.notna()
    corr = float(np.corrcoef(a[msk].values, b[msk].values)[0, 1])

    post = m[m.index >= search_break]
    post_ratio = float(post["completed"].sum() / post["signed"].sum())


    return {
        "corr_cum_netflow_vs_backlog_spans": round(corr, 2),
        "n_overlapping_months": int(msk.sum()),
        "postbreak_completed_over_signed": round(post_ratio, 2),
        "level_note": ("The cumulative level depends on the starting month, so only the correlation and the ratio are "
            "reported."),
    }


def rtf_share() -> dict:
    """Share of completions at residential treatment facilities."""
    p = pd.read_parquet(PANEL)
    r = p[(p.stage == "restoration") & (p.setting == "inpatient") & (p.facility != "TOTAL")].copy()
    r["yr"] = r.period.str[:4]
    counts = r.pivot_table(index="yr", columns="facility", values="orders_completed", aggfunc="sum")
    share = (counts.div(counts.sum(axis=1), axis=0) * 100).round(1)
    peak, recent = float(share["RTF"].max()), float(share["RTF"].iloc[-1])
    wsh_years_present = sorted(int(y) for y in share["WSH"].dropna().index)
    wsh_full_years = wsh_years_present[:-1] if len(wsh_years_present) > 1 else wsh_years_present
    wsh_recent_years = wsh_full_years[-3:] if len(wsh_full_years) >= 3 else wsh_full_years
    wsh_recent_vals = [float(share.loc[str(y), "WSH"]) for y in wsh_recent_years]
    wsh_recent_min, wsh_recent_max = min(wsh_recent_vals), max(wsh_recent_vals)
    return {"completions_by_year": counts.fillna(0).astype(int).to_dict(),
            "share_pct_by_year": share.to_dict(),
            "rtf_share_peak_to_recent": {"peak": peak, "recent": recent},
            "wsh_share_recent_years": wsh_recent_years,
            "wsh_share_recent_range": {"min": wsh_recent_min, "max": wsh_recent_max}}


def bed_availability_delays(search_break: str) -> dict:
    """Share of delays the state attributed to bed availability."""
    d = pd.read_parquet(DELAY)
    rest = d[d.service == "restoration_inpatient"]
    bed = rest[rest.reason_key == "bedavailability"].groupby("period_mature")["n"].sum()
    unk = rest[rest.reason_key == "unknown"].groupby("period_mature")["n"].sum()
    tot = rest.groupby("period_mature")["n"].sum()
    rows = {}
    for m in sorted(tot.index):
        if tot[m] > 0:
            rows[m] = {"bed": float(bed.get(m, 0)), "total": float(tot[m]),
                       "unknown_share_pct": round(float(unk.get(m, 0) / tot[m] * 100), 1),
                       "share_pct": round(float(bed.get(m, 0) / tot[m] * 100), 1)}
    shares = [v["share_pct"] for v in rows.values()]
    clean = [v["share_pct"] for v in rows.values() if v["total"] >= 10 and v["unknown_share_pct"] < 50]
    excluded_lowvol = [m for m, v in rows.items() if v["total"] < 10]
    excluded_unknown = [m for m, v in rows.items() if v["total"] >= 10 and v["unknown_share_pct"] >= 50]
    _per = sorted(d.period_mature.unique())

    jail = d[d.service == "eval_jail"]
    jail_bed_n = float(jail[jail.reason_key == "bedavailability"]["n"].sum())
    jail_total_n = float(jail["n"].sum())
    jail_bed_share_pct = round(jail_bed_n / jail_total_n * 100, 1) if jail_total_n else None
    jail_na_n = float(jail[jail.reason_key == "notapplicable"]["n"].sum())

    pre_coded_n = float(tot[[m for m in tot.index if m < search_break]].sum())
    post_coded_n = float(tot[[m for m in tot.index if m >= search_break]].sum())
    total_coded_n = pre_coded_n + post_coded_n
    pre_coded_pct = round(pre_coded_n / total_coded_n * 100, 1) if total_coded_n else None

    return {"by_month": rows,
            "pre_break_coded_delay_pct": pre_coded_pct,
            "post_break_coded_delay_n": int(post_coded_n),
            "share_mean_all_months_unfiltered": round(float(np.mean(shares)), 1) if shares else None,
            "share_mean_clean": round(float(np.mean(clean)), 1) if clean else None,
            "share_range_clean": [round(float(np.min(clean)), 1), round(float(np.max(clean)), 1)] if clean else None,
            "n_months_clean": len(clean),
            "excluded_low_volume_months": excluded_lowvol,
            "excluded_unknown_dominated_months": excluded_unknown,
            "jail_bed_share_pct": jail_bed_share_pct,
            "jail_bed_n": int(jail_bed_n),
            "jail_total_n": int(jail_total_n),
            "jail_notapplicable_n": int(jail_na_n),
            "delay_window": {"start": str(_per[0]), "end": str(_per[-1]), "n_periods": int(len(_per))},
            }


def bed_management_checks(search_break: str) -> dict:
    """Checks on the April 2024 Bed Management System change."""
    g = ITS.series()
    ramp = g[(g.period >= "2023-04") & (g.period <= "2024-06")][
        ["period", "med", "comp"]].reset_index(drop=True)

    dmed = g.dropna(subset=["med"])
    tmed, ymed = dmed.t.values.astype(float), dmed.med.values.astype(float)
    b_med, _, _ = ITS.grid_break(tmed, ymed)
    med_break_month = dmed.loc[dmed.t == b_med, "period"].iloc[0]
    sw_med = ITS.sup_wald(tmed, ymed, t_to_period=lambda tv: dmed.loc[dmed.t == tv, "period"].iloc[0]
                           if (dmed.t == tv).any() else f"t={tv}")
    supF_argmax_month = dmed.loc[dmed.t == sw_med["sup_F_break_t"], "period"].iloc[0]

    o = pd.read_parquet(OUTLIERS)
    rest = o[o.service == "restoration_inpatient"].set_index("period_mature")["n_spans"].sort_index()
    tail_window = {m: (float(v) if pd.notna(v) else None)
                   for m, v in rest[(rest.index >= "2023-04") & (rest.index <= "2024-06")].items()}
    tail_vals = [(m, v) for m, v in tail_window.items() if v is not None]
    tail_first_zero = min((k for k, v in tail_window.items() if v == 0.0), default=None)
    increases = [(tail_vals[i - 1][0], tail_vals[i][0], tail_vals[i - 1][1], tail_vals[i][1])
                for i in range(1, len(tail_vals)) if tail_vals[i][1] > tail_vals[i - 1][1]]
    tail_is_monotonic_decline = len(increases) == 0

    p = pd.read_parquet(PANEL)
    dp = p[(p.stage == "restoration") & (p.setting == "inpatient") & (p.facility == "TOTAL")]
    dsg = dp.groupby("period")["orders_signed"].sum().reset_index().sort_values("period")
    dsg["date"] = pd.to_datetime(dsg.period + "-01")
    dsg["t"] = (dsg.date.dt.year - dsg.date.dt.year.min()) * 12 + \
               (dsg.date.dt.month - dsg.date.dt.month.iloc[0])

    tt, yy = dsg.t.values.astype(float), dsg.orders_signed.values.astype(float)
    b_bms = dsg.loc[dsg.period == "2024-04", "t"]
    signed_break = None
    if len(b_bms):
        m, m_ols = ITS.seg_fit_paired(tt, yy, float(b_bms.iloc[0]))
        signed_break = {"level_change": round(float(m.params[2]), 2),
                         "level_change_p": ITS._pround(m.pvalues[2]),
                         "level_change_p_OLS": ITS._pround(m_ols.pvalues[2]),
                         "slope_change": round(float(m.params[3]), 3),
                         "slope_change_p": ITS._pround(m.pvalues[3]),
                         "slope_change_p_OLS": ITS._pround(m_ols.pvalues[3])}

    pre_mean = dsg[dsg.period < search_break].orders_signed.mean()
    post_mean = dsg[dsg.period >= search_break].orders_signed.mean()
    pre12 = dsg[dsg.period < search_break].tail(12).orders_signed.mean()
    post12 = dsg[dsg.period >= search_break].orders_signed.mean()
    pct_change_12mo = (round(float((post12 - pre12) / pre12 * 100), 1)
                        if pd.notna(pre12) and pre12 else None)

    if not BMS_ATTR.exists():
        raise FileNotFoundError(
            f"{BMS_ATTR} missing -- run `python bms_attribution.py` to build it")
    sa = json.loads(BMS_ATTR.read_text())
    _indev = sa["bms_in_development_reports"]
    indev_months_after = None
    if _indev:
        y0, m0 = (int(x) for x in sa["bms_date"].split("-"))
        y1, m1 = (int(x) for x in _indev[-1].split("-"))
        indev_months_after = (y1 - y0) * 12 + (m1 - m0)

    return {
        "source_attribution": {**sa, "in_development_months_after_bms_date": indev_months_after},
        "bms_date_source": ("Trueblood reports of April to July 2024: 'Full adoption of "
                               "the Bed Management System is anticipated to begin in April, 2024'"),
        "search_break": search_break,
        "median_wait_break_month": med_break_month,
        "duration_break_supF_argmax": supF_argmax_month,
        "duration_break_criteria_agree": bool(med_break_month == supF_argmax_month),
        "duration_break_precedes_bms": bool(med_break_month < "2024-04"),
        "duration_ramp_2023_04_to_2024_06": ramp.to_dict(orient="records"),
        "outlier_tail_around_bms_date": tail_window,
        "tail_is_monotonic_decline": tail_is_monotonic_decline,
        "tail_increases": [{"from_month": a, "to_month": b, "from_n": fv, "to_n": tv}
                          for a, b, fv, tv in increases],
        "tail_first_zero_month": tail_first_zero,
        "tail_first_zero_precedes_bms": bool(tail_first_zero is not None and tail_first_zero < "2024-04"),
        "orders_signed_pre_post_mean": {"pre": round(float(pre_mean), 1),
                                        "post": round(float(post_mean), 1),
                                        "pct_change": round(float((post_mean - pre_mean) / pre_mean * 100), 1)},
        "orders_signed_pct_change_12mo_pre_window": pct_change_12mo,
        "orders_signed_discontinuity_at_search_break": signed_break,


    }


def restoration_minus_jail_series(search_break: str) -> dict:
    """Break search on restoration minus jail evaluation."""
    restoration = ITS.series()
    jail = ITS.series_for("evaluation", "TOTAL", "jail")
    merged = restoration[["period", "comp", "med"]].merge(
        jail[["period", "comp", "med"]], on="period", suffixes=("_restoration", "_jail"))
    merged["diff_comp"] = merged.comp_restoration - merged.comp_jail
    merged["diff_med"] = merged.med_restoration - merged.med_jail
    merged = merged.sort_values("period").reset_index(drop=True)
    merged["date"] = pd.to_datetime(merged.period + "-01")
    merged["t"] = (merged.date.dt.year - merged.date.dt.year.min()) * 12 + \
                  (merged.date.dt.month - merged.date.dt.month.iloc[0])

    out = {}
    for col, label, key in (("diff_comp", "compliance_pct_difference", "comp"),
                             ("diff_med", "median_days_difference", "med")):
        dd = merged.dropna(subset=[col])
        t, y = dd.t.values.astype(float), dd[col].values.astype(float)
        b, _, _ = ITS.grid_break(t, y)
        bdate = dd.loc[dd.t == b, "period"].iloc[0]
        sw = ITS.sup_wald(t, y, t_to_period=lambda tv: dd.loc[dd.t == tv, "period"].iloc[0]
                           if (dd.t == tv).any() else f"t={tv}")
        m, m_ols = ITS.seg_fit_paired(t, y, b)
        out[label] = {
            "minSSR_break": bdate,
            "level_change": round(float(m.params[2]), 3),
            "level_change_p": ITS._pround(m.pvalues[2]),
            "level_change_p_OLS": ITS._pround(m_ols.pvalues[2]),
            "sup_wald_unadjusted": sw,
        }


    return out


def main(check=False):
    """Run all checks and write further_checks_results.json."""
    its = json.loads((ITS._here_top.parent / "outputs" / "its_results.json").read_text())
    search_break = its["search_break_detected"]
    out = {
        "search_break_used": search_break,
        "bed_management_checks": bed_management_checks(search_break),
        "ocrp": ocrp_analysis(search_break),
        "yearly_median_by_service": yearly_median_by_service(),
        "second_break": second_break(search_break),
        "tail": tail_summary(search_break),
        "net_flow": net_flow(search_break),
        "rtf_share": rtf_share(),
        "bed_availability_delays": bed_availability_delays(search_break),
        "restoration_minus_jail": restoration_minus_jail_series(search_break),
        "multiplicity_note": (
            ("This file has three break searches: a second break after April 2024, and restoration minus jail "
            "evaluation for the on-time share and for the median wait. With six in its_results.json and four on "
            "the long-wait count they make 13. Only second_break/search_adjusted_null is adjusted for its own "
            "search; no p-value here is adjusted for the number of searches. model_checks_results.json "
            "(multiplicity, backlog) gives both. The search on the median wait in bed_management_checks repeats "
            "one in its_results.json.")
        ),
    }
    out_path = _results_dir() / "further_checks_results.json"
    if check:
        if not out_path.exists():
            print(f"NO {out_path.name} — run without --check first"); return 1
        saved = json.loads(out_path.read_text())
        saved_payload = {k: v for k, v in saved.items() if not k.startswith("_")}
        fresh_payload = json.loads(json.dumps(out, default=str))
        if json.dumps(saved_payload, sort_keys=True) != json.dumps(fresh_payload, sort_keys=True):
            print("FAIL further_checks.py --check: fresh re-execution does not match the "
                  "saved further_checks_results.json"); return 1
        print("OK further_checks.py --check: fresh re-execution matches saved "
              "further_checks_results.json")
        return 0
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=2, default=str))
    print(json.dumps(out, indent=2, default=str))
    print(f"\nwrote {out_path}")
    return out


if __name__ == "__main__":
    if "--check" in sys.argv:
        sys.exit(main(check=True))
    main()
