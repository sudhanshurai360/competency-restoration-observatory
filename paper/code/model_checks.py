"""Further checks on the April 2024 change in the on-time share: different models, comparison with jail evaluation, how much
would remain if part of the change were a reporting artifact, earlier end dates, and correction for the number of searches.

Five sections, each written to ../outputs/model_checks_results.json:
  models        level change under each mean model and error structure, by break month, with the March-to-April 2024
                jump, residual diagnostics and interval coverage
  comparator    restoration minus jail evaluation, the reporting-artifact question, baseline windows, and leaving out
                months around April 2024
  realtime      break month and search-adjusted p when the series ends in March 2024, or in June 2024 or any later month
  multiplicity  search-adjusted p for the nine timeliness searches, and each p multiplied by 13 (these nine and the
                four in backlog)
  backlog       the four searches on the long-wait count, and two repeated with June 2019 added

Where a key contains 'on_time', it names the outcome (the on-time share), not a preferred model.

Usage: python model_checks.py [section ...]     (default: all sections)"""
import json, sys, warnings
from pathlib import Path
import numpy as np
import pandas as pd
import statsmodels.api as sm
from statsmodels.stats.diagnostic import acorr_ljungbox
from statsmodels.stats.stattools import durbin_watson
from statsmodels.tsa.arima.model import ARIMA

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
import its_analysis as ITS

warnings.filterwarnings("ignore")
OUT = HERE.parents[1] / "outputs" / "model_checks_results.json"
BREAK, RUNUP, PRE = "2024-04", "2023-12", ("2018-12", "2020-01")
SEED = 20260727
SPECS = {"single_break": {},
         "single_break_plus_pre_steps": {"pre": PRE},
         "runup": {"runup": RUNUP},
         "runup_plus_pre_steps": {"pre": PRE, "runup": RUNUP}}


def r1(v): return round(float(v), 1)
def r3(v): return round(float(v), 3)
def ci1(c): return [r1(c[0]), r1(c[1])]


def load():
    g = ITS.series().dropna(subset=["comp"]).reset_index(drop=True)
    t, y = g.t.values.astype(float), g.comp.values.astype(float)
    return g, t, y, dict(zip(g.period, t))


def design(t, T, brk=BREAK, pre=(), runup=None):
    b = T[brk]
    cols, names = [t, (t >= b).astype(float), np.where(t >= b, t - b, 0.0)], ["t", "step", "slope_change"]
    for p in pre:
        cols.append((t >= T[p]).astype(float)); names.append(f"pre_{p}")
    if runup:
        r0 = T[runup]; cols.append(np.clip(t - r0, 0, b - r0) * (t < b)); names.append("runup")
    return sm.add_constant(np.column_stack(cols)), ["const"] + names


def whitened(fit, y, X):
    return fit.model.whiten(y) - fit.model.whiten(X) @ fit.params


def arma_fit(y, X, order):
    return ARIMA(y, exog=X[:, 1:], order=order, trend="c").fit(method_kwargs={"maxiter": 5000})


def coverage(y, X, j, order, reps, seed):
    """Nominal-95% coverage of the step when the true errors are the ARMA model fitted to the data."""
    f = arma_fit(y, X, order); k = X.shape[1]
    mu, truth, s2 = X @ f.params[:k], f.params[j], f.params[-1]
    ar, ma = np.r_[f.arparams, 0, 0][:2], np.r_[f.maparams, 0, 0][:2]
    rng = np.random.default_rng(seed); n = len(y); hit = {"hac": 0, "ar1": 0}; done = {"hac": 0, "ar1": 0}
    for _ in range(reps):
        e = rng.normal(0, np.sqrt(s2), n + 200); u = np.zeros(n + 200)
        for i in range(2, n + 200):
            u[i] = ar[0] * u[i - 1] + ar[1] * u[i - 2] + e[i] + ma[0] * e[i - 1] + ma[1] * e[i - 2]
        ys = mu + u[200:]
        lo, hi = sm.OLS(ys, X).fit(cov_type="HAC", cov_kwds={"maxlags": 4}).conf_int()[j]
        hit["hac"] += lo <= truth <= hi; done["hac"] += 1
        try:
            lo, hi = ITS.ar1_level(ys, X).conf_int()[j]; hit["ar1"] += lo <= truth <= hi; done["ar1"] += 1
        except RuntimeError:
            pass
    return {"reps": reps, "hac_pct": r1(100 * hit["hac"] / done["hac"]),
            "ar1_pct": r1(100 * hit["ar1"] / done["ar1"]), "ar1_converged": done["ar1"]}


