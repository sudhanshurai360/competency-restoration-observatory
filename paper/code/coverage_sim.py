"""Share of 95% intervals for the April 2024 change that contain the true change, HAC and AR(1), when the errors follow an
AR(1) process. Writes ../outputs/coverage_results.json.

Usage: python coverage_sim.py            all seeds
       python coverage_sim.py --check    rerun one seed and compare with the saved result"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import statsmodels.api as sm

import its_analysis as ITS

_here = Path(__file__).resolve().parent
REPO = _here.parent.parent if _here.name == "code" else _here.parent

OUT = (REPO / "paper" / "outputs" if _here.name == "code" else _here) / "coverage_results.json"

N_SIMS = 1000
NOMINAL = 0.95
BASE_SEED = 20260727
SEEDS = [BASE_SEED + i for i in range(5)]
CHECK_SEED = SEEDS[0]

_TRUE_SERIES = "compliance"


def _true_dgp():
    """The fitted model used as the truth in the simulation."""
    g = ITS.series()
    t = g.t.values.astype(float)
    y = g.comp.values.astype(float)
    b = ITS.sup_wald(t, y)["minSSR_break_t"]
    m_ols = ITS.seg_fit_ols(t, y, b)
    resid = y - m_ols.fittedvalues
    rho = float(ITS.ar1_robustness(t, y, b)["rho_ar1"])
    rho = max(-0.98, min(0.98, rho))
    innov_sd = float(np.std(resid)) * np.sqrt(max(1e-12, 1 - rho ** 2))
    true_level_change = float(m_ols.params[2])
    return {"t": t, "b": b, "fitted": m_ols.fittedvalues, "rho": rho,
            "innov_sd": innov_sd, "true_level_change": true_level_change}


def _design(t, b):
    """Design matrix for a level and trend change."""
    D = (t >= b).astype(float)
    tsb = np.where(t >= b, t - b, 0.0)
    return sm.add_constant(np.column_stack([t, D, tsb]))


def _one_cell(dgp: dict, seed: int, n_sims: int = N_SIMS) -> dict:
    """Coverage for one seed."""
    t, b, fitted, rho, innov_sd = dgp["t"], dgp["b"], dgp["fitted"], dgp["rho"], dgp["innov_sd"]
    true_level_change = dgp["true_level_change"]
    n = len(t)
    rng = np.random.default_rng(seed)
    X = _design(t, b)
    hac_hits = 0
    ar1_hits = 0
    for _ in range(n_sims):
        eps = rng.normal(0.0, innov_sd, size=n)
        sim = np.empty(n)
        sim[0] = eps[0] / np.sqrt(max(1e-12, 1 - rho ** 2))
        for k in range(1, n):
            sim[k] = rho * sim[k - 1] + eps[k]
        y_sim = fitted + sim

        m_hac = ITS.seg_fit(t, y_sim, b)
        lo, hi = m_hac.conf_int(alpha=1 - NOMINAL)[2]
        if lo <= true_level_change <= hi:
            hac_hits += 1

        m_ar1 = sm.GLSAR(y_sim, X, rho=1).iterative_fit(maxiter=5)
        lo2, hi2 = m_ar1.conf_int(alpha=1 - NOMINAL)[2]
        if lo2 <= true_level_change <= hi2:
            ar1_hits += 1

    return {"seed": seed, "n_sims": n_sims,
            "hac_coverage": round(hac_hits / n_sims, 4),
            "ar1_coverage": round(ar1_hits / n_sims, 4)}


def _run_check_cell() -> dict:
    """Rerun one stored seed."""
    dgp = _true_dgp()
    return _one_cell(dgp, CHECK_SEED, N_SIMS)


def main(check: bool = False) -> int:
    """Run all seeds."""
    if check:
        if not OUT.exists():
            print(f"FAIL — {OUT} does not exist; run coverage_sim.py first.")
            return 1
        stored = json.loads(OUT.read_text())
        stored_cell = next((c for c in stored["cells"] if c["seed"] == CHECK_SEED), None)
        if stored_cell is None:
            print(f"FAIL — no stored cell for seed {CHECK_SEED} in {OUT}.")
            return 1
        fresh = _run_check_cell()
        if (abs(fresh["hac_coverage"] - stored_cell["hac_coverage"]) > 1e-9
                or abs(fresh["ar1_coverage"] - stored_cell["ar1_coverage"]) > 1e-9):
            print(f"FAIL — re-executed seed {CHECK_SEED} gives "
                  f"hac={fresh['hac_coverage']}, ar1={fresh['ar1_coverage']}; "
                  f"stored is hac={stored_cell['hac_coverage']}, ar1={stored_cell['ar1_coverage']}.")
            return 1
        print("OK — coverage_sim.py --check (interval-coverage simulation re-executes to the stored result)")
        return 0

    dgp = _true_dgp()
    cells = []
    for i, seed in enumerate(SEEDS, 1):
        cells.append(_one_cell(dgp, seed, N_SIMS))
        print(f"  [coverage] {i}/{len(SEEDS)} seed={seed} "
              f"hac={cells[-1]['hac_coverage']:.3f} ar1={cells[-1]['ar1_coverage']:.3f}")

    hac_mean = round(float(np.mean([c["hac_coverage"] for c in cells])), 4)
    ar1_mean = round(float(np.mean([c["ar1_coverage"] for c in cells])), 4)

    payload = {
        "true_series": _TRUE_SERIES,
        "true_break_t": float(dgp["b"]),
        "true_level_change": dgp["true_level_change"],
        "true_ar1_rho": round(dgp["rho"], 3),
        "nominal_level": NOMINAL,
        "n_sims_per_cell": N_SIMS,
        "seeds": list(SEEDS),
        "cells": cells,
        "aggregates": {"hac_coverage_mean": hac_mean, "ar1_coverage_mean": ar1_mean},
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
