"""Competency Restoration Observatory validation — assert extracted WA values match the raw PDF (trust nothing un-checked).

Ground-truth anchors read by eye from the raw 2024-06 report, Table 2
(WSH jail-based evaluations), row May-23:  Court Orders Completed = 491,
avg days-to-completion = 12.7, median = 13.0, first compliance % = 85.

(An earlier generalization here — "restoration values are an order of magnitude faster, median
~5-7 days, ~80-97%" — was removed as true only for the post-2024 era and contradicted by this
file's own pre-break RESTO_ANCHORS below.)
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
    # NOTE: this check is structurally incapable of failing -- build_panel() runs
    # drop_duplicates() on this very key before writing the parquet, so by the time the
    # frame reaches here the duplicates are gone whether or not they ever existed. It is
    # kept as a cheap schema tripwire for a hand-edited or externally-supplied panel only.
    # The assert that can actually catch a misattributed table runs PRE-dedup, inside
    # wa_trueblood.build_panel(); do not read this line as covering that.
    dup = df.duplicated(["facility", "stage", "setting", "period"]).sum()
    check(dup == 0, f"no dup (facility,stage,setting,period) (got {dup})")

    # Facility additivity. DSHS publishes the TOTAL restoration grid on its own page in its
    # own table, so TOTAL == WSH + ESH + RTF is a CROSS-TABLE identity the extractor cannot
    # manufacture -- a genuine external check on facility attribution, and it costs nothing.
    #
    # Sum over the facilities PRESENT in each period (min_count=1), not over all three.
    # Requiring all three would make the check vacuous in exactly the case that matters: a
    # misattributed table both corrupts one facility's row AND leaves the other facility's
    # row missing, so demanding a complete trio excludes the broken months from comparison.
    # Measured on the pre-fix panel, summing present facilities flags all 4 damaged months
    # (2018-08..11: TOTAL 108/100/131/118 against sums of 88/45/54/48, RTF absent); the
    # all-three form flagged 0 of them. Legitimately RTF-less months still pass: before
    # 2018-08 DSHS reported RTF combined into WSH (stated in the WSH table's own footnote 1),
    # and there TOTAL == WSH+ESH holds exactly.
    # SCOPE IS DELIBERATE: restoration/inpatient, orders_completed, and nothing else. Measured
    # 2026-11-25 across the whole panel before fixing this scope in place --
    #   restoration/inpatient  orders_completed  TOTAL == WSH+ESH+RTF : 0 of 102 violations
    #   restoration/inpatient  orders_signed                          : 1 of 104
    #   evaluation/jail        orders_completed  TOTAL == WSH+ESH     : 6 of 102
    #   evaluation/inpatient   orders_completed  TOTAL == WSH+ESH     : 2 of 102
    # Do NOT widen this to those families "for more coverage" -- the identity genuinely does
    # not hold there, so widening buys false failures, not safety. Two distinct reasons:
    #  (a) orders_signed mixes report vintages. Latest-vintage-wins runs per series, so one
    #      period can draw its facilities from different reports (2018-08 takes ESH from the
    #      2019-06 report, TOTAL from 2019-08, WSH and RTF from 2019-09) and DSHS restated
    #      between them. Completions happen to agree across those vintages; signed does not.
    #  (b) the evaluation TOTAL is not WSH+ESH. Checked within a SINGLE report, so vintage
    #      mixing is excluded: 2021-06 (Trueblood-Report-2022-07.pdf) has WSH 14 + ESH 11
    #      against a TOTAL of 27, and 2025-04 (Trueblood-Report-2026-05.pdf) has 18 + 6
    #      against 25. DSHS's evaluation total carries a component these two columns do not,
    #      so there is no identity here to assert.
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

    print("--- value anchors (vs raw 2024-06 Table 2, May-23) ---")
    ev = df[(df.facility == "WSH") & (df.stage == "evaluation") & (df.setting == "jail") & (df.period == "2023-05")]
    if len(ev) == 1:
        r = ev.iloc[0]
        check(abs((r.orders_completed or 0) - 491) <= 1, f"WSH jail-eval 2023-05 completed≈491 (got {r.orders_completed})")
        # avg=12.7 is named in the module docstring, so anchor it here too (don't just assert it).
        check(abs((r.avg_days_to_completion or 0) - 12.7) <= 0.5, f"WSH jail-eval 2023-05 avg≈12.7 (got {r.avg_days_to_completion})")
        check(abs((r.median_days_to_completion or 0) - 13) <= 1, f"WSH jail-eval 2023-05 median≈13 (got {r.median_days_to_completion})")
        check(abs((r.pct_within_deadline or 0) - 85) <= 3, f"WSH jail-eval 2023-05 pct≈85 (got {r.pct_within_deadline})")
    else:
        check(False, f"exactly one WSH jail-eval 2023-05 row (got {len(ev)})")

    # Additional hand-read anchors: TOTAL inpatient RESTORATION, read by eye from the
    # 2025-06 report Table 11 (WSH+ESH+BHTCs totals).
    # (completed, avg-days, median-days, %-within-7-from-signature)
    print("--- value anchors (TOTAL inpatient restoration, from 2025-06 report Table 11) ---")
    # v1.1: three anchors added for the extended window, read BY EYE off
    # Trueblood-Report-2026-06.pdf, Table 11, page 37 — not derived from the panel, which would
    # make the check circular. That page also re-prints May-25 as "177 ... 4.9 5.0 93 %",
    # independently reconfirming the pre-existing 2025-05 anchor from a different report vintage.
    # v1.1 PRE-BREAK anchors. Every anchor above is 2024-10 or later, i.e. all six sat
    # on the POST-break side: the 74 pre-break months carrying the entire counterfactual — the
    # ~11% pre-compliance level and the pre-trend the effect size is measured against — had no
    # hand-read value at all, and they are parsed by the OLDER table layout, the code path most
    # likely to be wrong. These five are read BY EYE, one per year across the pre-period.
    #
    # READ FROM THE VINTAGE THE PANEL ACTUALLY USED (named in its `report` column), not from the
    # first report to print the month. These figures MATURE: report 2022-08 prints Jun-22 as
    # "113 65.1 69.0 12 %" while the authoritative 2023-07 vintage prints "131 65.1 69.0 11 %".
    # Anchoring on an early vintage would fail the gate for a correct reason and invite "fixing"
    # working code to match a stale number.
    #   2019-06  Trueblood-Report-2020-07.pdf p20: Jun-19 ... 159 43.8 49.0 18 % 19 % 20 %
    #   2020-06  Trueblood-Report-2021-07.pdf p21: Jun-20 ...  75 70.4 69.0  4 %  4 %  4 %
    #   2021-06  Trueblood-Report-2022-07.pdf p23: Jun-21 ... 124 34.0 33.5  2 %  5 %  6 %
    #   2022-06  Trueblood-Report-2023-07.pdf p24: Jun-22 ... 131 65.1 69.0 11 % 11 % 11 %
    #   2023-06  Trueblood-Report-2024-05.pdf p24: Jun-23 ... 174 77.5 69.5  6 %  6 %  7 %
    # The trailing trio is the three published compliance definitions; we score the STRICTEST
    # (first). 2021-06's 2/5/6 split is the clearest demonstration that they are not interchangeable.
    RESTO_ANCHORS = [
        ("2019-06", 159, 43.8, 49.0, 18),  # pre-break
        ("2020-06",  75, 70.4, 69.0,  4),  # pre-break
        ("2021-06", 124, 34.0, 33.5,  2),  # pre-break (strictest of 2/5/6)
        ("2022-06", 131, 65.1, 69.0, 11),  # pre-break, crisis
        ("2023-06", 174, 77.5, 69.5,  6),  # pre-break, crisis peak
        ("2024-10", 173, 6.0, 6.0, 91),
        ("2025-03", 192, 5.4, 5.0, 95),
        ("2025-05", 177, 4.9, 5.0, 93),
        ("2025-11", 158, 5.2, 5.5, 98),   # the post-break peak
        ("2026-01", 160, 5.5, 5.0, 90),
        ("2026-05", 144, 4.7, 5.0, 95),   # was the last period before the 2026-09 extension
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

    # F9/F10 mechanism anchors: the manuscript's
    # "The enforcement context" section names two new 29-bed WSH restoration wards (F9/F10,
    # opened May 2023) as a documented, dated capacity increment, using facility-level WSH
    # restoration wait times for Apr-2023 through Apr-2024. Read BY EYE from the MATURE-data
    # table (Table 4a), not an earlier report vintage's monthly bullet — those vintages disagree
    # (the same report-maturation phenomenon RESTO_ANCHORS above is already careful about).
    #   WSH Apr-23  Trueblood-Report-2024-05.pdf, Table 4a: avg 158.8
    #   WSH May-23  Trueblood-Report-2024-06.pdf, Table 4a: avg 153.4
    #   WSH Jun-23  Trueblood-Report-2024-06.pdf, Table 4a: avg  88.4
    #   WSH Jul-23  Trueblood-Report-2024-08.pdf, Table 4a: avg  79.8
    #   WSH Aug-23  Trueblood-Report-2024-09.pdf, Table 4a: avg  64.2
    #   WSH Sep-23  Trueblood-Report-2024-10.pdf, Table 4a: avg  48.2
    #   WSH Oct-23  Trueblood-Report-2024-11.pdf, Table 4a: avg  33.0
    #   WSH Nov-23  Trueblood-Report-2024-12.pdf, Table 4a: avg  30.3
    #   WSH Dec-23  Trueblood-Report-2025-01.pdf, Table 4a: avg  26.5
    #   WSH Jan-24  Trueblood-Report-2025-02.pdf, Table 4a: avg  19.2
    #   WSH Feb-24  Trueblood-Report-2025-03.pdf, Table 4a: avg  12.6
    #   WSH Mar-24  Trueblood-Report-2025-04.pdf, Table 4a: avg  10.0
    #   WSH Apr-24  Trueblood-Report-2025-05.pdf, Table 4a: avg   5.3
    print("--- WSH restoration wait, Apr-2023 through Apr-2024 (F9/F10 mechanism anchors) ---")
    F9F10_ANCHORS = [
        ("WSH", "2023-04", 158.8), ("WSH", "2023-05", 153.4), ("WSH", "2023-06", 88.4),
        ("WSH", "2023-07", 79.8), ("WSH", "2023-08", 64.2), ("WSH", "2023-09", 48.2),
        ("WSH", "2023-10", 33.0), ("WSH", "2023-11", 30.3), ("WSH", "2023-12", 26.5),
        ("WSH", "2024-01", 19.2), ("WSH", "2024-02", 12.6), ("WSH", "2024-03", 10.0),
        ("WSH", "2024-04", 5.3),
    ]
    for fac, per, avg in F9F10_ANCHORS:
        row = df[(df.facility == fac) & (df.stage == "restoration")
                 & (df.setting == "inpatient") & (df.period == per)]
        if len(row) == 1:
            check(abs((row.iloc[0].avg_days_to_completion or 0) - avg) <= 0.05,
                  f"{fac} restoration {per} avg≈{avg} (got {row.iloc[0].avg_days_to_completion})")
        else:
            check(False, f"exactly one {fac} restoration {per} row (got {len(row)})")

    print("--- sanity ranges ---")
    res = df[(df.facility == "WSH") & (df.stage == "restoration")]
    # restoration legitimately ran 60-189 days during the 2020-23 crisis (then ~5 days by 2025) -> wide sane bound
    # .all(), not .mean() > 0.98: the tolerance allowed ~2 of 101 rows to be arbitrarily wrong and
    # still pass. Verified 0 rows fall outside [0,400], so the loose form was buying nothing.
    check(res["median_days_to_completion"].dropna().between(0, 400).all(),
          f"WSH restoration median days in [0,400] (max {res['median_days_to_completion'].max():.0f})")
    check(df["pct_within_deadline"].dropna().between(0, 100).all(), "all compliance % in [0,100]")

    print("--- column-alignment via internal consistency ---")
    # if columns are correctly aligned, longer waits must mean LOWER compliance% (strong negative corr)
    cc = df[["median_days_to_completion", "pct_within_deadline"]].dropna()
    rho = cc["median_days_to_completion"].corr(cc["pct_within_deadline"])
    check(rho < -0.3, f"median-days vs compliance% correlation is negative (rho={rho:.2f}) -> columns aligned")

    print("--- crisis->recovery arc captured (face validity) ---")
    # Anchor the recovery end on the LAST period in the panel, not a hardcoded date. The old
    # form pinned "2025-05"; when the window extended, that check kept PASSING while silently
    # testing a mid-series month instead of the end of the series — passing for the wrong
    # reason is worse than failing. This form states what it means at any window.
    arc = res.set_index("period")["pct_within_deadline"].dropna()
    if "2023-05" in arc.index and len(arc):
        last = arc.index.max()
        check(arc["2023-05"] < 25 and arc[last] > 80,
              f"WSH restoration compliance rose from crisis ({arc['2023-05']:.0f}% @2023-05) "
              f"to recovery ({arc[last]:.0f}% @{last}, last period in panel)")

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
    # These 11 anchors previously
    # lived ONLY in or_osh.py's own __main__, duplicating the same source-verification work
    # checks.py already does for the 5 anchors above, with no single gated source of truth.
    check(abs((_org("2025-08", "avg_wait_days") or 0) - 10.2) < 0.1, f"OR Aug-2025 avg_wait=10.2d (flow) (got {_org('2025-08','avg_wait_days')})")
    check(abs((_org("2025-08", "waitlist_count") or 0) - 34) < 1, f"OR Aug-2025 waitlist_count=34 (got {_org('2025-08','waitlist_count')})")
    check(abs((_org("2025-08", "pct_within_7day") or 0) - 7.5) < 0.2, f"OR Aug-2025 pct_within_7day=7.5 (got {_org('2025-08','pct_within_7day')})")
    check(abs((_org("2025-11", "avg_wait_days") or 0) - 19.1) < 0.1, f"OR Nov-2025 avg_wait=19.1d (flow) (got {_org('2025-11','avg_wait_days')})")
    check(abs((_org("2022-05", "waitlist_stock") or 0) - 67) < 1, f"OR baseline May-2022 stock~67 (got {_org('2022-05','waitlist_stock')})")
    check(abs((_org("2022-05", "waitlist_stock_avg_days") or 0) - 16.2) < 0.1, f"OR baseline May-2022 avg~16.2d (got {_org('2022-05','waitlist_stock_avg_days')})")
    check(abs((_org("2025-04", "admits") or 0) - 128) < 1, f"OR Apr-2025 admits=128 (got {_org('2025-04','admits')})")
    check(abs((_org("2025-10", "orders_received") or 0) - 100) < 1, f"OR 2025-10 orders=100 dedup-fix (got {_org('2025-10','orders_received')})")
    check(abs((_org("2023-11", "admits") or 0) - 108) < 1, f"OR Nov-2023 admits=108 recovered (got {_org('2023-11','admits')})")
    check(abs((_org("2023-11", "pct_within_7day") or 0) - 93.5) < 0.2, f"OR Nov-2023 within7=93.5 recovered (got {_org('2023-11','pct_within_7day')})")
    check(abs((_org("2026-03", "census_civil") or 0) - 35) < 1, f"OR 2026-03 census_civil=35 (got {_org('2026-03','census_civil')})")

    # v2.1.0 additions (2026-12-09): the release's own new content, hand-read directly from the
    # two newly-added reports' raw pages (not re-derived from the parquet) -- see SOURCES.csv for
    # the two files and CHANGELOG.md's v2.1.0 entry for the full reasoning, including why the
    # end-of-month readings are a separate metric from the Table-1 stock series.
    check(abs((_org("2026-06", "waitlist_stock_avg_days") or 0) - 7.6) < 0.1, f"OR 2026-06 stock=7.6d (got {_org('2026-06','waitlist_stock_avg_days')})")
    check(abs((_org("2026-08", "waitlist_stock_avg_days") or 0) - 4.8) < 0.1, f"OR 2026-08 stock=4.8d (got {_org('2026-08','waitlist_stock_avg_days')})")
    check(abs((_org("2026-05", "avg_wait_days") or 0) - 12.4) < 0.1, f"OR 2026-05 flow=12.4d (got {_org('2026-05','avg_wait_days')})")
    check(abs((_org("2026-06", "contempt_fines_accrued_musd") or 0) - 4.4985) < 0.001, f"OR 2026-06 contempt=$4.4985M (got {_org('2026-06','contempt_fines_accrued_musd')})")
    check(abs((_org("2026-08", "waitlist_eom_avg_days") or 0) - 2.3) < 0.1, f"OR 2026-08 end-of-month stock=2.3d (got {_org('2026-08','waitlist_eom_avg_days')})")
    check(abs((_org("2026-08", "waitlist_eom_count") or 0) - 6) < 0.5, f"OR 2026-08 end-of-month count=6 (got {_org('2026-08','waitlist_eom_count')})")

    # --- CO: special-master Tier-1/Tier-2 anchors, hand-read from the raw report ---
    # These six waitlist counts were read by eye from the rendered page 14 of sm_2024-11-28.pdf
    # (Doc 301) -- the one CO report whose broken cid-encoded font forces OCR recovery, so this
    # anchor doubles as a tripwire on the OCR path specifically (the full series is already gated
    # by verify.py's rebuild-from-raw hash).
    print("--- CO value anchors (hand-read: Doc 301 OCR pages 14 & 11, plus wait-days from other reports) ---")
    cop = pd.read_parquet(C.DERIVED / "co_special_master.parquet")
    def _cog(period, tier, metric="tier_waitlist_count"):
        s = cop[(cop.period == period) & (cop.tier == tier) & (cop.metric == metric)]["value"]
        return s.iloc[0] if len(s) else None
    for per, t1, t2 in [("2024-08", 16, 200), ("2024-09", 18, 198), ("2024-10", 16, 192)]:
        check(abs((_cog(per, 1) if _cog(per, 1) is not None else -1) - t1) < 0.5,
              f"CO {per} Tier-1 waitlist={t1} (got {_cog(per, 1)})")
        check(abs((_cog(per, 2) if _cog(per, 2) is not None else -1) - t2) < 0.5,
              f"CO {per} Tier-2 waitlist={t2} (got {_cog(per, 2)})")
    # CO wait-days anchors (tier_wait_days_restoration), hand-read from the source tables, to match
    # the WA standard of anchoring the wait values too (2024-08 is the OCR-recovered Doc 301, p.11).
    def _cwd(period, tier):
        return _cog(period, tier, "tier_wait_days_restoration")
    for per, t1, t2 in [("2024-08", 40.3, 111.3), ("2024-02", 48.5, 111.2), ("2026-03", 27.0, 82.0)]:
        check(abs((_cwd(per, 1) if _cwd(per, 1) is not None else -1) - t1) < 0.2,
              f"CO {per} Tier-1 wait-days={t1} (got {_cwd(per, 1)})")
        check(abs((_cwd(per, 2) if _cwd(per, 2) is not None else -1) - t2) < 0.2,
              f"CO {per} Tier-2 wait-days={t2} (got {_cwd(per, 2)})")
    # Six further anchors, hand-read directly from ECF 314 (p.11, monthly table) and ECF 320 (p.11-12),
    # added with the sm_2025-08-28.pdf period-dating bug fix (see CHANGELOG.md) -- these are exactly
    # the months that bug mis-dated, so they double as a tripwire on that fix specifically.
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
