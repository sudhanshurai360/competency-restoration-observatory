"""Break-search null with the autocorrelation set higher than estimated, up to .99. Writes ../outputs/rho_sensitivity.json.

Takes about an hour."""
import json
from pathlib import Path

import numpy as np
import statsmodels.api as sm
import its_analysis as M

R = np.array([[0, 0, 1, 0], [0, 0, 0, 1]])
OUT = Path(__file__).resolve().parents[1] / "outputs" / "rho_sensitivity.json"


def main(reps=2000, seeds=5):
    """Simulate the null at each autocorrelation."""
    g = M.series()
    y = g["comp"].to_numpy(float)
    t = np.arange(len(y), dtype=float)
    n = len(y)
    cand = M._candidates(t, M.TRIM_FRACTION, 6)
    observed = 2.0 * max(float(np.ravel(M.seg_fit(t, y, b).f_test(R).fvalue)[0]) for b in cand)

    resid = y - sm.OLS(y, sm.add_constant(t)).fit().fittedvalues
    resid_sd = float(np.sqrt(np.sum(resid ** 2) / max(1, len(resid) - 2)))
    rho_sample = float(np.corrcoef(resid[:-1], resid[1:])[0, 1])

    def null_crit(rho, seed):
        rng = np.random.default_rng(seed)
        sigma = resid_sd * np.sqrt(max(1e-12, 1 - rho ** 2))
        stats = np.empty(reps)
        for i in range(reps):
            sim = np.empty(n)
            sim[0] = rng.normal(0, resid_sd)
            eps = rng.normal(0, sigma, n)
            for k in range(1, n):
                sim[k] = rho * sim[k - 1] + eps[k]
            stats[i] = 2.0 * max(float(np.ravel(M.seg_fit(t, sim, b).f_test(R).fvalue)[0]) for b in cand)
        return float(np.sort(stats)[int(0.95 * reps)]), float(np.mean(stats >= observed))

    print(f"n={n}  candidate_breaks={len(cand)}  observed_supWald={observed:.1f}  "
          f"resid_sd={resid_sd:.3f}  rho_sample={rho_sample:.3f}")
    print("\n rho   | mean crit95 | p(null>=obs) | above 95th percentile?")
    rc = 0
    rows = []
    for rho in [round(rho_sample, 3), 0.96, 0.97, 0.98, 0.99]:
        cs, ps = zip(*(null_crit(rho, s) for s in range(seeds)))
        above = observed > np.mean(cs)
        rows.append({"rho": rho, "mean_crit95": round(float(np.mean(cs)), 1), "mean_p": round(float(np.mean(ps)), 4), "above_95th_percentile": bool(above)})
        if not above:
            rc = 1
        print(f" {rho:<5} | {np.mean(cs):9.1f} | {np.mean(ps):.4f}      | {'YES' if above else 'NO'}")
    OUT.write_text(json.dumps({"n": n, "candidate_breaks": len(cand), "observed_sup_wald": round(observed, 1), "resid_sd": round(resid_sd, 3),
                               "rho_sample": round(rho_sample, 3), "reps": reps, "seeds": seeds, "rows": rows}, indent=1) + "\n")
    return rc


if __name__ == "__main__":
    import sys
    sys.exit(main())
