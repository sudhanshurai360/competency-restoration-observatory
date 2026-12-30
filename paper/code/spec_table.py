"""Specification table: the on-time change at April 2024 under each model, with coverage simulations, month weights,
error structures and the precision of the break month. Writes ../outputs/spec_table_results.json and .csv.

The label 'single break (primary)' names the plain single-break model; it does not mark a preferred model."""
import json, sys
from pathlib import Path
import numpy as np
import statsmodels.api as sm
from statsmodels.stats.diagnostic import acorr_ljungbox

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
import its_analysis as ITS

OUT_JSON = HERE.parents[1] / "outputs" / "spec_table_results.json"
OUT_CSV = HERE.parents[1] / "outputs" / "spec_table_results.csv"
BREAK, DEC18, JAN20, RUNUP = "2024-04", "2018-12", "2020-01", "2023-12"
N_SIMS, SEED = 1000, 20260727


def tt(g, p):
    """Time index of a month."""
    return float(g.loc[g.period == p, "t"].iloc[0])


def design(g, t, pre_steps=(), runup=False):
    """Design matrix for a level and trend change in April 2024, with optional earlier steps and run-up."""
    b = tt(g, BREAK)
    D = (t >= b).astype(float); tsb = np.where(t >= b, t - b, 0.0)
    cols, names = [t, D, tsb], ["t", "step", "slope_change"]
    for p in pre_steps:
        cols.append((t >= tt(g, p)).astype(float)); names.append(f"pre_step_{p}")
    if runup:
        r0 = tt(g, RUNUP)
        cols.append(np.clip(t - r0, 0, b - r0) * (t < b) ); names.append("runup")
    return sm.add_constant(np.column_stack(cols)), ["const"] + names


def gauss_aic(ssr, n, k):
    """Gaussian AIC from the residual sum of squares."""
    return n * np.log(ssr / n) + 2 * k


def fit_row(label, g, y, t, X, names, weights=None):
    """One row of the table."""
    j = names.index("step")
    if weights is None:
        hac = sm.OLS(y, X).fit(cov_type="HAC", cov_kwds={"maxlags": 4})
        ols = sm.OLS(y, X).fit()
    else:
        hac = sm.WLS(y, X, weights=weights).fit(cov_type="HAC", cov_kwds={"maxlags": 4})
        ols = sm.WLS(y, X, weights=weights).fit()
    row = {"model": label, "n": int(len(y)), "break": BREAK,
           "ols_step": round(float(hac.params[j]), 1),
           "pre_slope": round(float(hac.params[names.index("t")]), 3),
           "hac_ci": [round(float(v), 1) for v in hac.conf_int()[j]],
           "classical_ci": [round(float(v), 1) for v in ols.conf_int()[j]],
           "hac_se_vs_classical_pct": round(100 * (hac.bse[j] / ols.bse[j] - 1), 1),
           "ssr": round(float(ols.ssr), 0),
           "aic_gauss": round(float(gauss_aic(ols.ssr, len(y), X.shape[1])), 1),
           "lb_ols_lag6_p": round(float(acorr_ljungbox(ols.resid, lags=[6]).lb_pvalue.iloc[0]), 4)}
    if weights is None:
        ar = ITS.ar1_level(y, X)
        e = ar.model.whiten(y) - ar.model.whiten(X) @ ar.params
        row.update({"ar1_step": round(float(ar.params[j]), 1),
                    "ar1_ci": [round(float(v), 1) for v in ar.conf_int()[j]],
                    "rho": round(float(np.ravel(ar.model.rho)[0]), 3),
                    "lb_ar1_lag6_p": round(float(acorr_ljungbox(e, lags=[6]).lb_pvalue.iloc[0]), 4),
                    "lb_ar1_lag12_p": round(float(acorr_ljungbox(e, lags=[12]).lb_pvalue.iloc[0]), 4)})
    return row, ols


def coverage(y, X, j, rho, ols, seed):
    """Share of simulated 95% intervals that contain the true change (HAC, AR(1))."""
    rng = np.random.default_rng(seed); n = len(y)
    innov = float(np.std(ols.resid)) * np.sqrt(1 - rho ** 2); truth = float(ols.params[j])
    hh = ah = 0
    for _ in range(N_SIMS):
        eps = rng.normal(0, innov, n); s = np.empty(n); s[0] = eps[0] / np.sqrt(1 - rho ** 2)
        for k in range(1, n): s[k] = rho * s[k - 1] + eps[k]
        ys = ols.fittedvalues + s
        lo, hi = sm.OLS(ys, X).fit(cov_type="HAC", cov_kwds={"maxlags": 4}).conf_int()[j]; hh += lo <= truth <= hi
        try:
            lo, hi = ITS.ar1_level(ys, X).conf_int()[j]; ah += lo <= truth <= hi
        except RuntimeError:
            pass
    return round(100 * hh / N_SIMS, 1), round(100 * ah / N_SIMS, 1)