def section_models():
    g, t, y, T = load(); out = {}
    for name, kw in SPECS.items():
        X, nm = design(t, T, **kw); j = nm.index("step")
        o = sm.OLS(y, X).fit(); h = sm.OLS(y, X).fit(cov_type="HAC", cov_kwds={"maxlags": 4})
        a = ITS.ar1_level(y, X); e = whitened(a, y, X)
        row = {"ols_step": r1(o.params[j]), "classical_ci": ci1(o.conf_int()[j]), "hac_ci": ci1(h.conf_int()[j]),
               "ols_dw": round(float(durbin_watson(o.resid)), 2),
               "ols_lb6_p": float(f"{acorr_ljungbox(o.resid, lags=[6]).lb_pvalue.iloc[0]:.2g}"),
               "ar1_step": r1(a.params[j]), "ar1_ci": ci1(a.conf_int()[j]), "ar1_rho": r3(np.ravel(a.model.rho)[0]),
               "ar1_lb6_p": round(float(acorr_ljungbox(e, lags=[6]).lb_pvalue.iloc[0]), 2)}
        if name == "single_break":
            assert row["ols_step"] == 80.0 and row["hac_ci"] == [73.6, 86.3], row
            assert row["ar1_step"] == 71.3 and row["ar1_ci"] == [62.3, 80.3], row
        if kw.get("runup"):
            c = np.zeros(X.shape[1]); c[nm.index("t")] = c[j] = 1; c[nm.index("runup")] = -(T[BREAK] - T[RUNUP] - 1)
            tst = a.t_test(c); row["ar1_march_to_april_jump"] = r1(np.ravel(tst.effect)[0])
            row["ar1_march_to_april_jump_ci"] = ci1(np.ravel(tst.conf_int()))
        row["exact_ml"] = {}
        for lab, od in [("AR(1)", (1, 0, 0)), ("AR(2)", (2, 0, 0)), ("AR(3)", (3, 0, 0)), ("ARMA(1,1)", (1, 0, 1))]:
            f = arma_fit(y, X, od)
            row["exact_ml"][lab] = {"step": r1(f.params[j]), "ci": ci1(f.conf_int()[j]), "aic": r1(f.aic)}
        row["by_break_month"] = {}
        for b in ["2024-01", "2024-02", "2024-03", "2024-04", "2024-05", "2024-06", "2024-07"]:
            if kw.get("runup") and T[b] - T[RUNUP] < 2:
                continue
            Xb, nb = design(t, T, brk=b, **kw)
            ob = sm.OLS(y, Xb).fit(); cell = {"ols_step": r1(ob.params[2])}
            try:
                ab = ITS.ar1_level(y, Xb); cell.update(ar1_step=r1(ab.params[2]), ar1_ci=ci1(ab.conf_int()[2]))
            except RuntimeError:
                cell["ar1_step"] = None
            row["by_break_month"][b] = cell
        out[name] = row
    X, nm = design(t, T); out["single_break"]["coverage_if_errors_ARMA11"] = coverage(y, X, 2, (1, 0, 1), 1000, SEED)
    X, nm = design(t, T, pre=PRE, runup=RUNUP)
    out["runup_plus_pre_steps"]["coverage_if_errors_ARMA11"] = coverage(y, X, 2, (1, 0, 1), 1000, SEED)
    steps = [c["step"] for m in SPECS for c in out[m]["exact_ml"].values()]
    lows = [c["ci"][0] for m in SPECS for c in out[m]["exact_ml"].values()]
    out["exact_ml_step_range"], out["exact_ml_lowest_ci_bound"] = [min(steps), max(steps)], min(lows)
    return out


