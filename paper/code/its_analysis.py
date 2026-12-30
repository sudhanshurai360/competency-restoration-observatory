"""Interrupted time-series analysis of the Washington series: break search, segmented regression, and robustness checks.

Writes ../outputs/its_results.json. Keys named 'primary' and 'secondary' are the on-time share and the median
wait; they do not mark a preferred model."""
from __future__ import annotations
import json
import sys
from pathlib import Path
import numpy as np, pandas as pd
import statsmodels.api as sm
from statsmodels.stats.stattools import durbin_watson
from statsmodels.stats.diagnostic import acorr_ljungbox
from statsmodels.regression.linear_model import GLSAR

_here = Path(__file__).resolve().parent
REPO = _here.parent.parent

_here_top = Path(__file__).resolve().parent


def _pround(p):
    """Round a p-value without storing an exact zero."""
    p = float(p)
    return round(p, 4) if p >= 5e-5 else float(f"{p:.1e}")


def series_for(stage, facility, setting):
    """Monthly series for one service, facility and setting."""
    df = pd.read_parquet(REPO / "data/derived/wa_trueblood_panel.parquet")
    r = df[(df.stage == stage) & (df.facility == facility) & (df.setting == setting)].copy()
    g = (r.groupby("period").agg(med=("median_days_to_completion", "median"),
                                 comp=("pct_within_deadline", "mean"),
                                 n=("orders_completed", "sum")).reset_index().sort_values("period"))
    g["date"] = pd.to_datetime(g["period"] + "-01")
    g["t"] = (g.date.dt.year - g.date.dt.year.min()) * 12 + (g.date.dt.month - g.date.dt.month.iloc[0])
    return g.reset_index(drop=True)


def series():
    """Statewide inpatient restoration series."""
    return series_for("restoration", "TOTAL", "inpatient")


def definition_sensitivity(search_break: str) -> dict:
    """On-time share before and after the break under three definitions of the deadline."""
    df = pd.read_parquet(REPO / "data/derived/wa_trueblood_panel.parquet")
    r = df[(df.stage == "restoration") & (df.facility == "TOTAL") & (df.setting == "inpatient")].copy()
    g = (r.groupby("period")
           .agg(strict=("pct_within_deadline", "mean"),
                alt2=("pct_within_alt2", "mean"),
                alt3=("pct_within_alt3", "mean"))
           .reset_index().sort_values("period"))
    pre, post = g[g.period < search_break], g[g.period >= search_break]
    out = {}
    for key, col, pqcol, label in [
            ("primary_strict", "strict", "pct_within_deadline", "7 days from signature (strictest)"),
            ("alt2_lenient", "alt2", "pct_within_alt2", "7 days from hospital receipt"),
            ("alt3_lenient", "alt3", "pct_within_alt3", "the more lenient of 7-from-receipt/14-from-signature")]:
        pre_f, post_f = float(pre[col].mean()), float(post[col].mean())
        pre_v, post_v = round(pre_f, 1), round(post_f, 1)
        chg = round(post_f - pre_f, 1)
        out[key] = {"pre_mean_pct": pre_v, "post_mean_pct": post_v, "change_pp": chg}
    return out


def _tdate(g: pd.DataFrame, t_val: float) -> str:
    """Month label for a time index."""
    row = g.loc[g.t == t_val]
    return row.date.iloc[0].strftime("%Y-%m") if len(row) else f"t={t_val}"


def seg_fit(t, y, b):
    """Segmented regression with Newey-West (HAC, 4 lags) standard errors."""
    D = (t >= b).astype(float)
    tsb = np.where(t >= b, t - b, 0.0)
    X = sm.add_constant(np.column_stack([t, D, tsb]))
    m = sm.OLS(y, X).fit(cov_type="HAC", cov_kwds={"maxlags": 4})
    return m


def seg_fit_ols(t, y, b):
    """The same regression with classical standard errors."""
    D = (t >= b).astype(float)
    tsb = np.where(t >= b, t - b, 0.0)
    X = sm.add_constant(np.column_stack([t, D, tsb]))
    return sm.OLS(y, X).fit()


def seg_fit_paired(t, y, b):
    """Both of the above."""
    return seg_fit(t, y, b), seg_fit_ols(t, y, b)