def main():
    """Build the table and save it."""
    g = ITS.series().dropna(subset=["comp"]).reset_index(drop=True)
    t, y, n_c = g.t.values.astype(float), g.comp.values.astype(float), g.n.values.astype(float)
    rows, cov = [], {}
    specs = [("single break (primary)", ()), ("+ January 2020 step", (JAN20,)),
             ("+ December 2018 and January 2020 steps", (DEC18, JAN20))]
    for i, (label, pre) in enumerate(specs):
        X, names = design(g, t, pre)
        row, ols = fit_row(label, g, y, t, X, names)
        if i == 0:
            assert row["ols_step"] == 80.0 and row["hac_ci"] == [73.6, 86.3], row
            assert row["ar1_step"] == 71.3 and row["ar1_ci"] == [62.3, 80.3] and abs(row["rho"] - 0.606) < 0.002, row
        cov[label] = dict(zip(["hac_coverage_pct", "ar1_coverage_pct"],
                              coverage(y, X, names.index("step"), row["rho"], ols, SEED + i)))
        row.update(cov[label]); rows.append(row)
    for label, pre in [("run-up then jump", ()), ("run-up then jump + both pre-period steps", (DEC18, JAN20))]:
        X, names = design(g, t, pre, runup=True); row, ols = fit_row(label, g, y, t, X, names)
        i = int(np.where(t == tt(g, BREAK))[0][0])
        row["fitted_march_to_april_jump"] = round(float(ols.fittedvalues[i] - ols.fittedvalues[i - 1]), 1)
        ar = ITS.ar1_level(y, X); fa = X @ ar.params
        row["ar1_fitted_march_to_april_jump"] = round(float(fa[i] - fa[i - 1]), 1)
        rows.append(row)
    X, names = design(g, t)
    w = n_c.copy()
    for _ in range(50):
        fp = np.clip(sm.WLS(y, X, weights=w).fit().fittedvalues / 100, 0.01, 0.99)
        w_new = n_c / (fp * (1 - fp))
        if np.allclose(w_new, w, rtol=1e-8): break
        w = w_new
    for label, wt in [("completion-weighted", n_c), ("binomial-weighted (fitted p)", w)]:
        row, _ = fit_row(label, g, y, t, X, names, weights=wt); rows.append(row)
    wmean = lambda m: float(np.sum(y[m] * n_c[m]) / np.sum(n_c[m]))
    b = tt(g, BREAK)
    extras = {"raw_change": round(float(y[t >= b].mean() - y[t < b].mean()), 1),
              "raw_change_vs_2020_2024_regime": round(float(y[t >= b].mean() - y[(t >= tt(g, JAN20)) & (t < b)].mean()), 1),
              "completion_weighted_means": [round(wmean(t < b), 1), round(wmean(t >= b), 1)],
              "pre_max_pct": float(y[t < b].max()), "post_min_pct": float(y[t >= b].min()),
              "n_candidate_breaks_rule": "ceil(0.15*n) trimmed from each end, floor 6; n=105 -> 74 candidates"}
    from statsmodels.tsa.arima.model import ARIMA
    err_rows = []
    for label, pre, ru in [(s[0], s[1], False) for s in specs] + [("run-up then jump", (), True),
                                                                   ("run-up then jump + both pre-period steps", (DEC18, JAN20), True)]:
        X, names = design(g, t, pre, runup=ru); j = names.index("step")
        for order in [(1, 0, 0), (2, 0, 0), (1, 0, 1)]:
            r = ARIMA(y, exog=X[:, 1:], order=order, trend="c").fit(method_kwargs={"maxiter": 5000})
            ci = r.conf_int()
            err_rows.append({"model": label, "errors": {(1, 0, 0): "AR(1)", (2, 0, 0): "AR(2)", (1, 0, 1): "ARMA(1,1)"}[order],
                             "step": round(float(r.params[j]), 1), "ci": [round(float(ci[j][0]), 1), round(float(ci[j][1]), 1)],
                             "aic": round(float(r.aic), 1)})
    rng = np.random.default_rng(SEED)
    sel = {}
    for label, pre, ru in [("single break (primary)", (), False), ("run-up then jump", (), True)]:
        X, names = design(g, t, pre, runup=ru); ols = sm.OLS(y, X).fit(); rho = float(np.ravel(ITS.ar1_level(y, X).model.rho)[0])
        innov = float(np.std(ols.resid)) * np.sqrt(1 - rho ** 2); hits = 0; n = len(y); target = tt(g, BREAK)
        for _ in range(500):
            eps = rng.normal(0, innov, n); s = np.empty(n); s[0] = eps[0] / np.sqrt(1 - rho ** 2)
            for k in range(1, n): s[k] = rho * s[k - 1] + eps[k]
            b_hat = ITS.grid_break(t, ols.fittedvalues + s)[0]
            hits += int(b_hat == target)
        sel[label] = {"reps": 500, "selected_april_2024": hits}
    extras["error_structure_rows"] = err_rows
    extras["error_structure_range"] = [min(r["step"] for r in err_rows), max(r["step"] for r in err_rows),
                                       min(r["ci"][0] for r in err_rows)]
    extras["break_selection_simulation"] = sel
    X, names = design(g, t); ols = sm.OLS(y, X).fit(); d = float(ols.params[names.index("step")])
    s2 = float(np.var(ols.resid, ddof=X.shape[1])); rho1 = rows[0]["rho"]; lr = s2 * (1 + rho1) / (1 - rho1)
    extras["bai_break_date"] = {"step": round(d, 1), "half_width_iid_months": round(11 * s2 / d ** 2, 3),
                                "half_width_ar1_longrun_months": round(11 * lr / d ** 2, 3),
                                "integer_interval": "March-May 2024 under both (floor of half-width is 0)"}
    extras["runup_delta_aic_vs_step_ols"] = round(rows[0]["aic_gauss"] - rows[3]["aic_gauss"], 1)
    json.dump({"rows": rows, "extras": extras}, open(OUT_JSON, "w"), indent=1)
    import csv
    keys = sorted({k for r in rows for k in r}, key=lambda k: (list(rows[0].keys()).index(k) if k in rows[0] else 99, k))
    with open(OUT_CSV, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys, lineterminator="\n"); w.writeheader(); [w.writerow(r) for r in rows]
    for r in rows: print(r)
    print(extras)


if __name__ == "__main__":
    main()