def section_comparator():
    g, t, y, T = load()
    c = ITS.series_for("evaluation", "TOTAL", "jail").dropna(subset=["comp"]).reset_index(drop=True)
    assert list(c.period) == list(g.period)
    P = pd.DataFrame({"period": g.period, "t": t, "rest": y, "jail": c.comp.astype(float)}); P["d"] = P.rest - P.jail
    post = (P.period >= BREAK).values

    def larger_se(yv, X, j):
        o = sm.OLS(yv, X).fit(); h = sm.OLS(yv, X).fit(cov_type="HAC", cov_kwds={"maxlags": 4})
        m = h if h.bse[j] >= o.bse[j] else o
        return {"est": r1(m.params[j]), "ci": ci1(m.conf_int()[j]), "se_used": "HAC" if m is h else "classical"}

    m = {f"{s}_{w}": float(P.loc[k, s].mean()) for s in ("rest", "jail") for w, k in (("pre", ~post), ("post", post))}
    G, Gj = m["rest_post"] - m["rest_pre"], m["jail_post"] - m["jail_pre"]
    late = lambda gain, pre: gain / (100 - pre)
    lo = lambda p: np.log(p / (100 - p)); inv = lambda x: 100 / (1 + np.exp(-x))
    out = {"means": {k: round(v, 2) for k, v in m.items()}, "restoration_gain": r1(G), "comparator_gain": r1(Gj),
           "difference_in_means": larger_se(P.d.values, sm.add_constant(post.astype(float)), 1),
           "segmented_difference": larger_se(P.d.values, design(t, T)[0], 2)}
    a = ITS.ar1_level(P.d.values, sm.add_constant(post.astype(float)))
    out["difference_in_means_ar1"] = {"est": r1(a.params[1]), "ci": ci1(a.conf_int()[1]), "rho": r3(np.ravel(a.model.rho)[0])}
    prop, odds = late(Gj, m["jail_pre"]) * (100 - m["rest_pre"]), inv(lo(m["rest_pre"]) + lo(m["jail_post"]) - lo(m["jail_pre"])) - m["rest_pre"]
    out["artifact_share_surviving_pct"] = {"same_points": r1(100 * (G - Gj) / G),
                                           "same_odds_ratio": r1(100 * (G - odds) / G),
                                           "same_proportional_cut_in_late_share": r1(100 * (G - prop) / G)}
    out["artifact_breakeven_multiplier"] = {
        "points": round(G / Gj, 2), "log_odds": round((lo(m["rest_post"]) - lo(m["rest_pre"])) / (lo(m["jail_post"]) - lo(m["jail_pre"])), 2),
        "proportional_late_share": round(late(G, m["rest_pre"]) / late(Gj, m["jail_pre"]), 2)}
    out["by_baseline_window"] = {}
    for n_pre, n_post in [(a, b) for a in (75, 36, 24, 12) for b in (30, 12)]:
        q, s = P[~post].tail(n_pre), P[post].head(n_post)
        gr, gj = s.rest.mean() - q.rest.mean(), s.jail.mean() - q.jail.mean()
        out["by_baseline_window"][f"last_{n_pre}_before_first_{n_post}_after"] = {
            "difference": r1(gr - gj), "points_survival_pct": r1(100 * (gr - gj) / gr),
            "odds_survival_pct": r1(100 * (gr - (inv(lo(q.rest.mean()) + lo(s.jail.mean()) - lo(q.jail.mean())) - q.rest.mean())) / gr),
            "proportional_survival_pct": r1(100 * (gr - late(gj, q.jail.mean()) * (100 - q.rest.mean())) / gr)}
    out["excluding_months_around_break"] = {}
    for w in (2, 3, 4, 6):
        keep = (np.abs(t - T[BREAK]) > w); X = design(t, T)[0][keep]
        out["excluding_months_around_break"][f"plus_minus_{w}"] = {
            k: larger_se(P.loc[keep, k].values, X, 2) for k in ("rest", "jail", "d")}
    return out


