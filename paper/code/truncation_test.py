"""Repeats the break search with the series ended at earlier months. Writes ../outputs/break_truncation_results.csv."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
CODE = HERE.parent
sys.path.insert(0, str(CODE))
import pandas as pd
import its_analysis as ITS

OUT = HERE.parents[1] / "outputs" / "break_truncation_results.csv"


def t_to_period(gg):
    """Month label for a time index."""
    m = dict(zip(gg.t.values, gg.period.values))
    return lambda tv: m.get(tv, f"t={tv}")


def run_one(gg, label):
    """Break search and level change for one end month."""
    d = gg.dropna(subset=["comp"]).copy()
    t, y = d.t.values.astype(float), d.comp.values.astype(float)
    conv = t_to_period(d)
    b_ssr, cand, _ = ITS.grid_break(t, y)
    sw = ITS.sup_wald(t, y, t_to_period=conv)
    m, m_ols = ITS.seg_fit_paired(t, y, b_ssr)
    return {
        "truncation": label,
        "last_period": d.period.max(),
        "n_months": len(d),
        "n_candidates": len(cand),
        "minSSR_break": conv(b_ssr),
        "supF_break": sw["sup_F_break_month"],
        "level_change_pp": round(float(m.params[2]), 1),
        "level_change_p_OLS": m_ols.pvalues[2],
        "sup_F": sw["sup_F_max_joint"],
    }


def main():
    """Run every end month."""
    g = ITS.series()
    endpoints = ["2024-03",
                 "2024-09", "2024-12", "2025-03", "2025-06",
                 "2025-09", "2025-12", "2026-05", "2026-09"]
    rows = []
    for e in endpoints:
        gg = g[g.period <= e]
        tag = "FULL" if e == g.period.max() else ("ends before April 2024" if e == "2024-03" else "truncated")
        rows.append(run_one(gg, f"{tag} (<= {e})"))
    df = pd.DataFrame(rows)
    pd.set_option("display.width", 200, "display.max_columns", None)
    print(df.to_string(index=False))
    df.to_csv(OUT, index=False)
    print(f"\nwrote {OUT}")


if __name__ == "__main__":
    main()
