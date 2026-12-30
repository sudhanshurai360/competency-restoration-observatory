"""Numbers quoted in the paper that the other scripts do not save: descriptive averages, comparisons of
periods, and small side checks. Reads the monthly tables only. Writes ../outputs/supporting_numbers.json.

Usage: python supporting_numbers.py     (about 5 minutes; most of it is the 250- and 5,000-draw break-search nulls)"""
import json
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats
from statsmodels.tsa.arima.model import ARIMA

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import co_its as CO
import its_analysis as ITS

warnings.filterwarnings("ignore")
ROOT = HERE.parent.parent
OUT = HERE.parent / "outputs" / "supporting_numbers.json"
BREAK = "2024-04"


def r(v, d=1): return None if v is None or not np.isfinite(v) else round(float(v), d)
def ms(x, d=1): return {"n": int(x.count()), "mean": r(x.mean(), d), "sd": r(x.std(), d)}
def pct(a, b): return r(100 * (a / b - 1), 2)


PANEL = pd.read_parquet(ROOT / "data/derived/wa_trueblood_panel.parquet")
OUTLIERS = pd.read_parquet(ROOT / "data/derived/wa_outliers.parquet")
DELAY = pd.read_parquet(ROOT / "data/derived/wa_delay_reasons.parquet")


def table(stage, facility, setting):
    """One service and facility, one row per month."""
    d = PANEL[(PANEL.stage == stage) & (PANEL.facility == facility) & (PANEL.setting == setting)]
    return d.set_index("period").sort_index()


REST = table("restoration", "TOTAL", "inpatient")
SERVICES = {"restoration": REST, "inpatient_evaluation": table("evaluation", "TOTAL", "inpatient"), "jail_evaluation": table("evaluation", "TOTAL", "jail")}
LONG = OUTLIERS[OUTLIERS.service == "restoration_inpatient"].set_index("period_mature").sort_index()


def arr(g, col):
    """Time index, values and month labels of a series, without missing months."""
    d = g.dropna(subset=[col]).reset_index(drop=True)
    return d.t.values.astype(float), d[col].values.astype(float), d.period.tolist()


def design(t, *cols): return sm.add_constant(np.column_stack([t, *[np.asarray(c, float) for c in cols]]))


def ar1(t, y, b):
    a = ITS.ar1_robustness(t, y, b)
    return {k: a[k] for k in ("level_change_est", "ci_lo", "ci_hi", "p", "rho_ar1")}


def levels():
    """Before-and-after means, medians and SDs by service, by deadline definition, by facility, and in named periods."""
    out = {"services": {}, "facilities": {}, "deadline_definitions": {}, "periods": {}}
    for k, d in SERVICES.items():
        a, b = d[d.index < BREAK], d[d.index >= BREAK]
        out["services"][k] = {"on_time_before": ms(a.pct_within_deadline), "on_time_after": ms(b.pct_within_deadline),
                              "median_before": r(a.median_days_to_completion.median(), 2), "median_after": r(b.median_days_to_completion.median(), 2)}
    for f in ("WSH", "ESH", "RTF"):
        d = table("restoration", f, "inpatient"); a, b = d[d.index < BREAK], d[d.index >= BREAK]
        out["facilities"][f] = {"on_time_before": ms(a.pct_within_deadline), "on_time_after": ms(b.pct_within_deadline),
                                "median_before": r(a.median_days_to_completion.median(), 2), "median_after": r(b.median_days_to_completion.median(), 2),
                                "mean_of_monthly_medians": [r(a.median_days_to_completion.mean()), r(b.median_days_to_completion.mean())], "months_without_a_value_before": [m for m in REST[REST.index < BREAK].index if m not in a.pct_within_deadline.dropna().index]}
    for c in ("pct_within_deadline", "pct_within_alt2", "pct_within_alt3"):
        out["deadline_definitions"][c] = {"before": ms(REST[REST.index < BREAK][c]), "after": ms(REST[REST.index >= BREAK][c])}
    for name, a, b in (("before_settlement", "2018-01", "2018-11"), ("settlement_to_2019", "2018-12", "2019-12"), ("year_2020", "2020-01", "2020-12"), ("jan_2020_to_mar_2024", "2020-01", "2024-03")):
        d = REST.loc[a:b]; out["periods"][name] = {"on_time": ms(d.pct_within_deadline), "median_wait": ms(d.median_days_to_completion)}
    pre, post = REST[REST.index < BREAK].pct_within_deadline, REST[REST.index >= BREAK].pct_within_deadline
    out["on_time_max_before"] = {"value": r(pre.max()), "month": pre.idxmax()}; out["on_time_max_before_2020"] = r(REST.loc[:"2019-12"].pct_within_deadline.max())
    out["on_time_min_after"] = {"value": r(post.min()), "month": post.idxmin()}
    out["completed_orders_total"] = int(REST.orders_completed.sum()); out["panel_rows"] = len(PANEL)
    return out


