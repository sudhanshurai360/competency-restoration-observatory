"""Re-estimates the April 2024 change without February-June 2024, the months around the Bed Management System change. The
remaining months are numbered consecutively, so the change is estimated at July 2024. supporting_numbers.json (window) and
model_checks_results.json (excluding_months_around_break) keep calendar time and differ slightly.
Writes ../outputs/bms_window_results.csv."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
CODE = HERE.parent
sys.path.insert(0, str(CODE))
import pandas as pd
import its_analysis as ITS

OUT = HERE.parents[1] / "outputs" / "bms_window_results.csv"
EXCLUDE_FROM, EXCLUDE_TO = "2024-02", "2024-06"
BREAK = "2024-04"


def main():
    g = ITS.series().dropna(subset=["comp"]).copy()

    excluded_mask = (g.period >= EXCLUDE_FROM) & (g.period <= EXCLUDE_TO)
    g_thin = g[~excluded_mask].reset_index(drop=True)
    print(f"full series: {len(g)} months ({g.period.min()}..{g.period.max()})")
    print(f"excluded window {EXCLUDE_FROM}..{EXCLUDE_TO}: {excluded_mask.sum()} months dropped")
    print(f"thinned series: {len(g_thin)} months")

    pre = g_thin[g_thin.period < EXCLUDE_FROM]
    post = g_thin[g_thin.period > EXCLUDE_TO]
    pre_mean, post_mean = float(pre.comp.mean()), float(post.comp.mean())
    simple_change = round(post_mean - pre_mean, 1)

    g_thin["t2"] = range(len(g_thin))
    b_row = g_thin.loc[g_thin.period == post.period.min()]
    b_idx = float(b_row.t2.iloc[0])
    t2, y2 = g_thin.t2.values.astype(float), g_thin.comp.values.astype(float)
    m_hac, m_ols = ITS.seg_fit_paired(t2, y2, b_idx)
    level_change_formal = round(float(m_hac.params[2]), 1)
    p_hac = float(m_hac.pvalues[2])
    p_ols = float(m_ols.pvalues[2])

    t_full, y_full = g.t.values.astype(float), g.comp.values.astype(float)
    b_full_row = g.loc[g.period == BREAK]
    b_full = float(b_full_row.t.iloc[0])
    m_hac_full, _ = ITS.seg_fit_paired(t_full, y_full, b_full)
    level_change_full = round(float(m_hac_full.params[2]), 1)

    rows = [{
        "check": "difference in means, months left out",
        "pre_mean_pct": round(pre_mean, 1),
        "post_mean_pct": round(post_mean, 1),
        "change_pp": simple_change,
        "n_pre": len(pre), "n_post": len(post),
    }, {
        "check": "segmented level change, months left out",
        "level_change_pp": level_change_formal,
        "p_HAC": p_hac, "p_OLS": p_ols,
        "n_pre": len(g_thin[g_thin.t2 < b_idx]), "n_post": len(g_thin[g_thin.t2 >= b_idx]),
    }, {
        "check": "segmented level change, all months",
        "level_change_pp": level_change_full,
    }]
    df = pd.DataFrame(rows)
    pd.set_option("display.width", 200, "display.max_columns", None)
    print()
    print(df.to_string(index=False))
    df.to_csv(OUT, index=False)
    print(f"\nwrote {OUT}")


if __name__ == "__main__":
    main()
