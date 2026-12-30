"""Compares extracted values with numbers read by hand from the source reports."""
import sys
import pandas as pd
import config as C

def main():
    """Run all comparisons; 0 if they pass."""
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

    piv = (df[(df.stage == "restoration") & (df.setting == "inpatient")]
           .pivot_table(index="period", columns="facility", values="orders_completed"))
    for fcol in ("WSH", "ESH", "RTF", "TOTAL"):
        if fcol not in piv.columns:
            piv[fcol] = float("nan")
    piv["sum_present"] = piv[["WSH", "ESH", "RTF"]].sum(axis=1, min_count=1)
    cmpable = piv["sum_present"].notna() & piv["TOTAL"].notna()
    bad = piv[cmpable & (piv["TOTAL"] - piv["sum_present"] != 0)]
    check(len(bad) == 0,
          f"restoration completions additive: TOTAL == sum of present facilities across all "
          f"{int(cmpable.sum())} comparable periods (got {len(bad)} violation(s)"
          + (f": {list(bad.index)}" if len(bad) else "") + ")")

    print("--- WA evaluation in jail (June 2024 report, Table 2, May 2023) ---")
    ev = df[(df.facility == "WSH") & (df.stage == "evaluation") & (df.setting == "jail") & (df.period == "2023-05")]
    if len(ev) == 1:
        r = ev.iloc[0]
        check(abs((r.orders_completed or 0) - 491) <= 1, f"WSH jail-eval 2023-05 completed≈491 (got {r.orders_completed})")
        check(abs((r.avg_days_to_completion or 0) - 12.7) <= 0.5, f"WSH jail-eval 2023-05 avg≈12.7 (got {r.avg_days_to_completion})")
        check(abs((r.median_days_to_completion or 0) - 13) <= 1, f"WSH jail-eval 2023-05 median≈13 (got {r.median_days_to_completion})")
        check(abs((r.pct_within_deadline or 0) - 85) <= 3, f"WSH jail-eval 2023-05 pct≈85 (got {r.pct_within_deadline})")
    else:
        check(False, f"exactly one WSH jail-eval 2023-05 row (got {len(ev)})")

    print("--- WA inpatient restoration, all facilities ---")
    RESTO_ANCHORS = [
        ("2019-06", 159, 43.8, 49.0, 18),
        ("2020-06",  75, 70.4, 69.0,  4),
        ("2021-06", 124, 34.0, 33.5,  2),
        ("2022-06", 131, 65.1, 69.0, 11),
        ("2023-06", 174, 77.5, 69.5,  6),
        ("2024-10", 173, 6.0, 6.0, 91),
        ("2025-03", 192, 5.4, 5.0, 95),
        ("2025-05", 177, 4.9, 5.0, 93),
        ("2025-11", 158, 5.2, 5.5, 98),
        ("2026-01", 160, 5.5, 5.0, 90),
        ("2026-05", 144, 4.7, 5.0, 95),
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

    print("--- WA inpatient restoration at WSH, April 2023 to April 2024 ---")
    WSH_ANCHORS = [
        ("WSH", "2023-04", 158.8), ("WSH", "2023-05", 153.4), ("WSH", "2023-06", 88.4),
        ("WSH", "2023-07", 79.8), ("WSH", "2023-08", 64.2), ("WSH", "2023-09", 48.2),
        ("WSH", "2023-10", 33.0), ("WSH", "2023-11", 30.3), ("WSH", "2023-12", 26.5),
        ("WSH", "2024-01", 19.2), ("WSH", "2024-02", 12.6), ("WSH", "2024-03", 10.0),
        ("WSH", "2024-04", 5.3),
    ]
    for fac, per, avg in WSH_ANCHORS:
        row = df[(df.facility == fac) & (df.stage == "restoration")
                 & (df.setting == "inpatient") & (df.period == per)]
        if len(row) == 1:
            check(abs((row.iloc[0].avg_days_to_completion or 0) - avg) <= 0.05,
                  f"{fac} restoration {per} avg≈{avg} (got {row.iloc[0].avg_days_to_completion})")
        else:
            check(False, f"exactly one {fac} restoration {per} row (got {len(row)})")

    print("--- sanity ranges ---")
    res = df[(df.facility == "WSH") & (df.stage == "restoration")]
    check(res["median_days_to_completion"].dropna().between(0, 400).all(),
          f"WSH restoration median days in [0,400] (max {res['median_days_to_completion'].max():.0f})")
    check(df["pct_within_deadline"].dropna().between(0, 100).all(), "all compliance % in [0,100]")

    print("--- columns in the right order ---")
    cc = df[["median_days_to_completion", "pct_within_deadline"]].dropna()
    rho = cc["median_days_to_completion"].corr(cc["pct_within_deadline"])
    check(rho < -0.3, f"median-days vs compliance% correlation is negative (rho={rho:.2f})")

    print("--- WSH on-time share, May 2023 and last month ---")
    arc = res.set_index("period")["pct_within_deadline"].dropna()
    if "2023-05" in arc.index and len(arc):
        last = arc.index.max()
        check(arc["2023-05"] < 25 and arc[last] > 80,
              f"WSH restoration on-time share below 25% then above 80% ({arc['2023-05']:.0f}% @2023-05 "
              f"and {arc[last]:.0f}% @{last})")

    print("--- OR values ---")
    orp = pd.read_parquet(C.DERIVED / "or_osh.parquet")
    def _org(period, metric):
        s = orp[(orp.period == period) & (orp.metric == metric)]["value"]
        return s.iloc[0] if len(s) else None
    check(abs((_org("2025-08", "admits") or 0) - 107) < 1, f"OR Aug-2025 admits=107 (got {_org('2025-08','admits')})")
    check(abs((_org("2024-04", "pct_within_7day") or 0) - 90.6) < 0.3, f"OR Apr-2024 within-7day=90.6% (got {_org('2024-04','pct_within_7day')})")
    check(abs((_org("2022-01", "waitlist_stock") or 0) - 93) < 1, f"OR 2022-01 stock=93 (got {_org('2022-01','waitlist_stock')})")
    check(abs((_org("2025-11", "beds_licensed") or 0) - 738) < 1, f"OR 2025-11 beds_licensed=738 (got {_org('2025-11','beds_licensed')})")
    check(abs((_org("2026-03", "contempt_fines_accrued_musd") or 0) - 3.19) < 0.01, f"OR 2026-03 contempt=$3.19M (got {_org('2026-03','contempt_fines_accrued_musd')})")
    check(abs((_org("2025-08", "avg_wait_days") or 0) - 10.2) < 0.1, f"OR Aug-2025 avg_wait=10.2d (flow) (got {_org('2025-08','avg_wait_days')})")
    check(abs((_org("2025-08", "waitlist_count") or 0) - 34) < 1, f"OR Aug-2025 waitlist_count=34 (got {_org('2025-08','waitlist_count')})")
    check(abs((_org("2025-08", "pct_within_7day") or 0) - 7.5) < 0.2, f"OR Aug-2025 pct_within_7day=7.5 (got {_org('2025-08','pct_within_7day')})")
    check(abs((_org("2025-11", "avg_wait_days") or 0) - 19.1) < 0.1, f"OR Nov-2025 avg_wait=19.1d (flow) (got {_org('2025-11','avg_wait_days')})")
    check(abs((_org("2022-05", "waitlist_stock") or 0) - 67) < 1, f"OR May-2022 stock~67 (got {_org('2022-05','waitlist_stock')})")
    check(abs((_org("2022-05", "waitlist_stock_avg_days") or 0) - 16.2) < 0.1, f"OR May-2022 avg~16.2d (got {_org('2022-05','waitlist_stock_avg_days')})")
    check(abs((_org("2025-04", "admits") or 0) - 128) < 1, f"OR Apr-2025 admits=128 (got {_org('2025-04','admits')})")
    check(abs((_org("2025-10", "orders_received") or 0) - 100) < 1, f"OR 2025-10 orders=100 (got {_org('2025-10','orders_received')})")
    check(abs((_org("2023-11", "admits") or 0) - 108) < 1, f"OR Nov-2023 admits=108 (got {_org('2023-11','admits')})")
    check(abs((_org("2023-11", "pct_within_7day") or 0) - 93.5) < 0.2, f"OR Nov-2023 within7=93.5 (got {_org('2023-11','pct_within_7day')})")
    check(abs((_org("2026-03", "census_civil") or 0) - 35) < 1, f"OR 2026-03 census_civil=35 (got {_org('2026-03','census_civil')})")

    check(abs((_org("2026-06", "waitlist_stock_avg_days") or 0) - 7.6) < 0.1, f"OR 2026-06 stock=7.6d (got {_org('2026-06','waitlist_stock_avg_days')})")
    check(abs((_org("2026-08", "waitlist_stock_avg_days") or 0) - 4.8) < 0.1, f"OR 2026-08 stock=4.8d (got {_org('2026-08','waitlist_stock_avg_days')})")
    check(abs((_org("2026-05", "avg_wait_days") or 0) - 12.4) < 0.1, f"OR 2026-05 flow=12.4d (got {_org('2026-05','avg_wait_days')})")
    check(abs((_org("2026-06", "contempt_fines_accrued_musd") or 0) - 4.4985) < 0.001, f"OR 2026-06 contempt=$4.4985M (got {_org('2026-06','contempt_fines_accrued_musd')})")
    check(abs((_org("2026-08", "waitlist_eom_avg_days") or 0) - 2.3) < 0.1, f"OR 2026-08 end-of-month stock=2.3d (got {_org('2026-08','waitlist_eom_avg_days')})")
    check(abs((_org("2026-08", "waitlist_eom_count") or 0) - 6) < 0.5, f"OR 2026-08 end-of-month count=6 (got {_org('2026-08','waitlist_eom_count')})")

    print("--- CO values ---")
    cop = pd.read_parquet(C.DERIVED / "co_special_master.parquet")
    def _cog(period, tier, metric="tier_waitlist_count"):
        s = cop[(cop.period == period) & (cop.tier == tier) & (cop.metric == metric)]["value"]
        return s.iloc[0] if len(s) else None
    for per, t1, t2 in [("2024-08", 16, 200), ("2024-09", 18, 198), ("2024-10", 16, 192)]:
        check(abs((_cog(per, 1) if _cog(per, 1) is not None else -1) - t1) < 0.5,
              f"CO {per} Tier-1 waitlist={t1} (got {_cog(per, 1)})")
        check(abs((_cog(per, 2) if _cog(per, 2) is not None else -1) - t2) < 0.5,
              f"CO {per} Tier-2 waitlist={t2} (got {_cog(per, 2)})")
    def _cwd(period, tier):
        return _cog(period, tier, "tier_wait_days_restoration")
    for per, t1, t2 in [("2024-08", 40.3, 111.3), ("2024-02", 48.5, 111.2), ("2026-03", 27.0, 82.0)]:
        check(abs((_cwd(per, 1) if _cwd(per, 1) is not None else -1) - t1) < 0.2,
              f"CO {per} Tier-1 wait-days={t1} (got {_cwd(per, 1)})")
        check(abs((_cwd(per, 2) if _cwd(per, 2) is not None else -1) - t2) < 0.2,
              f"CO {per} Tier-2 wait-days={t2} (got {_cwd(per, 2)})")
    for per, t1, t2 in [("2025-05", 76.6, 88.7), ("2025-06", 73.8, 96.2), ("2025-07", 61.5, 92.2),
                        ("2025-08", 42.0, 100.0), ("2025-09", 38.0, 95.0), ("2025-10", 33.2, 92.7)]:
        check(abs((_cwd(per, 1) if _cwd(per, 1) is not None else -1) - t1) < 0.2,
              f"CO {per} Tier-1 wait-days={t1} (got {_cwd(per, 1)})")
        check(abs((_cwd(per, 2) if _cwd(per, 2) is not None else -1) - t2) < 0.2,
              f"CO {per} Tier-2 wait-days={t2} (got {_cwd(per, 2)})")

    print(f"\n{'PASSED' if not fails else 'FAILED'} — {len(fails)} failure(s)")
    return 0 if not fails else 1

if __name__ == "__main__":
    sys.exit(main())