def monthly():
    """The monthly values the text quotes for the three measures."""
    m = pd.DataFrame({"on_time": REST.pct_within_deadline, "median_wait": REST.median_days_to_completion, "orders": REST.orders_signed, "completions": REST.orders_completed, "long_waits": LONG.n_spans})
    keep = ["2019-05", "2019-10", "2020-11", "2020-12", *[f"2021-0{i}" for i in (1, 4, 5, 6, 7, 8, 9)], *m.loc["2022-10":"2024-08"].index]
    w = {k: {c: r(v) for c, v in m.loc[k].items()} for k in keep}
    p = LONG.n_spans.idxmax(); full = pd.period_range(LONG.index.min(), LONG.index.max(), freq="M").astype(str)
    return {"values": w, "median_peak": {"month": REST.median_days_to_completion.idxmax(), "days": r(REST.median_days_to_completion.max())},
            "long_wait_peak": {"month": p, "count": int(LONG.n_spans.max()), "longest_wait_days": r(LONG.max_days[p])},
            "long_wait_months": {"first": LONG.index.min(), "last": LONG.index.max(), "calendar_months": len(full), "with_value": int(LONG.n_spans.notna().sum()), "without_value": [x for x in full if x not in LONG.n_spans.dropna().index]},
            "long_wait_fall_nov_2022_to_feb_2023_pct": pct(LONG.n_spans["2023-02"], LONG.n_spans["2022-11"])}


def comparison_dates():
    """Side checks on the December 2018 comparison date: fitted level, shorter series, and all dates fitted together."""
    t, y, per = arr(ITS.series(), "comp"); T = dict(zip(per, t)); d18 = T["2018-12"]
    f = ITS.seg_fit(t, y, d18); k = t < T[BREAK]; f2 = ITS.seg_fit(t[k], y[k], d18); S = lambda m: (t >= T[m]).astype(float); R = lambda m: np.where(t >= T[m], t - T[m], 0.0)
    out = {"single_break_fitted_at_dec_2018": r(f.fittedvalues[per.index("2018-12")]), "months_dec_2018_to_apr_2024": int(T[BREAK] - d18),
           "single_break_series_ending_mar_2024": r(f2.params[2]), "joint_fit_dec_2018_step": {}}
    base, last = ["2018-12", "2023-05", "2023-07", BREAK], [R(BREAK)]
    for name, dates, extra in (("with January 2020 step, one trend", ["2020-01"], []), ("with January 2020 step, trend change in April 2024", ["2020-01"], last), ("with January 2020 step, trend change at every date", ["2020-01"], None),
                               ("without January 2020 step, one trend", [], []), ("without January 2020 step, trend change in April 2024", [], last), ("without January 2020 step, trend change at every date", [], None)):
        dates = sorted(base + dates); m = sm.OLS(y, design(t, *[S(d) for d in dates], *([R(d) for d in dates] if extra is None else extra))).fit(); h = m.get_robustcov_results("HAC", maxlags=4)
        q = lambda d: {"step": r(m.params[2 + dates.index(d)]), "classical_p": ITS._pround(m.pvalues[2 + dates.index(d)]), "hac_p": ITS._pround(h.pvalues[2 + dates.index(d)])}
        out["joint_fit_dec_2018_step"][name] = q("2018-12"); out.setdefault("joint_fit_other_steps", {})[name] = {d: q(d) for d in ("2023-05", "2023-07", BREAK)}
    return out