def ar1_level(y, X):
    """Segmented regression with AR(1) errors (iterated feasible GLS)."""
    r = GLSAR(y, X, rho=1).iterative_fit(maxiter=100)
    if not r.converged:
        raise RuntimeError("GLSAR AR(1) fit did not converge within 100 iterations")
    return r


def ar1_robustness(t, y, b):
    """AR(1) estimates at a given break."""
    D = (t >= b).astype(float)
    tsb = np.where(t >= b, t - b, 0.0)
    X = sm.add_constant(np.column_stack([t, D, tsb]))
    r = ar1_level(y, X)
    ci = r.conf_int()
    return {"level_change_est": round(float(r.params[2]), 2),
            "ci_lo": round(float(ci[2][0]), 2), "ci_hi": round(float(ci[2][1]), 2),
            "p": _pround(r.pvalues[2]),
            "slope_change_est": round(float(r.params[3]), 3),
            "rho_ar1": round(float(np.ravel(r.model.rho)[0]), 3)}


def ar1_forced(g, ycol, cut):
    """AR(1) estimates with the break fixed at a given month."""
    gg = g.dropna(subset=[ycol])
    tt, yy = gg.t.values.astype(float), gg[ycol].values.astype(float)
    cut_t = gg.loc[gg.period == cut, "t"]
    if not len(cut_t):
        return None
    return {"forced_break": cut, **ar1_robustness(tt, yy, float(cut_t.iloc[0]))}


TRIM_FRACTION = 0.15


def _candidates(t, trim=TRIM_FRACTION, min_obs=6):
    """Candidate break months after trimming each end of the series."""
    u = np.unique(t)
    n = len(u)
    k = max(min_obs, int(np.ceil(trim * n)))
    if 2 * k >= n:
        k = min_obs
    cand = u[k: n - k + 1] if n - 2 * k > 0 else u[min_obs: max(min_obs, n - min_obs)]
    return [c for c in cand if (t >= c).sum() >= min_obs and (t < c).sum() >= min_obs]


def grid_break(t, y, trim=TRIM_FRACTION, min_obs=6):
    """Break month with the smallest residual sum of squares."""
    cand = _candidates(t, trim, min_obs)
    ssrs = {b: seg_fit(t, y, b).ssr for b in cand}
    best = min(ssrs, key=ssrs.get)
    return best, cand, ssrs


def sup_wald(t, y, trim=TRIM_FRACTION, min_obs=6, t_to_period=None):
    """Largest joint F for a level and trend change over the candidate months."""
    cand = _candidates(t, trim, min_obs)
    R = np.array([[0, 0, 1, 0], [0, 0, 0, 1]])
    Fs = {b: float(np.ravel(seg_fit(t, y, b).f_test(R).fvalue)[0]) for b in cand}
    ssrs = {b: seg_fit(t, y, b).ssr for b in cand}
    q = R.shape[0]
    bmax = max(Fs, key=Fs.get)
    bssr = min(ssrs, key=ssrs.get)


    mmax, D_ols = seg_fit_paired(t, y, bmax)
    return {
        "sup_F_max_joint": round(Fs[bmax], 1),
        "sup_Wald_max_joint": round(Fs[bmax] * q, 1),
        "sup_F_break_t": float(bmax),
        "sup_F_break_month": t_to_period(bmax) if t_to_period else str(bmax),
        "minSSR_break_t": float(bssr),
        "n_candidate_breaks": len(cand),
        "level_change_at_sup_F_break": round(float(mmax.params[2]), 3),
        "level_change_p_at_sup_F_break": _pround(mmax.pvalues[2]),
        "level_change_p_at_sup_F_break_OLS": _pround(D_ols.pvalues[2]),
        "slope_change_at_sup_F_break": round(float(mmax.params[3]), 4),
        "slope_change_p_at_sup_F_break": _pround(mmax.pvalues[3]),
        "slope_change_p_at_sup_F_break_OLS": _pround(D_ols.pvalues[3]),
        "pre_slope_at_sup_F_break": round(float(mmax.params[1]), 4),
        "post_slope_at_sup_F_break": round(float(mmax.params[1] + mmax.params[3]), 4),
        "p_note": ("These p-values are for the month the search picked and are not adjusted for the search. "
            "Search-adjusted p-values are in model_checks_results.json (multiplicity). Fields ending _OLS use "
            "classical standard errors, the others HAC."),
    }