class SupWald:
    """HAC(4) sup-Wald over trimmed candidate months, vectorised over simulated series."""
    def __init__(self, t, min_obs=6):
        self.t, self.n = np.asarray(t, float), len(t)
        self.cand = ITS._candidates(self.t, ITS.TRIM_FRACTION, min_obs); self.parts = []
        for b in self.cand:
            X = sm.add_constant(np.column_stack([self.t, self.t >= b, np.where(self.t >= b, self.t - b, 0.0)]).astype(float),
                                has_constant="add")
            XtXi = np.linalg.inv(X.T @ X); self.parts.append((X, XtXi, XtXi @ X.T))

    def path(self, Y, L=4):
        Y = np.asarray(Y, float); Y = Y[:, None] if Y.ndim == 1 else Y; out = np.empty((len(self.cand), Y.shape[1]))
        for j, (X, XtXi, M) in enumerate(self.parts):
            B = M @ Y; U = X[:, :, None] * (Y - X @ B)[:, None, :]; S = np.einsum("tir,tjr->ijr", U, U)
            for l in range(1, L + 1):
                Gm = np.einsum("tir,tjr->ijr", U[l:], U[:-l]); S += (1 - l / (L + 1)) * (Gm + Gm.transpose(1, 0, 2))
            V = np.einsum("ai,ijr,bj->abr", XtXi[2:4], S, XtXi[2:4]); p, q, s = V[0, 0], V[0, 1], V[1, 1]; r = B[2:4]
            out[j] = (s * r[0] ** 2 - 2 * q * r[0] * r[1] + p * r[1] ** 2) / (p * s - q * q)
        return out

    def null(self, rho, reps, seed, batch=5000):
        """Stationary AR(1) no-break null; the statistic does not depend on scale or linear trend."""
        rng = np.random.default_rng(seed); res = []
        for s in range(0, reps, batch):
            r = min(batch, reps - s); Y = np.sqrt(1 - rho ** 2) * rng.normal(size=(self.n, r)); Y[0] = rng.normal(size=r)
            for k in range(1, self.n):
                Y[k] += rho * Y[k - 1]
            res.append(self.path(Y).max(axis=0))
        return np.concatenate(res)


def rho_of(e): return float(np.clip(np.corrcoef(e[:-1], e[1:])[0, 1], -0.98, 0.98))


def search(t, y, reps, seed, min_obs=6, segmented=False):
    fs = SupWald(t, min_obs); path = fs.path(y)[:, 0]; obs = float(path.max())
    assert abs(obs - 2 * ITS.sup_wald(t, y, min_obs=min_obs)["sup_F_max_joint"]) < 0.2, "fast sup-Wald != its_analysis"
    ssr = [float(np.sum((y - X @ (M @ y)) ** 2)) for X, _, M in fs.parts]; i = int(np.argmin(ssr))
    if segmented:
        X, _, M = fs.parts[i]; rho = rho_of(y - X @ (M @ y))
    else:
        rho = rho_of(sm.OLS(y, sm.add_constant(t)).fit().resid)
    nl = fs.null(rho, reps, seed); n_ge = int(np.sum(nl >= obs))
    return {"n": len(y), "candidates": len(fs.cand), "sup_wald": r1(obs), "rho_null": r3(rho),
            "p": float(f"{(1 + n_ge) / (reps + 1):.3g}"), "p_adjusted_for_13_searches": float(f"{min(1, 13 * (1 + n_ge) / (reps + 1)):.3g}"), "reps": reps, "minssr_t": float(fs.cand[i]), "supf_t": float(fs.cand[int(path.argmax())])}


def section_realtime():
    g, t, y, T = load(); inv = {v: k for k, v in T.items()}; rows = []
    for i, e in enumerate(p for p in g.period if p == "2024-03" or p >= "2024-06"):
        k = int(T[e]) + 1; s = search(t[:k], y[:k], 5000, SEED + i)
        cand = [inv[c] for c in ITS._candidates(t[:k], ITS.TRIM_FRACTION, 6)]
        rows.append({"series_ends": e, "months_since_april_2024_inclusive": max(0, int(T[e] - T[BREAK]) + 1), "last_candidate": cand[-1],
                     "april_2024_is_candidate": BREAK in cand, "minssr_break": inv[s["minssr_t"]], "supf_break": inv[s["supf_t"]],
                     "p_search_robust": s["p"]})
    first = next(r["series_ends"] for r in rows if r["april_2024_is_candidate"])
    lock = next(r["series_ends"] for i, r in enumerate(rows) if all(q["minssr_break"] == BREAK for q in rows[i:]))
    return {"reps_per_end_date": 5000, "first_end_date_with_april_2024_admissible": first,
            "minssr_is_april_2024_at_every_end_date_from": lock, "rows": rows}


