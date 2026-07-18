"""Competency Restoration Observatory validation — assert extracted WA values match the raw PDF (trust nothing un-checked).

Ground-truth anchors read by eye from the raw 2024-06 report, Table 2
(WSH jail-based evaluations), row May-23:  Court Orders Completed = 491,
avg days-to-completion = 12.7, median = 13.0, first compliance % = 85.
And restoration values are an order of magnitude faster (median ~5-7 days, ~80-97%).
"""
import sys
import pandas as pd
import config as C

def main():
    p = C.DERIVED / "wa_trueblood_panel.parquet"
    df = pd.read_parquet(p)
    fails = []

    def check(cond, msg):
        print(("  OK  " if cond else "  FAIL") + " " + msg)
        if not cond: fails.append(msg)

    print(f"loaded {len(df)} rows from {p.name}\n--- structural ---")
    check(df["period"].notna().all(), "every row has a period")
    check(df["state"].eq("WA").all(), "all rows state=WA")
    check(df["facility"].eq("?").sum() == 0, f"no unclassified facility (got {df['facility'].eq('?').sum()})")
    check(df["stage"].eq("?").sum() == 0, f"no unclassified stage (got {df['stage'].eq('?').sum()})")
    dup = df.duplicated(["facility", "stage", "setting", "period"]).sum()
    check(dup == 0, f"no dup (facility,stage,setting,period) (got {dup})")

    print("--- value anchors (vs raw 2024-06 Table 2, May-23) ---")
    ev = df[(df.facility == "WSH") & (df.stage == "evaluation") & (df.setting == "jail") & (df.period == "2023-05")]
    if len(ev) == 1:
        r = ev.iloc[0]
        check(abs((r.orders_completed or 0) - 491) <= 1, f"WSH jail-eval 2023-05 completed≈491 (got {r.orders_completed})")
        check(abs((r.median_days_to_completion or 0) - 13) <= 1, f"WSH jail-eval 2023-05 median≈13 (got {r.median_days_to_completion})")
        check(abs((r.pct_within_deadline or 0) - 85) <= 3, f"WSH jail-eval 2023-05 pct≈85 (got {r.pct_within_deadline})")
    else:
        check(False, f"exactly one WSH jail-eval 2023-05 row (got {len(ev)})")

    # Additional hand-read anchors: TOTAL inpatient RESTORATION, read by eye from the
    # 2025-06 report Table 11 (WSH+ESH+BHTCs totals) and cross-checked 2026-07-11.
    # (completed, avg-days, median-days, %-within-7-from-signature)
    print("--- value anchors (TOTAL inpatient restoration, from 2025-06 report Table 11) ---")
    RESTO_ANCHORS = [
        ("2024-10", 173, 6.0, 6.0, 91),
        ("2025-03", 192, 5.4, 5.0, 95),
        ("2025-05", 177, 4.9, 5.0, 93),
    ]
    for per, comp, avg, med, pct in RESTO_ANCHORS:
        row = df[(df.facility == "TOTAL") & (df.stage == "restoration")
                 & (df.setting == "inpatient") & (df.period == per)]
        if len(row) != 1:
            check(False, f"exactly one TOTAL restoration {per} row (got {len(row)})"); continue
        r = row.iloc[0]
        check(abs((r.orders_completed or 0) - comp) <= 0.5, f"TOTAL restoration {per} completed≈{comp} (got {r.orders_completed})")
        check(abs((r.avg_days_to_completion or 0) - avg) <= 0.05, f"TOTAL restoration {per} avg≈{avg} (got {r.avg_days_to_completion})")
        check(abs((r.median_days_to_completion or 0) - med) <= 0.05, f"TOTAL restoration {per} median≈{med} (got {r.median_days_to_completion})")
        check(abs((r.pct_within_deadline or 0) - pct) <= 0.5, f"TOTAL restoration {per} pct≈{pct} (got {r.pct_within_deadline})")

    print("--- sanity ranges ---")
    res = df[(df.facility == "WSH") & (df.stage == "restoration")]
    # restoration legitimately ran 60-189 days during the 2020-23 crisis (then ~5 days by 2025) -> wide sane bound
    check(res["median_days_to_completion"].dropna().between(0, 400).mean() > 0.98,
          f"WSH restoration median days in [0,400] (max {res['median_days_to_completion'].max():.0f})")
    check(df["pct_within_deadline"].dropna().between(0, 100).all(), "all compliance % in [0,100]")

    print("--- column-alignment via internal consistency ---")
    # if columns are correctly aligned, longer waits must mean LOWER compliance% (strong negative corr)
    cc = df[["median_days_to_completion", "pct_within_deadline"]].dropna()
    rho = cc["median_days_to_completion"].corr(cc["pct_within_deadline"])
    check(rho < -0.3, f"median-days vs compliance% correlation is negative (rho={rho:.2f}) -> columns aligned")

    print("--- crisis->recovery arc captured (face validity) ---")
    arc = res.set_index("period")["pct_within_deadline"]
    if "2023-05" in arc.index and "2025-05" in arc.index:
        check(arc["2023-05"] < 25 and arc["2025-05"] > 80,
              f"WSH restoration compliance rose from crisis to recovery ({arc['2023-05']:.0f}% -> {arc['2025-05']:.0f}%)")

    # --- OR: anchors promoted out of the extractor's __main__ INTO the gate ---
    # (previously these only ran if a human ran the module by hand; now verify.py guards both states)
    print("--- OR value anchors (now gated) ---")
    orp = pd.read_parquet(C.DERIVED / "or_osh.parquet")
    def _org(period, metric):
        s = orp[(orp.period == period) & (orp.metric == metric)]["value"]
        return s.iloc[0] if len(s) else None
    check(abs((_org("2025-08", "admits") or 0) - 107) < 1, f"OR Aug-2025 admits=107 (got {_org('2025-08','admits')})")
    check(abs((_org("2024-04", "pct_within_7day") or 0) - 90.6) < 0.3, f"OR Apr-2024 within-7day=90.6% (got {_org('2024-04','pct_within_7day')})")
    check(abs((_org("2022-01", "waitlist_stock") or 0) - 93) < 1, f"OR 2022-01 stock=93 collision-fix (got {_org('2022-01','waitlist_stock')})")
    check(abs((_org("2025-11", "beds_licensed") or 0) - 738) < 1, f"OR 2025-11 beds_licensed=738 (got {_org('2025-11','beds_licensed')})")
    check(abs((_org("2026-03", "contempt_fines_accrued_musd") or 0) - 3.19) < 0.01, f"OR 2026-03 contempt=$3.19M (got {_org('2026-03','contempt_fines_accrued_musd')})")

    print(f"\n{'PASSED' if not fails else 'FAILED'} — {len(fails)} failure(s)")
    return 0 if not fails else 1

if __name__ == "__main__":
    sys.exit(main())