def analyze(g, ycol, label):
    """Break search, segmented estimates and break-month sensitivity for one outcome."""
    d = g.dropna(subset=[ycol]).copy()
    t, y = d.t.values.astype(float), d[ycol].values.astype(float)
    b, cand, ssrs = grid_break(t, y)
    m, m_ols = seg_fit_paired(t, y, b)
    names = ["const", "pre_slope_per_mo", "level_change", "slope_change_per_mo"]
    ci = m.conf_int()
    ci_ols = m_ols.conf_int()
    coefs = {names[i]: {"est": round(float(m.params[i]), 3),
                        "ci_lo": round(float(ci[i][0]), 3), "ci_hi": round(float(ci[i][1]), 3),
                        "ci_lo_ols": round(float(ci_ols[i][0]), 3), "ci_hi_ols": round(float(ci_ols[i][1]), 3),
                        "p": _pround(m.pvalues[i]),
                        "p_OLS": _pround(m_ols.pvalues[i])} for i in range(4)}
    bdate = _tdate(d, b)
    sens = {}
    for bb in [b + k for k in range(-3, 4)]:
        if (t >= bb).sum() >= 6 and (t < bb).sum() >= 6:
            mm = seg_fit(t, y, bb)
            key = _tdate(d, bb) if (d.t == bb).any() else f"t={bb}"
            sens[key] = round(float(mm.params[2]), 2)
    tend = t.max()
    cf = m.params[0] + m.params[1] * tend
    obs = y[t == tend][0]
    pre = d[d.t < b]
    mp = sm.OLS(pre[ycol].values.astype(float), sm.add_constant(pre.t.values.astype(float))).fit()
    pi = mp.get_prediction(np.array([[1.0, float(tend)]])).summary_frame(alpha=0.05)
    cf_pi = [round(float(pi["obs_ci_lower"].iloc[0]), 1), round(float(pi["obs_ci_upper"].iloc[0]), 1)]
    dw = round(float(durbin_watson(m.resid)), 2)
    lb = acorr_ljungbox(m.resid, lags=[6], return_df=True)
    sw = sup_wald(t, y, t_to_period=lambda tv: _tdate(d, tv))
    _periods = d.period.tolist()
    _pre_end = _periods[_periods.index(bdate) - 1] if bdate in _periods and _periods.index(bdate) > 0 else bdate
    return {
        "outcome": label, "n_months": int(len(d)),
        "break_month_detected": bdate,
        "pre_period": f"{d.period.iloc[0]}..{_pre_end}", "post_period": f"{bdate}..{d.period.iloc[-1]}",
        "level_change_at_break": coefs["level_change"],
        "slope_change_per_month": coefs["slope_change_per_mo"],
        "pre_slope_per_month": coefs["pre_slope_per_mo"],
        "level_change_sensitivity_byBreakMonth": sens,
        "counterfactual_end": round(float(cf), 1), "counterfactual_end_95pi": cf_pi,
        "observed_end": round(float(obs), 1),
        "gap_vs_counterfactual_end": round(float(obs - cf), 1),
        "sup_wald_unadjusted": sw,
        "durbin_watson": dw, "ljung_box_lag6_p": _pround(float(lb["lb_pvalue"].iloc[0])),
        "hac_lags": 4,
        "df_resid": int(m_ols.df_resid),
    }