def search_nulls():
    """Break-search p-values with 250 simulated series and, for jail-evaluation medians, 5,000."""
    out = {}; j, i, q = ITS.series_for("evaluation", "TOTAL", "jail"), ITS.series_for("evaluation", "TOTAL", "inpatient"), ITS.series()
    d = q[["period", "t"]].copy(); d["comp"] = q.comp - j.comp; d["med"] = q.med - j.med
    for name, g, c in (("restoration_on_time", q, "comp"), ("restoration_median", q, "med"), ("jail_evaluation_on_time", j, "comp"), ("jail_evaluation_median", j, "med"),
                       ("inpatient_evaluation_on_time", i, "comp"), ("difference_on_time", d, "comp"), ("difference_median", d, "med")):
        t, y, per = arr(g, c); w = ITS.sup_wald(t, y); n = ITS.sup_wald_critical(t, y, w["sup_Wald_max_joint"])
        out[name] = {"sup_wald": w["sup_Wald_max_joint"], "month": per[list(t).index(w["sup_F_break_t"])], "critical_value_95": n["crit_value_wald"], "p": n["p_search_robust"], "draws": n["reps"]}
        if name == "jail_evaluation_median":
            n = ITS.sup_wald_critical(t, y, w["sup_Wald_max_joint"], reps=5000); out[name + "_5000_draws"] = {"critical_value_95": n["crit_value_wald"], "p": n["p_search_robust"]}
    for name, c in (("on_time", "comp"), ("median", "med")):
        t, y, per = arr(q, c); R = np.array([[0, 0, 1, 0], [0, 0, 0, 1]]); cand = ITS._candidates(t)
        F = {b: float(np.ravel(ITS.seg_fit(t, y, b).f_test(R).fvalue)[0]) for b in cand}; C = {b: float(np.ravel(ITS.seg_fit_ols(t, y, b).f_test(R).fvalue)[0]) for b in cand}
        top = sorted(F, key=F.get, reverse=True)[:2]; lab = lambda b: per[list(t).index(b)]
        out["month_by_rule_" + name] = {"smallest_ssr": lab(ITS.grid_break(t, y)[0]), "largest_F_classical": lab(max(C, key=C.get)), "largest_F_hac_two": {lab(b): r(F[b]) for b in top}}
    g = q[(q.period >= BREAK) & (q.period <= "2026-05")]; t, y, per = arr(g, "comp"); w = ITS.sup_wald(t, y, min_obs=5)
    out["second_break_series_ending_may_2026"] = {"sup_wald_month": per[list(t).index(w["sup_F_break_t"])], "sup_wald_level_change": r(w["level_change_at_sup_F_break"]),
        "smallest_ssr_month": per[list(t).index(w["minSSR_break_t"])], "smallest_ssr_level_change": r(ITS.seg_fit(t, y, w["minSSR_break_t"]).params[2]), "p": ITS.sup_wald_critical(t, y, w["sup_Wald_max_joint"], min_obs=5)["p_search_robust"]}
    return out


