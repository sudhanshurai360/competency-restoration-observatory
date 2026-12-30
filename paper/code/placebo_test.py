"""Fits the same model at three other dates. Writes ../outputs/placebo_results.csv."""
import sys
import numpy as np
from pathlib import Path

HERE = Path(__file__).resolve()
CODE = HERE.parent
sys.path.insert(0, str(CODE))
import pandas as pd
import its_analysis as ITS

OUT = HERE.parents[1] / "outputs" / "placebo_results.csv"
SEARCH_BREAK = "2024-04"
COMPARISON_DATES = [
    ("2018-12", "Settlement agreement takes effect"),
    ("2023-05", "Two new 29-bed wards open"),
    ("2023-07", "Contempt order with a $100.3 million sanction"),
]


def fit_at(g, period_label):
    t, y = g.t.values.astype(float), g.comp.values.astype(float)
    row = g.loc[g.period == period_label]
    if not len(row):
        return None
    b = float(row.t.iloc[0])
    if (t < b).sum() < 6 or (t >= b).sum() < 6:
        return None
    m_hac, m_ols = ITS.seg_fit_paired(t, y, b)
    ssr = float(np.sum(m_hac.resid ** 2))
    return {
        "period": period_label,
        "ssr": round(ssr, 2),
        "level_change_pp": round(float(m_hac.params[2]), 1),
        "p_HAC": float(m_hac.pvalues[2]),
        "p_OLS": float(m_ols.pvalues[2]),
        "n_pre": int((t < b).sum()), "n_post": int((t >= b).sum()),
    }


def main():
    g = ITS.series().dropna(subset=["comp"]).copy()
    print(f"panel: {g.period.min()}..{g.period.max()} ({len(g)} months)")

    rows = []
    real = fit_at(g, SEARCH_BREAK)
    real["description"] = "Break month found by the search"
    rows.append(real)
    for period, desc in COMPARISON_DATES:
        r = fit_at(g, period)
        if r is None:
            print(f"SKIP {period}: insufficient pre/post months for a 6-month-minimum split")
            continue
        r["description"] = desc
        rows.append(r)

    df = pd.DataFrame(rows)[["period", "description", "ssr", "level_change_pp", "p_HAC", "p_OLS", "n_pre", "n_post"]]
    pd.set_option("display.width", 220, "display.max_colwidth", 70)
    print(df.to_string(index=False))
    df.to_csv(OUT, index=False)
    print(f"\nwrote {OUT}")

    real_ssr = df.loc[df.period == SEARCH_BREAK, "ssr"].iloc[0]
    worse = (df.loc[df.period != SEARCH_BREAK, "ssr"] > real_ssr).all()
    print(f"\nevery comparison date fits worse (larger SSR) than April 2024: {worse}")


if __name__ == "__main__":
    main()