def sup_wald_critical(t, y, observed, reps=250, seed=20260727, calibration="ar1", trim=TRIM_FRACTION,
                       min_obs=6, resid_override=None, resid_dof=None):
    """Simulated critical value and p-value for the break search, from an AR(1) series without a break."""
    rng = np.random.default_rng(seed)
    if resid_override is not None:
        resid = np.asarray(resid_override, dtype=float)
        dof = resid_dof if resid_dof is not None else max(1, len(resid) - 2)
    else:
        _X = sm.add_constant(np.asarray(t, dtype=float))
        _fit = sm.OLS(y, _X).fit()
        resid = np.asarray(y, dtype=float) - _fit.fittedvalues
        dof = resid_dof if resid_dof is not None else max(1, len(resid) - 2)
    resid_sd = float(np.sqrt(float(np.sum(resid ** 2)) / dof))
    if len(resid) > 1 and np.std(resid[:-1]) > 0:
        rho = float(np.corrcoef(resid[:-1], resid[1:])[0, 1])
        rho = max(-0.98, min(0.98, rho))
    else:
        rho = 0.0
    sigma = resid_sd * np.sqrt(max(1e-12, 1 - rho ** 2))
    n = len(y)
    cand = _candidates(t, trim, min_obs)
    if not cand:
        raise ValueError(f"sup_wald_critical: empty candidate grid (n={n}, trim={trim}, min_obs={min_obs}) -- "
                          f"cannot compute a null distribution with no valid break candidates")
    if not np.isfinite(observed):
        raise ValueError(f"sup_wald_critical: observed statistic is not finite ({observed!r})")
    R = np.array([[0, 0, 1, 0], [0, 0, 0, 1]])
    null_stats = np.empty(reps)
    for i in range(reps):
        sim = np.empty(n)
        sim[0] = rng.normal(0.0, resid_sd)
        eps = rng.normal(0.0, sigma, size=n)
        for k in range(1, n):
            sim[k] = rho * sim[k - 1] + eps[k]
        if not cand:
            null_stats[i] = 0.0
            continue
        Fs = [float(np.ravel(seg_fit(t, sim, b).f_test(R).fvalue)[0]) for b in cand]
        null_stats[i] = 2.0 * max(Fs)
    n_ge = int(np.sum(null_stats >= observed))
    p = (1.0 + n_ge) / (reps + 1.0)
    crit_95 = float(np.sort(null_stats)[int(0.95 * reps)])
    return {
        "p_search_robust": round(p, 4),
        "p_below_05": bool(p < 0.05),
        "crit_pct": 95,
        "crit_value_wald": round(crit_95, 1),
        "critical_value_95pct": round(crit_95, 1),
        "observed": round(float(observed), 1),
        "reps": reps, "seed": seed, "calibration": calibration,
        "rho_used": round(rho, 3),
        "ar1_rho": round(rho, 3),
        "resid_sd_used": round(resid_sd, 3),
    }


def _ramp_design(t, t1, t2):
    """Design matrix for a gradual change between two months."""
    return np.column_stack([np.ones_like(t), t, np.maximum(t - t1, 0.0), np.maximum(t - t2, 0.0)])


def _step_design(t, b):
    """Design matrix for a level and trend change at one month."""
    return np.column_stack([np.ones_like(t), t, (t >= b).astype(float), np.where(t >= b, t - b, 0.0)])


def _ols_ssr(y, X):
    """Residual sum of squares."""
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    e = y - X @ beta
    return float(e @ e), beta


def _gauss_ic(ssr, n, k):
    """Gaussian AIC and BIC."""
    llf = -0.5 * n * (np.log(2 * np.pi * ssr / n) + 1.0)
    return llf, -2 * llf + 2 * k, -2 * llf + np.log(n) * k


def _ar1_exact_llf(y, X):
    """Exact Gaussian AR(1) log-likelihood."""
    from scipy.optimize import minimize_scalar
    n = len(y)

    def negll(rho):
        w = np.sqrt(1.0 - rho * rho)
        ys = np.concatenate([[w * y[0]], y[1:] - rho * y[:-1]])
        Xs = np.vstack([w * X[:1], X[1:] - rho * X[:-1]])
        s, _ = _ols_ssr(ys, Xs)
        return 0.5 * n * (np.log(2 * np.pi * s / n) + 1.0) - 0.5 * np.log(1.0 - rho * rho)

    grid = np.linspace(-0.95, 0.99, 40)
    vals = [negll(r) for r in grid]
    i = int(np.argmin(vals))
    lo, hi = grid[max(0, i - 1)], grid[min(len(grid) - 1, i + 1)]
    res = minimize_scalar(negll, bounds=(lo, hi), method="bounded", options={"xatol": 1e-7})
    best_rho, best_v = (res.x, res.fun) if res.fun <= vals[i] else (grid[i], vals[i])
    return -float(best_v), float(best_rho)


def _ramp_pairs(cand):
    """All ordered pairs of ramp start and end months."""
    return [(a, b) for i, a in enumerate(cand) for b in cand[i + 1:]]