def segmented():
    """Derived quantities from the segmented models: standard-error ratio, later trends, AR(1) versions, likelihood by month."""
    g = ITS.series(); t, y, per = arr(g, "comp"); T = dict(zip(per, t)); b = T[BREAK]; h, o = ITS.seg_fit_paired(t, y, b)
    out = {"on_time": {"hac_se_over_classical_se": r(h.bse[2] / o.bse[2], 3), "trend_after": r(h.params[1] + h.params[3], 2)}}
    ll = {m: ITS._ar1_exact_llf(y, ITS._step_design(t, T[m]))[0] for m in per if T[m] in ITS._candidates(t)}; s = sorted(ll, key=ll.get, reverse=True)
    out["on_time"]["exact_ar1_best_month"] = s[0]; out["on_time"]["exact_ar1_loglik_gap_to_next"] = r(ll[s[0]] - ll[s[1]]); out["on_time"]["next_month"] = s[1]
    out["on_time"]["exact_ar1_loglik_gap_jan_to_jul_2024"] = {m: r(ll[s[0]] - ll[m]) for m in [f"2024-0{i}" for i in range(1, 8)]}
    a3 = ARIMA(y, exog=np.column_stack([t, t >= b, np.where(t >= b, t - b, 0), t >= T["2020-01"]]).astype(float), order=(3, 0, 0), trend="c").fit(method_kwargs={"maxiter": 5000}); c = a3.conf_int()[2]
    out["on_time"]["january_2020_step_ar3_exact"] = {"step": r(a3.params[2]), "ci": [r(c[0]), r(c[1])], "aic": r(a3.aic)}
    out["on_time"]["ar1_by_month"] = {m: ar1(t, y, T[m]) for m in [f"2024-0{i}" for i in range(1, 8)]}; out["on_time"]["ar1"] = ar1(t, y, b)
    t, y, per = arr(g, "med"); T = dict(zip(per, t)); b = T["2023-10"]; h = ITS.seg_fit(t, y, b); k = t >= T[BREAK]
    out["median_wait"] = {"trend_after": r(h.params[1] + h.params[3], 2), "months_after": int((t >= b).sum()), "fitted_last_month": r(h.fittedvalues[-1], 2), "ar1": ar1(t, y, b),
                          "trend_from_april_2024_only": r(np.polyfit(t[k], y[k], 1)[0], 2), "forced_april_2024_ar1": ar1(t, y, T[BREAK]), "forced_april_2024_hac": r(ITS.seg_fit(t, y, T[BREAK]).params[2], 2)}
    for c, n in (("comp", "on_time"), ("med", "median_wait")):
        jt, jy, jp = arr(ITS.series_for("evaluation", "TOTAL", "jail"), c); jb = dict(zip(jp, jt))[BREAK]
        out["jail_evaluation_" + n] = {"forced_april_2024_ar1": ar1(jt, jy, jb), "forced_april_2024_hac": r(ITS.seg_fit(jt, jy, jb).params[2], 2)}
    a, j = out["median_wait"], out["jail_evaluation_median_wait"]
    out["days_ratio_restoration_to_jail"] = {"hac": r(a["forced_april_2024_hac"] / j["forced_april_2024_hac"]), "ar1": r(a["forced_april_2024_ar1"]["level_change_est"] / j["forced_april_2024_ar1"]["level_change_est"])}
    q, j = ITS.series(), ITS.series_for("evaluation", "TOTAL", "jail")
    for c in ("comp", "med"):
        d = q[["period", "t"]].copy(); d["v"] = q[c] - j[c]; t, y, per = arr(d, "v"); h, o = ITS.seg_fit_paired(t, y, dict(zip(per, t))[BREAK])
        out["difference_trend_before_april_2024_" + c] = {"per_month": r(h.params[1], 3), "classical_p": ITS._pround(o.pvalues[1]), "hac_p": ITS._pround(h.pvalues[1])}
    return out


def shapes():
    """Gradual-change comparisons: the June 2020 outlier, and a run-up followed by a jump."""
    g = ITS.series(); t, y, per = arr(g, "med"); lab = lambda v: per[list(t).index(v)]; i = per.index("2020-06"); z = y.copy(); z[i] = (y[i - 1] + y[i + 1]) / 2
    wsh = table("restoration", "WSH", "inpatient").loc["2020-06"]
    out = {"wsh_june_2020": {"median_days": r(wsh.median_days_to_completion), "completions": int(wsh.orders_completed)}}
    for n, v in (("median_as_reported", y), ("median_june_2020_interpolated", z)):
        a = ITS.ramp_vs_step(t, v, lab)["ar1_errors"]; out[n] = {"ar1_step_month": a["step"]["break_month"], "ar1_ramp": [a["ramp"]["start_month"], a["ramp"]["end_month"]], "ar1_delta_aic_ramp_over_step": a["delta_aic_step_minus_ramp"]}
        l0 = ITS._ar1_exact_llf(v, ITS._step_design(t, dict(zip(per, t))["2023-10"]))[0]; out[n]["ar1_delta_aic_ramp_over_october_2023_step"] = r(-2 * l0 + 14 - a["ramp"]["aic"])
    t, y, per = arr(g, "comp"); T = dict(zip(per, t)); b = T[BREAK]; n = len(y); step = ITS._step_design(t, b); cand = [c for c in ITS._candidates(t) if c < b]
    run = lambda s: np.column_stack([step, np.where(t < b, np.clip(t - s, 0, None), 0.0)])
    aic = lambda ssr, k: n * np.log(ssr / n) + 2 * k; ssr = {s: ITS._ols_ssr(y, run(s))[0] for s in cand}; s0 = min(ssr, key=ssr.get); ll = {s: ITS._ar1_exact_llf(y, run(s))[0] for s in cand}; s1 = max(ll, key=ll.get)
    base, l0 = ITS._ols_ssr(y, step)[0], ITS._ar1_exact_llf(y, step)[0]
    out["runup_then_jump"] = {"start_month_ols": per[list(t).index(s0)], "start_month_ar1": per[list(t).index(s1)], "ssr": r(ssr[s0]), "delta_aic_ols": r(aic(base, 6) - aic(ssr[s0], 8)), "delta_aic_ols_start_fixed": r(aic(base, 6) - aic(ssr[s0], 7)),
                              "delta_aic_ar1": r(2 * (ll[s1] - l0) - 4)}
    X = np.column_stack([np.ones(n), t, np.clip(t - s0, 0, b - s0), t >= b, np.where(t >= b, t - b, 0)]).astype(float); f = sm.OLS(y, X).fit()
    out["runup_ending_in_april"] = {"ssr": r(f.ssr), "total_change": r(f.params[2] * (b - s0) + f.params[3]), "separate_jump": r(f.params[3])}
    return out


