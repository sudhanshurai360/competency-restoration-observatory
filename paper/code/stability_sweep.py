"""Break-search p-values across 15 seeds, up to 5,000 draws, and HAC bandwidths of 2 to 16 lags.
Writes ../outputs/stability_results.json.

Usage: python stability_sweep.py            everything (two hours or more)
       python stability_sweep.py --check    rerun one stored cell and compare"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm

import its_analysis as ITS

_here = Path(__file__).resolve().parent
REPO = _here.parent.parent if _here.name == "code" else _here.parent

OUT = (REPO / "paper" / "outputs" if _here.name == "code" else _here) / "stability_results.json"

REPS_HIGH = 5000
REPS_LOW = 250
REPS_LADDER = [1000, 2500, REPS_HIGH]
REPS_LADDER_MED = [REPS_LOW] + REPS_LADDER
BASE_SEED = 20260727
SEEDS = [BASE_SEED + i for i in range(15)]
CHECK_CELL = ("median_wait", SEEDS[0], REPS_HIGH)


def _series(which: str):
    """Time index and values of one series."""
    if which in ("compliance", "median_wait"):
        g = ITS.series()
        ycol = "comp" if which == "compliance" else "med"
    elif which == "jail_evaluation":
        g = ITS.series_for(stage="evaluation", facility="TOTAL", setting="jail")
        ycol = "comp"
    elif which in ("diff_comp", "diff_med"):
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
        ycol = which
        g = merged.rename(columns={which: ycol})
    else:
        raise KeyError(f"_series: unknown which {which!r}")
    d = g.dropna(subset=[ycol])
    return d.t.values.astype(float), d[ycol].values.astype(float)


def _observed_wald(t, y):
    """Observed break-search statistic."""
    return float(ITS.sup_wald(t, y)["sup_Wald_max_joint"])


def _sweep(which: str, ladder: list[int], label: str) -> dict:
    """Every seed and number of draws for one series."""
    t, y = _series(which)
    observed = _observed_wald(t, y)
    cells = []
    total = len(ladder) * len(SEEDS)
    for reps in ladder:
        for seed in SEEDS:
            r = ITS.sup_wald_critical(t, y, observed, reps=reps, seed=seed, calibration="ar1")
            cells.append({"seed": seed, "reps": reps,
                          "p_search_robust": r["p_search_robust"],
                          "p_below_05": bool(r["p_below_05"])})
        print(f"  [{label}] {len(cells):>2}/{total} reps={reps} seed={SEEDS[-1]} "
              f"(cumulative)")
    return {"series": which, "observed_wald": observed,
            "seeds": list(SEEDS), "cells": cells}


def null_percentiles(which: str = "compliance", reps: int = 1000, seed: int = BASE_SEED) -> dict:
    """95th percentile of the null under independent and AR(1) errors, classical and HAC."""
    t, y = _series(which)
    _X = sm.add_constant(t)
    fit = sm.OLS(y, _X).fit()
    resid = y - fit.fittedvalues
    rho = float(np.corrcoef(resid[:-1], resid[1:])[0, 1]) if len(resid) > 1 else 0.0
    rho = max(-0.98, min(0.98, rho))
    resid_sd = float(np.std(resid))
    n = len(y)
    rng = np.random.default_rng(seed)

    _R = np.array([[0, 0, 1, 0], [0, 0, 0, 1]])
    _cand = ITS._candidates(t, ITS.TRIM_FRACTION, 6)
    _q = _R.shape[0]

    def _sup_wald_classical(yy) -> float:
        """Break-search statistic with classical standard errors."""
        Fs = [float(np.ravel(ITS.seg_fit_ols(t, yy, b).f_test(_R).fvalue)[0]) for b in _cand]
        return max(Fs) * _q

    def _null_stats(use_rho: float, hac: bool, _rng=None) -> np.ndarray:
        """Simulated break-search statistics."""
        g = _rng if _rng is not None else rng
        stats = np.empty(reps)
        for i in range(reps):
            if use_rho == 0.0:
                sim = g.normal(0.0, resid_sd, size=n)
            else:
                innov_sd = resid_sd * np.sqrt(max(1e-12, 1 - use_rho ** 2))
                eps = g.normal(0.0, innov_sd, size=n)
                sim = np.empty(n)
                sim[0] = g.normal(0.0, resid_sd)
                for k in range(1, n):
                    sim[k] = use_rho * sim[k - 1] + eps[k]
            sim = sim + fit.fittedvalues
            stats[i] = (ITS.sup_wald(t, sim)["sup_Wald_max_joint"] if hac
                        else _sup_wald_classical(sim))
        return stats

    pct_iid_classical = float(np.percentile(_null_stats(0.0, hac=False), 95))
    pct_iid_hac4 = float(np.percentile(_null_stats(0.0, hac=True), 95))
    pct_ar1_hac4 = float(np.percentile(_null_stats(rho, hac=True), 95))
    pct_ar1_classical = float(np.percentile(
        _null_stats(rho, hac=False, _rng=np.random.default_rng(seed + 1)), 95))
    return {"which": which, "reps": reps, "seed": seed, "ar1_rho": round(rho, 3),
            "pct95_iid_classical": round(pct_iid_classical, 1),
            "pct95_iid_hac4": round(pct_iid_hac4, 1),
            "pct95_ar1_classical": round(pct_ar1_classical, 1),
            "pct95_ar1_hac4": round(pct_ar1_hac4, 1)}


def _agg(block: dict, reps: int | None = None) -> dict:
    """Range of p-values and number of runs below .05."""
    cells = block["cells"] if reps is None else [c for c in block["cells"] if c["reps"] == reps]
    ps = [c["p_search_robust"] for c in cells]
    return {
        "n_cells": len(cells),
        "seeds": sorted({c["seed"] for c in cells}),
        "n_p_below_05": sum(1 for c in cells if c["p_below_05"]),
        "n_p_05_or_above": sum(1 for c in cells if not c["p_below_05"]),
        "p_lo": round(min(ps), 4) if ps else None,
        "p_hi": round(max(ps), 4) if ps else None,
    }


def _run_check_cell() -> dict:
    """Rerun one stored cell."""
    which, seed, reps = CHECK_CELL
    t, y = _series(which)
    observed = _observed_wald(t, y)
    return ITS.sup_wald_critical(t, y, observed, reps=reps, seed=seed, calibration="ar1")


HAC_BANDWIDTHS = (2, 4, 8, 12, 16)


def _hac_bandwidth_sweep(bandwidths=HAC_BANDWIDTHS, reps: int = REPS_HIGH,
                         seed: int = BASE_SEED) -> dict:
    """The break search with observed statistic and null at the same number of HAC lags."""
    import statsmodels.api as sm
    t, y = _series("compliance")
    orig_seg_fit = ITS.seg_fit

    def _mk(ml):
        def _sf(tt, yy, b):
            D = (tt >= b).astype(float)
            tsb = np.where(tt >= b, tt - b, 0.0)
            X = sm.add_constant(np.column_stack([tt, D, tsb]))
            return sm.OLS(yy, X).fit(cov_type="HAC", cov_kwds={"maxlags": ml})
        return _sf

    cells = {}
    try:
        for ml in bandwidths:
            ITS.seg_fit = _mk(ml)
            obs = float(ITS.sup_wald(t, y)["sup_Wald_max_joint"])
            r = ITS.sup_wald_critical(t, y, obs, reps=reps, seed=seed, calibration="ar1")
            cells[ml] = {"maxlags": ml, "observed_wald": round(obs, 1),
                         "crit_value_wald": r["crit_value_wald"],
                         "p_search_robust": r["p_search_robust"],
                         "reps": reps, "seed": seed}
    finally:
        ITS.seg_fit = orig_seg_fit

    return {"series": "compliance",
            "method": "bandwidth-matched AR(1) parametric bootstrap (observed and null both with Newey-West standard errors at the same number of lags)",
            "cells": cells}


def main(check: bool = False) -> int:
    """Run everything, or check one cell."""
    if check:
        if not OUT.exists():
            print(f"FAIL — {OUT} does not exist; run stability_sweep.py first.")
            return 1
        stored = json.loads(OUT.read_text())
        which, seed, reps = CHECK_CELL
        stored_cell = next((c for c in stored[which]["cells"]
                             if c["seed"] == seed and c["reps"] == reps), None)
        if stored_cell is None:
            print(f"FAIL — no stored cell for {CHECK_CELL} in {OUT}.")
            return 1
        fresh = _run_check_cell()
        if abs(fresh["p_search_robust"] - stored_cell["p_search_robust"]) > 1e-9:
            print(f"FAIL — re-executed cell {CHECK_CELL} gives p={fresh['p_search_robust']}, "
                  f"stored value is {stored_cell['p_search_robust']}.")
            return 1
        print(f"OK — stability_sweep.py --check ({CHECK_CELL} re-executes to the stored value)")
        return 0

    comp = _sweep("compliance", REPS_LADDER, "compliance")
    med = _sweep("median_wait", REPS_LADDER_MED, "median-wait")
    jail = _sweep("jail_evaluation", REPS_LADDER, "jail-evaluation")
    f_comp = _sweep("diff_comp", REPS_LADDER, "on-time difference")
    f_med = _sweep("diff_med", REPS_LADDER_MED, "median difference")

    t, y = _series("median_wait")
    bmax = ITS.sup_wald(t, y)["minSSR_break_t"]
    m_seg, _ = ITS.seg_fit_paired(t, y, bmax)
    seg_resid = y - m_seg.fittedvalues
    seg_rho = float(np.corrcoef(seg_resid[:-1], seg_resid[1:])[0, 1]) if len(seg_resid) > 1 else 0.0
    seg_observed = _observed_wald(t, y)
    seg_cell = ITS.sup_wald_critical(t, y, seg_observed, reps=REPS_HIGH, seed=BASE_SEED,
                                      calibration="ar1", resid_override=seg_resid,
                                      resid_dof=len(seg_resid) - 4)
    seg = {"series": "median_wait_segmented_calibration", "ar1_rho_segmented": round(seg_rho, 3),
           "cell": seg_cell}

    null_pcts = {s: null_percentiles(s, reps=1000, seed=BASE_SEED)
                 for s in ("compliance",)}

    hac_bw = _hac_bandwidth_sweep()

    payload = {
        "compliance": comp, "median_wait": med, "jail_evaluation": jail,
        "diff_comp": f_comp, "diff_med": f_med,
        "median_wait_segmented_calibration": seg,
        "null_percentiles": null_pcts,
        "hac_bandwidth_sweep": hac_bw,
        "aggregates": {
            "compliance_all_reps": _agg(comp),
            "median_wait_at_5000": _agg(med, REPS_HIGH),
            "median_wait_at_250": _agg(med, REPS_LOW),
            "jail_evaluation_all_reps": _agg(jail),
            "diff_comp_all_reps": _agg(f_comp),
            "diff_med_at_5000": _agg(f_med, REPS_HIGH),
            "diff_med_at_250": _agg(f_med, REPS_LOW),
        },
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=2))
    print(f"wrote {OUT}")

    return 0


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    sys.exit(main(check=args.check))