def ramp_vs_step(t, y, t_to_period, trim=TRIM_FRACTION, min_obs=6):
    """Compare a gradual ramp with a single step."""
    t = np.asarray(t, dtype=float)
    y = np.asarray(y, dtype=float)
    n = len(y)
    b_step, cand, _ = grid_break(t, y, trim, min_obs)
    pairs = _ramp_pairs(cand)
    ramp_ssr = {pr: _ols_ssr(y, _ramp_design(t, *pr))[0] for pr in pairs}
    r_best = min(ramp_ssr, key=ramp_ssr.get)
    s_ssr, s_beta = _ols_ssr(y, _step_design(t, b_step))
    r_ssr, r_beta = _ols_ssr(y, _ramp_design(t, *r_best))
    K_STEP, K_RAMP = 4 + 1 + 1, 4 + 2 + 1
    _, s_aic, s_bic = _gauss_ic(s_ssr, n, K_STEP)
    _, r_aic, r_bic = _gauss_ic(r_ssr, n, K_RAMP)
    near = [pr for pr, s in ramp_ssr.items() if n * np.log(s / r_ssr) <= 2.0]

    ml_step = {b: _ar1_exact_llf(y, _step_design(t, b)) for b in cand}
    ml_ramp = {pr: _ar1_exact_llf(y, _ramp_design(t, *pr)) for pr in pairs}
    ms = max(ml_step, key=lambda b: ml_step[b][0])
    mr = max(ml_ramp, key=lambda pr: ml_ramp[pr][0])
    (ms_llf, ms_rho), (mr_llf, mr_rho) = ml_step[ms], ml_ramp[mr]
    k_s, k_r = K_STEP + 1, K_RAMP + 1
    ms_aic, mr_aic = -2 * ms_llf + 2 * k_s, -2 * mr_llf + 2 * k_r
    ms_bic, mr_bic = -2 * ms_llf + np.log(n) * k_s, -2 * mr_llf + np.log(n) * k_r

    lab = t_to_period
    return {
        "n_months": int(n),
        "n_candidate_locations": len(cand),
        "n_ramp_location_pairs": len(pairs),
        "candidate_span": f"{lab(cand[0])}..{lab(cand[-1])}",
        "step": {"break_month": lab(b_step), "ssr": round(s_ssr, 1),
                 "level_change": round(float(s_beta[2]), 2),
                 "slope_change": round(float(s_beta[3]), 3),
                 "aic": round(float(s_aic), 2), "bic": round(float(s_bic), 2)},
        "ramp": {"start_month": lab(r_best[0]), "end_month": lab(r_best[1]),
                 "duration_months": int(r_best[1] - r_best[0]), "ssr": round(r_ssr, 1),
                 "slope_vs_pretrend_per_month": round(float(r_beta[2]), 3),
                 "change_by_ramp_end_vs_pretrend": round(float(r_beta[2] * (r_best[1] - r_best[0])), 2),
                 "aic": round(float(r_aic), 2), "bic": round(float(r_bic), 2)},
        "delta_aic_step_minus_ramp": round(float(s_aic - r_aic), 2),
        "delta_bic_step_minus_ramp": round(float(s_bic - r_bic), 2),
        "ramp_cells_within_2_aic": {"n_cells": len(near),
                                    "start_months": sorted({lab(a) for a, _ in near}),
                                    "end_months": sorted({lab(b) for _, b in near})},
        "ar1_errors": {
            "step": {"break_month": lab(ms), "llf": round(ms_llf, 2), "rho": round(ms_rho, 3),
                     "aic": round(float(ms_aic), 2), "bic": round(float(ms_bic), 2)},
            "ramp": {"start_month": lab(mr[0]), "end_month": lab(mr[1]),
                     "llf": round(mr_llf, 2), "rho": round(mr_rho, 3),
                     "aic": round(float(mr_aic), 2), "bic": round(float(mr_bic), 2)},
            "delta_aic_step_minus_ramp": round(float(ms_aic - mr_aic), 2),
            "delta_bic_step_minus_ramp": round(float(ms_bic - mr_bic), 2),
        },
    }