def comparator():
    """How much larger the restoration change is than the jail-evaluation change, on several scales."""
    v = {k: (d[d.index < BREAK].pct_within_deadline.mean() / 100, d[d.index >= BREAK].pct_within_deadline.mean() / 100) for k, d in SERVICES.items()}
    (a, b), (c, d) = v["restoration"], v["jail_evaluation"]; odds = lambda p: p / (1 - p); cut = lambda p, q: 100 * (1 - (1 - q) / (1 - p))
    return {"cut_in_late_share_pct": {k: r(cut(*x)) for k, x in v.items()}, "ratio_of_cuts": r(cut(a, b) / cut(c, d), 2), "ratio_ceiling": r(100 / cut(c, d), 2),
            "ratio_of_proportional_rises": r((b / a - 1) / (d / c - 1)), "ratio_of_odds_ratios": r((odds(b) / odds(a)) / (odds(d) / odds(c))),
            "odds_ratio_after_vs_before": {k: r(odds(x[1]) / odds(x[0]), 2) for k, x in v.items()}, "proportional_rise_pct": {k: r(100 * (x[1] / x[0] - 1)) for k, x in v.items()},
            "late_per_100": {k: [r(100 * (1 - x[0])), r(100 * (1 - x[1]))] for k, x in v.items()}, "restoration_on_time_if_cut_like_jail_evaluation": r(100 - (100 - 100 * a) * (1 - cut(c, d) / 100))}


def delays():
    """Spread of the monthly share of delays coded to bed availability, in months with usable coding."""
    out = {}
    for s in ("restoration_inpatient", "eval_inpatient"):
        d = DELAY[DELAY.service == s]; by = lambda k: d[d.reason_key == k].groupby("period_mature").n.sum()
        tot = d.groupby("period_mature").n.sum(); u = (by("unknown").reindex(tot.index).fillna(0) / tot); x = (100 * by("bedavailability").reindex(tot.index).fillna(0) / tot)[(tot >= 10) & (u < .5)]
        out[s] = {**ms(x), "min": r(x.min()), "max": r(x.max()), "months_with_delays": int((tot > 0).sum()), "months_without": int((tot == 0).sum()), "low_volume_months": int(((tot > 0) & (tot < 10)).sum()), "unknown_months": int(((tot >= 10) & (u >= .5)).sum())}
    j = DELAY[(DELAY.service == "eval_jail") & (DELAY.n > 0)]
    out["eval_jail"] = {"entries": {k: int(v) for k, v in j.groupby("reason_key").n.sum().items()}, "bed_availability_months": sorted(j[j.reason_key == "bedavailability"].period_mature)}
    return out


def welch(a, b): return {"mean_first": r(a.mean(), 2), "mean_second": r(b.mean(), 2), "change_pct": r(100 * (b.mean() / a.mean() - 1)), "n": [len(a), len(b)],
                         "welch_p": r(stats.ttest_ind(a, b, equal_var=False).pvalue, 3), "pooled_p": r(stats.ttest_ind(a, b).pvalue, 3)}