def all_searches():
    out = {}
    def add(k, d, col, mo=6):
        d = d.dropna(subset=[col]); out[k] = (d.t.values.astype(float), d[col].values.astype(float), mo)
    g = ITS.series(); add("restoration_compliance", g, "comp"); add("restoration_median", g, "med")
    ev = {s: ITS.series_for("evaluation", "TOTAL", s) for s in ("jail", "inpatient")}
    for s in ev:
        add(f"{s}_evaluation_compliance", ev[s], "comp"); add(f"{s}_evaluation_median", ev[s], "med")
    m = g[["period", "t", "comp", "med"]].merge(ev["jail"][["period", "comp", "med"]], on="period", suffixes=("", "_c"))
    m["dcomp"], m["dmed"] = m.comp - m.comp_c, m.med - m.med_c
    add("difference_compliance", m, "dcomp"); add("difference_median", m, "dmed")
    h = g[g.period >= BREAK].reset_index(drop=True); h["t"] = np.arange(len(h)); add("second_break_after_april_2024", h, "comp", 5)
    return out


def section_multiplicity():
    S = all_searches(); out = {"searches": {}}
    for i, (k, (t, y, mo)) in enumerate(S.items()):
        s = search(t, y, 200_000 if k == "restoration_compliance" else 50_000, SEED + 100 + i, mo)
        out["searches"][k] = {q: s[q] for q in ("n", "candidates", "sup_wald", "rho_null", "p", "p_adjusted_for_13_searches", "reps")}
    t, y, _ = S["second_break_after_april_2024"]; six = search(t, y, 50_000, SEED + 108, 6)
    out["second_break_leaving_out_six_months"] = {q: six[q] for q in ("n", "candidates", "sup_wald", "rho_null", "p", "reps")}
    t, y, mo = S["restoration_compliance"]
    seg = search(t, y, 100_000, SEED + 200, mo, segmented=True)
    out["on_time_segmented_null"] = {q: seg[q] for q in ("rho_null", "p", "reps")}
    return out


def section_backlog():
    b = pd.read_parquet(ITS.REPO / "data/derived/wa_outliers.parquet")
    b = b[b.service == "restoration_inpatient"].rename(columns={"period_mature": "period"}).sort_values("period")
    d = pd.to_datetime(b.period + "-01")
    b["t"] = ((d.dt.year - d.dt.year.iloc[0]) * 12 + d.dt.month - d.dt.month.iloc[0]).astype(float)
    t, y, per = b.t.values, b.n_spans.values.astype(float), dict(zip(b.t, b.period)); pk = int(np.argmax(y)); out = {}
    for i, (k, tt, yy) in enumerate([("count_full_series", t, y), ("log_count_full_series", t, np.log1p(y)),
                                     ("count_from_peak", t[pk:], y[pk:]), ("log_count_from_peak", t[pk:], np.log1p(y[pk:]))]):
        s = search(tt, yy, 20_000, SEED + 300 + i)
        out[k] = {**{q: s[q] for q in ("n", "candidates", "sup_wald", "rho_null", "p", "p_adjusted_for_13_searches", "reps")},
                  "minssr_break": per[s["minssr_t"]], "supf_break": per[s["supf_t"]]}
    o = np.argsort(np.append(t, 9.0)); t2, y2 = np.append(t, 9.0)[o], np.append(y, 48.0)[o]
    for i, (k, yy) in enumerate([("count_full_series_with_june_2019", y2), ("log_count_full_series_with_june_2019", np.log1p(y2))]):
        s = search(t2, yy, 20_000, SEED + 310 + i); out[k] = {q: s[q] for q in ("n", "candidates", "sup_wald", "p", "reps")}
    out["span"], out["peak"] = f"{per[t[0]]}..{per[t[-1]]}", {"month": per[t[pk]], "count": int(y[pk])}
    return out


def main():
    order = ["models", "comparator", "realtime", "multiplicity", "backlog"]; want = sys.argv[1:] or order
    res = json.loads(OUT.read_text()) if OUT.exists() else {}
    for s in want:
        res[s] = globals()[f"section_{s}"](); print(s, json.dumps(res[s], indent=1), flush=True)
        res = {k: res[k] for k in order if k in res}; OUT.write_text(json.dumps(res, indent=1) + "\n")


if __name__ == "__main__":
    main()