def ramp_vs_step_null(t, y, reps=999, seed=20260727, trim=TRIM_FRACTION, min_obs=6):
    """Bootstrap test of the ramp's better fit when the step is true."""
    t = np.asarray(t, dtype=float)
    y = np.asarray(y, dtype=float)
    n = len(y)
    b_step, cand, _ = grid_break(t, y, trim, min_obs)
    pairs = _ramp_pairs(cand)
    X0 = _step_design(t, b_step)
    s_ssr, s_beta = _ols_ssr(y, X0)
    r_ssr = min(_ols_ssr(y, _ramp_design(t, *pr))[0] for pr in pairs)
    rho = float(np.ravel(ar1_level(y, X0).model.rho)[0])
    rho = max(-0.98, min(0.98, rho))
    resid_sd = float(np.sqrt(s_ssr / (n - X0.shape[1])))
    sigma = resid_sd * np.sqrt(1.0 - rho ** 2)
    rng = np.random.default_rng(seed)
    E = np.empty((n, reps))
    E[0] = rng.normal(0.0, resid_sd, reps)
    eps = rng.normal(0.0, sigma, (n, reps))
    for k in range(1, n):
        E[k] = rho * E[k - 1] + eps[k]
    Y = (X0 @ s_beta)[:, None] + E
    tot = (Y * Y).sum(axis=0)

    def _min_ssr(designs):
        best = np.full(reps, np.inf)
        for X in designs:
            Q = np.linalg.qr(X)[0]
            z = Q.T @ Y
            best = np.minimum(best, tot - (z * z).sum(axis=0))
        return best

    lr_null = n * np.log(_min_ssr(_step_design(t, b) for b in cand)
                         / _min_ssr(_ramp_design(t, *pr) for pr in pairs))
    lr_obs = float(n * np.log(s_ssr / r_ssr))
    n_ge = int(np.sum(lr_null >= lr_obs))
    return {"observed": round(lr_obs, 2),
            "p_step_null_bootstrap": round((1.0 + n_ge) / (reps + 1.0), 4),
            "crit_value_95pct": round(float(np.sort(lr_null)[int(0.95 * reps)]), 2),
            "reps": reps, "seed": seed,
            "rho_used": round(rho, 3), "resid_sd_used": round(resid_sd, 3)}


def logit_robustness(t, y, b, n):
    """Segmented regression on the logit scale."""
    if not (n > 0).any():
        raise ValueError("logit_robustness: no period has a positive orders_completed count -- "
                          "cannot fill in the missing months.")
    valid_median_n = float(np.median(n[n > 0]))
    n_real = np.where(n > 0, n, valid_median_n)
    cc = 0.5
    count = y / 100.0 * n_real
    pp = (count + cc) / (n_real + 2 * cc)
    ylogit = np.log(pp / (1 - pp))
    m = seg_fit(t, ylogit, b)
    ci = m.conf_int()
    dw = float(durbin_watson(m.resid))
    def _or(v):
        return float(np.exp(v))

    D = (t >= b).astype(float)
    tsb = np.where(t >= b, t - b, 0.0)
    Xw = sm.add_constant(np.column_stack([t, D, tsb]))
    mw = sm.WLS(ylogit, Xw, weights=n_real * pp * (1 - pp)).fit(
        cov_type="HAC", cov_kwds={"maxlags": 4})

    lb = acorr_ljungbox(m.resid, lags=[6], return_df=True)
    return {
        "level_change_logodds": round(float(m.params[2]), 3),
        "level_change_logodds_ci": [round(float(ci[2][0]), 3), round(float(ci[2][1]), 3)],
        "odds_ratio": round(_or(m.params[2]), 1),
        "odds_ratio_ci": [round(_or(ci[2][0]), 1), round(_or(ci[2][1]), 1)],
        "odds_ratio_n_weighted": round(_or(mw.params[2]), 1),
        "durbin_watson": round(dw, 2),
        "ljung_box_lag6_stat": round(float(lb["lb_stat"].iloc[0]), 1),
        "ljung_box_lag6_p": _pround(lb["lb_pvalue"].iloc[0]),
    }


_N_SEARCHES = 0


def facility_decomp(break_period="2024-04"):
    """Before-and-after comparison by facility."""
    df = pd.read_parquet(REPO / "data/derived/wa_trueblood_panel.parquet")
    r = df[(df.stage == "restoration") & (df.setting == "inpatient")
           & (df.facility.isin(["WSH", "ESH", "RTF"]))].copy()
    out = {}
    for fac, s in r.groupby("facility"):
        pre, post = s[s.period < break_period], s[s.period >= break_period]
        out[fac] = {"pre_median_days": round(float(pre.median_days_to_completion.median()), 1),
                    "post_median_days": round(float(post.median_days_to_completion.median()), 1),
                    "pre_pct_within": round(float(pre.pct_within_deadline.mean()), 1),
                    "post_pct_within": round(float(post.pct_within_deadline.mean()), 1)}
    return out