def demand():
    """New orders and completions in the periods the text compares."""
    o, c = REST.orders_signed, REST.orders_completed; W = {"jun_sep_2022": ("2022-06", "2022-09"), "oct_2022_feb_2023": ("2022-10", "2023-02"), "year_2022": ("2022-01", "2022-12"), "apr_2023_mar_2024": ("2023-04", "2024-03"),
         "feb_jun_2024": ("2024-02", "2024-06"), "before_april_2024": ("2018-01", "2024-03"), "from_april_2024": (BREAK, "2026-09"), "jan_2021_sep_2022": ("2021-01", "2022-09")}
    out = {"orders": {k: ms(o.loc[a:b]) for k, (a, b) in W.items()}, "completions": {k: ms(c.loc[a:b]) for k, (a, b) in W.items()}}
    M = lambda s, k: s.loc[W[k][0]:W[k][1]].mean(); post = M(o, "from_april_2024")
    out["orders_after_april_2024_vs_pct"] = {k: pct(post, M(o, k)) for k in ("apr_2023_mar_2024", "year_2022", "before_april_2024")}
    out["orders_feb_to_jun_2024"] = [int(v) for v in o.loc["2024-02":"2024-06"]]; out["orders_fall_winter_2022_pct"] = pct(M(o, "oct_2022_feb_2023"), M(o, "jun_sep_2022"))
    out["share_of_net_flow_swing_from_orders_pct"] = {k: r(100 * (M(o, k) - M(o, "oct_2022_feb_2023")) / ((M(o, k) - M(o, "oct_2022_feb_2023")) + (M(c, "oct_2022_feb_2023") - M(c, k)))) for k in ("jun_sep_2022", "year_2022")}
    win = lambda s, y: pct(s.loc[f"{y}-10":f"{y+1}-02"].mean(), s.loc[f"{y}-06":f"{y}-09"].mean()); out["winter_change_in_orders_pct"] = {f"{y}-{y-1999}": win(o, y) for y in range(2018, 2026)}
    n = c - o; roll = n.rolling(3).mean(); out["net_clearing"] = {"jan_2021_sep_2022": r(M(n, "jan_2021_sep_2022")), "oct_2022_feb_2023": r(M(n, "oct_2022_feb_2023")), "apr_2023_mar_2024": r(M(n, "apr_2023_mar_2024"))}
    out["net_clearing"]["share_of_swing_before_new_beds_pct"] = r(100 * (M(n, "oct_2022_feb_2023") - M(n, "jan_2021_sep_2022")) / (M(n, "apr_2023_mar_2024") - M(n, "jan_2021_sep_2022")))
    out["three_month_net_flow_nonnegative_months_2021_2022"] = [m for m in roll.loc["2021-01":"2022-12"].index if roll[m] >= 0]; out["three_month_net_flow_negative_months_from_dec_2022"] = [m for m in roll.loc["2022-12":].index if roll[m] < 0]
    out["completions_april_2024_to_march_2026"] = int(c.loc[BREAK:"2026-03"].sum()); out["completions_peak"] = {"month": c.idxmax(), "n": int(c.max())}
    t = np.arange(len(o), dtype=float)
    for name, end in (("full_series", "2026-09"), ("series_ending_may_2026", "2026-05")):
        k = o.index <= end; h, q = ITS.seg_fit_paired(t[k], o[k].values.astype(float), float(list(o.index).index(BREAK)))
        out["orders_step_at_april_2024_" + name] = {"level": r(h.params[2]), "level_p": [ITS._pround(h.pvalues[2]), ITS._pround(q.pvalues[2])], "slope": r(h.params[3], 2), "slope_p": [ITS._pround(h.pvalues[3]), ITS._pround(q.pvalues[3])], "p_order": "HAC, classical"}
    return out


