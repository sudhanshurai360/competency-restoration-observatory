"""Puts Washington and Oregon in one table. wait_basis, wait_stat and is_aggregate say what each value measures."""
import pandas as pd
import config as C

COMMON = ["state", "period", "unit", "stage", "waitlist_count",
          "wait_days", "wait_stat", "wait_basis", "compliance_pct", "deadline_days",
          "has_decree", "is_aggregate", "source_sha"]

def _shape(df):
    """Keep the shared columns."""
    return df.reindex(columns=COMMON)

def load_wa():
    """Washington rows; waits are medians, from order to completion."""
    df = pd.read_parquet(C.DERIVED / "wa_trueblood_panel.parquet").copy()
    df["unit"] = df["facility"] + "/" + df["setting"]
    df["wait_basis"] = "days_to_completion"
    df["waitlist_count"] = pd.NA
    df["wait_days"] = df["median_days_to_completion"]
    df["wait_stat"] = "median"
    df["compliance_pct"] = df["pct_within_deadline"]
    df["deadline_days"] = [14 if (s == "evaluation" and st == "jail") else 7
                            for s, st in zip(df["stage"], df["setting"])]
    df["has_decree"] = True
    df["is_aggregate"] = df["facility"].eq("TOTAL")
    return _shape(df)

def load_or():
    """Oregon rows; waits are means, to admission."""
    df = pd.read_parquet(C.DERIVED / "or_osh.parquet")
    w = df.pivot_table(index="period", columns="metric", values="value", aggfunc="first").reset_index()
    w["state"] = "OR"; w["unit"] = "OSH/aid_assist"; w["stage"] = "ist"
    w["wait_basis"] = "days_to_admission"
    w["wait_days"] = w.get("avg_wait_days")
    w["wait_stat"] = "mean"
    w["compliance_pct"] = w.get("pct_within_7day")
    w["deadline_days"] = 7
    w["has_decree"] = True
    w["is_aggregate"] = False
    w["source_sha"] = "or_osh"
    return _shape(w)

def build():
    """Both states in one table."""
    parts = [load_wa(), load_or()]
    return pd.concat(parts, ignore_index=True).sort_values(["state", "unit", "period"])

def main():
    """Save the table and print a summary."""
    panel = build()
    out = C.DERIVED / "panel_cross_state.parquet"
    panel.to_parquet(out, index=False)
    print(f"=== Competency Restoration Observatory cross-state panel: {len(panel)} rows, {panel.state.nunique()} states -> {out.name} ===")
    print("")
    print("COVERAGE MAP:")
    cov = (panel.assign(has_count=panel.waitlist_count.notna(), has_days=panel.wait_days.notna(),
                        has_comp=panel.compliance_pct.notna())
           .groupby("state").agg(rows=("period", "size"), periods=("period", "nunique"),
                                 first=("period", "min"), last=("period", "max"),
                                 count=("has_count", "sum"), days=("has_days", "sum"),
                                 compliance=("has_comp", "sum"), decree=("has_decree", "first")))
    print(cov.to_string())

    print("\n=== latest wait by unit (without all-facility rows) ===")
    adm = panel[panel.wait_basis.isin(["days_to_admission", "days_to_completion"])
                & panel.wait_days.notna() & ~panel.is_aggregate]
    latest = adm.sort_values("period").groupby(["state", "unit"]).tail(1)
    for _, r in latest.sort_values(["has_decree", "wait_days"], ascending=[False, True]).iterrows():
        comp = f", {r.compliance_pct:.0f}% within {int(r.deadline_days)}d" if pd.notna(r.compliance_pct) else ""
        dl = f"limit {int(r.deadline_days)}d" if pd.notna(r.deadline_days) else "NO deadline"
        print(f"  {'DECREE' if r.has_decree else 'no-dec'} {r.state} {r.unit:22} {r.period}: {r.wait_days:5.1f}d {r.wait_stat} ({dl}){comp}")

    print("\n=== latest waitlist count ===")
    stock = panel[panel.waitlist_count.notna() & ~panel.is_aggregate].sort_values("period").groupby(["state", "unit"]).tail(1)
    for _, r in stock.sort_values("waitlist_count", ascending=False).iterrows():
        dl = f"limit {int(r.deadline_days)}d" if pd.notna(r.deadline_days) else "NO deadline"
        print(f"  {'DECREE' if r.has_decree else 'no-dec'} {r.state} {r.unit:22} {r.period}: {int(r.waitlist_count):>5} waiting ({dl})")
    return panel

if __name__ == "__main__":
    main()