def evaluation_services(search_break: str):
    """The same analysis for jail-based and inpatient evaluation."""
    out = {}
    for setting in ["jail", "inpatient"]:
        g = series_for(stage="evaluation", facility="TOTAL", setting=setting)
        g = g.dropna(subset=["comp"]).reset_index(drop=True)
        if len(g) < 14:
            out[setting] = {"note": f"insufficient ({len(g)} months)"}; continue
        res = analyze(g, "comp", f"evaluation/{setting}")
        res_med = analyze(g, "med", f"evaluation/{setting} median-days")
        bk = res["break_month_detected"]

        def _split(cut):
            """Means and medians before and after a month."""
            pre, post = g[g.period < cut], g[g.period >= cut]
            if not len(pre) or not len(post):
                return None
            return {
                "split_at": cut,
                "pre_mean_comp": round(float(pre.comp.mean()), 1),
                "post_mean_comp": round(float(post.comp.mean()), 1),
                "change_pp": round(float(post.comp.mean() - pre.comp.mean()), 1),
                "pre_median_days": round(float(pre.med.median()), 1),
                "post_median_days": round(float(post.med.median()), 1),
                "change_median_days": round(float(post.med.median() - pre.med.median()), 1),
            }

        def _seg_level_at(ycol, cut):
            """Segmented estimates with the break fixed at a given month."""
            gg = g.dropna(subset=[ycol])
            tt, yy = gg.t.values.astype(float), gg[ycol].values.astype(float)
            cut_t = gg.loc[gg.period == cut, "t"]
            if not len(cut_t):
                return None
            m, m_ols = seg_fit_paired(tt, yy, float(cut_t.iloc[0]))
            return {"forced_break": cut,
                    "level_change": round(float(m.params[2]), 3),
                    "level_change_p": _pround(m.pvalues[2]),
                    "level_change_p_OLS": _pround(m_ols.pvalues[2]),
                    "slope_change": round(float(m.params[3]), 4),
                    "slope_change_p": _pround(m.pvalues[3]),
                    "slope_change_p_OLS": _pround(m_ols.pvalues[3])}

        out[setting] = {
            "deadline_days": 14 if setting == "jail" else 7,
            "n_months": int(len(g)),
            "break": bk,
            "level_change_pp": res["level_change_at_break"]["est"],
            "p": res["level_change_at_break"]["p"],
            "p_OLS": res["level_change_at_break"]["p_OLS"],
            "sup_wald_unadjusted": res["sup_wald_unadjusted"],
            "median_days_sup_wald": res_med["sup_wald_unadjusted"],
            "at_own_break": _split(bk),
            "at_search_break": _split(search_break),
            "seg_level_at_search_break_comp": _seg_level_at("comp", search_break),
            "seg_level_at_search_break_med": _seg_level_at("med", search_break),
        }
    g_restoration = series().dropna(subset=["comp"]).reset_index(drop=True)

    def _split_restoration(cut):
        """Means and medians before and after a month, restoration."""
        pre, post = g_restoration[g_restoration.period < cut], g_restoration[g_restoration.period >= cut]
        if not len(pre) or not len(post):
            return None
        return {
            "split_at": cut,
            "pre_mean_comp": round(float(pre.comp.mean()), 1),
            "post_mean_comp": round(float(post.comp.mean()), 1),
            "change_pp": round(float(post.comp.mean() - pre.comp.mean()), 1),
            "pre_median_days": round(float(pre.med.median()), 1),
            "post_median_days": round(float(post.med.median()), 1),
            "change_median_days": round(float(post.med.median() - pre.med.median()), 1),
        }

    def _seg_level_at_restoration(ycol, cut):
        """Segmented estimates at a given month, restoration."""
        gg = g_restoration.dropna(subset=[ycol])
        tt, yy = gg.t.values.astype(float), gg[ycol].values.astype(float)
        cut_t = gg.loc[gg.period == cut, "t"]
        if not len(cut_t):
            return None
        m, m_ols = seg_fit_paired(tt, yy, float(cut_t.iloc[0]))
        return {"forced_break": cut,
                "level_change": round(float(m.params[2]), 3),
                "level_change_p": _pround(m.pvalues[2]),
                "level_change_p_OLS": _pround(m_ols.pvalues[2]),
                "slope_change": round(float(m.params[3]), 4),
                "slope_change_p": _pround(m.pvalues[3]),
                "slope_change_p_OLS": _pround(m_ols.pvalues[3])}

    out["restoration_series_at_search_break"] = _split_restoration(search_break)
    out["restoration_seg_level_at_search_break_med"] = _seg_level_at_restoration("med", search_break)
    return out