def throughput():
    """Completions a month by facility before and after the new wards opened."""
    f = {k: table("restoration", k, "inpatient").orders_completed for k in ("WSH", "ESH", "RTF")}; f["ESH_and_RTF"] = f["ESH"].add(f["RTF"], fill_value=0); f["all"] = REST.orders_completed
    out = {}
    for k, s in f.items():
        a, b, c, d = s.loc["2021-01":"2022-09"], s.loc["2022-10":"2023-02"], s.loc["2023-04":"2024-03"], s.loc["2023-05":"2024-03"]
        out[k] = {"longer_baseline_to_winter": welch(a, b), "winter_to_after_wards": welch(b, c), "longer_baseline_to_after_wards": welch(a, c), "winter_to_after_wards_from_may": welch(b, d), "longer_baseline_to_after_wards_from_may": welch(a, d),
                  "march_2023": int(s["2023-03"]), "winter_with_march_to_after_wards": welch(s.loc["2022-10":"2023-03"], c), "winter_to_after_wards_with_march": welch(b, s.loc["2023-03":"2024-03"])}
    s = f["all"]; a, b, c = s.loc["2021-01":"2022-09"].mean(), s.loc["2022-10":"2023-02"].mean(), s.loc["2023-04":"2024-03"].mean(); out["share_of_rise_before_new_beds_pct"] = r(100 * (b - a) / (c - a))
    w = table("restoration", "WSH", "inpatient").loc["2023-04":BREAK]
    out["wsh_by_month"] = {m: {"mean_days": r(v.avg_days_to_completion), "median_days": r(v.median_days_to_completion), "completions": int(v.orders_completed)} for m, v in w.iterrows()}
    return out


def data_system_2018():
    """The change of data system in August 2018: months before it were never restated. The December 2018 rise and the April 2024
    change with that boundary allowed for. Also the classical interval for the odds-ratio version of the model."""
    t, y, per = arr(ITS.series(), "comp"); T = dict(zip(per, t)); S = lambda m: (t >= T[m]).astype(float); b = T[BREAK]; v = pd.Series(y, index=per); ci = lambda f, i: [r(x) for x in np.asarray(f.conf_int())[i]]
    out = {"on_time_jan_to_jul_2018": ms(v[:"2018-07"]), "on_time_aug_to_nov_2018": ms(v["2018-08":"2018-11"]), "on_time_dec_2018_to_dec_2019": ms(v["2018-12":"2019-12"])}
    m = sm.OLS(y, design(t, S("2018-08"), S("2018-12"), S("2020-01"), S(BREAK), np.where(t >= b, t - b, 0))).fit(); h = m.get_robustcov_results("HAC", maxlags=4)
    out["level_shifts_with_august_2018"] = {d: {"step": r(m.params[i]), "classical_p": ITS._pround(m.pvalues[i]), "hac_p": ITS._pround(h.pvalues[i])} for i, d in ((2, "2018-08"), (3, "2018-12"), (4, "2020-01"), (5, BREAK))}
    X = design(t, S(BREAK), np.where(t >= b, t - b, 0), S("2018-08")); h = sm.OLS(y, X).fit(cov_type="HAC", cov_kwds={"maxlags": 4}); a = ITS.ar1_level(y, X)
    out["april_2024_with_august_2018_step"] = {"ols": r(h.params[2]), "hac_ci": ci(h, 2), "ar1": r(a.params[2]), "ar1_ci": ci(a, 2)}
    k = t >= T["2018-08"]; h, o = ITS.seg_fit_paired(t[k], y[k], b); out["april_2024_series_starting_august_2018"] = {"ols": r(h.params[2]), "hac_ci": ci(h, 2), "ar1": ar1(t[k], y[k], b)}
    n = REST.orders_completed.fillna(0).values.astype(float); n = np.where(n > 0, n, np.median(n[n > 0])); p = (y / 100 * n + .5) / (n + 1); o = ITS.seg_fit_ols(t, np.log(p / (1 - p)), b)
    out["odds_ratio_classical"] = {"odds_ratio": r(np.exp(o.params[2])), "ci": [r(np.exp(x)) for x in np.asarray(o.conf_int())[2]]}
    return out


def november_2018():
    """November 2018 is printed as 0% on time from the April 2019 report on, probably an error. The April 2024 change and the
    averages around that month with 0%, with the 6% and 7% printed earlier, and with the share counted from receipt of the order."""
    t, y, per = arr(ITS.series(), "comp"); i = list(per).index("2018-11"); b = dict(zip(per, t))[BREAK]; out = {}
    for name, value in (("as_printed", y[i]), ("first_printed", 6.0), ("printed_in_march_2019", 7.0), ("share_from_receipt", float(REST.pct_within_alt2["2018-11"]))):
        z = y.copy(); z[i] = value; v = pd.Series(z, index=per)
        cut = [c for c in t if (t < c).sum() >= int(.15 * len(t)) and (t >= c).sum() >= int(.15 * len(t))]; ssr = {c: ITS.seg_fit_ols(t, z, c).ssr for c in cut}
        out[name] = {"value": r(value), "month_chosen": per[list(t).index(min(ssr, key=ssr.get))], "april_2024_change": r(ITS.seg_fit_ols(t, z, b).params[2]), "average_before": r(v[:"2024-03"].mean()), "jan_to_nov_2018": ms(v["2018-01":"2018-11"]), "aug_to_nov_2018": ms(v["2018-08":"2018-11"])}
    return out


def window():
    """The April 2024 change without February-June 2024, on calendar time, with the spread of the two periods."""
    t, y, per = arr(ITS.series(), "comp"); p = np.array(per); k = (p < "2024-02") | (p > "2024-06"); f, o = ITS.seg_fit_paired(t[k], y[k], t[per.index(BREAK)])
    return {"calendar_time_step": r(f.params[2]), "p": [ITS._pround(f.pvalues[2]), ITS._pround(o.pvalues[2])], "months": int(k.sum()), "before": ms(pd.Series(y[p < "2024-02"])), "after": ms(pd.Series(y[p > "2024-06"]))}


def colorado():
    """Colorado: yearly means, spreads, trends, a different dating of quarterly readings, and three later readings."""
    out = {}
    def fit(d):
        t, y = d.t.values.astype(float), d.value.values.astype(float); b, _, _ = CO.grid_break(t, y); h, o = CO.seg_fit(t, y, b), CO.seg_fit_ols(t, y, b); w = CO.sup_wald(t, y)
        R = np.array([[0, 0, 1, 0], [0, 0, 0, 1]]); C = {c: float(np.ravel(CO.seg_fit_ols(t, y, c).f_test(R).fvalue)[0]) for c in CO.candidates(t)}; q = lambda f: [r(v) for v in f.conf_int()[2]]
        return {"n": len(d), "break": CO.tdate(d, b), "level_change": r(h.params[2]), "hac_ci": q(h), "classical_ci": q(o), "p": [CO._pround(h.pvalues[2]), CO._pround(o.pvalues[2])], "trend_before": r(h.params[1], 2), "trend_after": r(h.params[1] + h.params[3], 2),
                "before": ms(d.value[t < b]), "after": ms(d.value[t >= b]), "sup_wald_month_hac": CO.tdate(d, w["sup_F_break_t"]), "sup_wald_month_classical": CO.tdate(d, max(C, key=C.get))}
    def index(d): d = d.sort_values("date").reset_index(drop=True); d["t"] = (d.date.dt.year - d.date.dt.year[0]) * 12 + d.date.dt.month - d.date.dt.month[0]; return d
    for k in (1, 2):
        d = CO.load_series(k); m = CO.load_series(k, exclude_multi_avg=True); z = d.copy(); z.loc[z.is_multi_month_avg, "date"] -= pd.DateOffset(months=1)
        z = index(z.assign(_s=~z.is_multi_month_avg).sort_values(["date", "_s"]))
        out[f"tier_{k}"] = {"yearly_mean": {y: r(v) for y, v in d.groupby(d.period.str[:4]).value.mean().items()}, "all_readings": fit(d), "monthly_readings_only": fit(m), "quarterly_readings_dated_to_mid_quarter": fit(z)}
    d = CO.load_series(2); add = lambda *v: index(pd.concat([d, pd.DataFrame({"period": [p for p, _ in v], "value": [x for _, x in v]})]).assign(date=lambda q: pd.to_datetime(q.period + "-01")))
    out["tier_2_later_readings"] = {"source": "special master's reports of August 31, 2026 (ECF 349, p. 14) and December 8, 2026 (ECF 360, pp. 13-14); not in the data file", "with_may_july_2026": fit(add(("2026-07", 86.6))),
                                    "and_aug_oct_2026_as_stated_91.5": fit(add(("2026-07", 86.6), ("2026-10", 91.5))), "and_aug_oct_2026_from_monthly_table_79": fit(add(("2026-07", 86.6), ("2026-10", 79.0)))}
    return out


if __name__ == "__main__":
    res = {f.__name__: f() for f in (levels, monthly, comparison_dates, search_nulls, segmented, shapes, comparator, delays, demand, throughput, data_system_2018, november_2018, window, colorado)}
    OUT.write_text(json.dumps(res, indent=1, default=str) + "\n"); print("wrote", OUT)