def main(check: bool = False):
    """Run all analyses and write its_results.json."""
    g = series()
    primary = analyze(g, "comp", "% within 7-day limit")
    secondary = analyze(g, "med", "median days to restoration admission")
    search_break = primary["break_month_detected"]

    d = g.dropna(subset=["comp"])
    t, y, n = d.t.values.astype(float), d.comp.values.astype(float), d.n.values.astype(float)

    b_t = d.loc[d.period == search_break, "t"]
    logit_rob = (logit_robustness(t, y, float(b_t.iloc[0]), n) if len(b_t) else None)
    ramp_step = {}
    for name, ycol, own in (("median_days", "med", secondary),
                               ("pct_within_7day", "comp", primary)):
        _dd = g.dropna(subset=[ycol]).reset_index(drop=True)
        _tt, _yy = _dd.t.values.astype(float), _dd[ycol].values.astype(float)
        det = ramp_vs_step(_tt, _yy, lambda tv, _dd=_dd: _tdate(_dd, tv))
        if det["step"]["break_month"] != own["break_month_detected"]:
            raise RuntimeError(f"ramp_vs_step({ycol}): step side {det['step']['break_month']} != "
                               f"the series' own break {own['break_month_detected']}")
        null = ramp_vs_step_null(_tt, _yy, reps=999, seed=20260727)
        ramp_step[name] = {**det, "step_null_bootstrap": null}

    ev_services = evaluation_services(search_break)

    def_sens = definition_sensitivity(search_break)

    fdecomp = facility_decomp()

    n_searches = 6
    out = {
        "series": "WA Trueblood statewide inpatient RESTORATION (order->admission); monthly",
        "span": f"{g.period.iloc[0]}..{g.period.iloc[-1]}",
        "design": "segmented regression ITS, data-driven break (min-SSR), Newey-West HAC SEs (lag 4), "
                  f"trimmed candidate search (TRIM_FRACTION={TRIM_FRACTION})",
        "search_break_detected": search_break,
        "terminology_note": ("'primary' and 'secondary' in this file's keys name the outcome series "
                             "(on-time share and median wait), not a preferred model. The "
                             "single-break HAC estimate stored here is one of several "
                             "specifications; its size depends on the model, and the range is in "
                             "model_checks_results.json. No model is primary."),
        "primary_pct_within_7day": primary,
        "secondary_median_days": secondary,
        "robustness": {
            "logit_scale_primary": logit_rob,
            "per_facility_decomposition_break2024_04": fdecomp,
            "evaluation_services": ev_services,
            "ramp_vs_step": ramp_step,
        },
        "definition_sensitivity": def_sens,
        "n_break_searches": n_searches,
        "note_on_p_values": ("The six break searches in this file are part of a family of 13. No p-value for these searches is "
            "adjusted here for searching over months or for the number of searches; model_checks_results.json "
            "(multiplicity, backlog) gives both. The p-value for a step against a gradual change "
            "(step_null_bootstrap) does repeat the search over months in each simulated series."),
        "note_on_size": ("The median wait fell over several months, not in one step. Part of the rise in the on-time share is "
            "that fall crossing the 7-day limit, and its size depends on the break month and the model."),
        "design_note": ("One state and no comparison group assigned at random: the results show timing, not cause."),
    }

    _here = Path(__file__).resolve().parent
    out_path = (_here.parent / "outputs") / "its_results.json"

    if check:
        _here = Path(__file__).resolve().parent
        _check_path = (_here.parent / "outputs") / "its_results.json"
        if not _check_path.exists():
            print(f"NO {_check_path.name} — run without --check first"); return 1
        saved = json.loads(_check_path.read_text())
        fresh = json.dumps(out, sort_keys=True)
        if json.dumps(saved, sort_keys=True) != fresh:
            print("FAIL its_analysis.py --check: fresh re-execution does not match the saved "
                  "its_results.json"); return 1
        print("OK its_analysis.py --check: fresh re-execution matches saved its_results.json")
        return 0

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2))
    return out


if __name__ == "__main__":
    if "--check" in sys.argv:
        sys.exit(main(check=True))
    main()
