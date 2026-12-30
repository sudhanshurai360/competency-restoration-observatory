"""How much later reports revised each month's restoration on-time share. Reads the source PDFs.
Writes ../outputs/vintage_stability.json.

Usage: python vintage_stability.py [--check]"""
from __future__ import annotations
import json
import sys
from collections import defaultdict
from pathlib import Path

_HERE = Path(__file__).resolve().parent
REPO = _HERE.parent.parent
RAW = REPO / "data" / "raw" / "wa"
OUT = _HERE.parent / "outputs" / "vintage_stability.json"

CHANGEOVER_SETTLED = "2019-07"


def compute() -> dict:
    """Read every report and compare the values printed for each month."""
    sys.path.insert(0, str(_HERE.parent.parent / "src"))
    import wa_trueblood as wa
    reports = sorted(RAW.glob("Trueblood-Report-*.pdf"))
    if not reports:
        raise FileNotFoundError(f"no raw reports under {RAW}")
    by_period: dict[str, dict[str, float]] = defaultdict(dict)
    for pdf in reports:
        vint = pdf.name.replace("Trueblood-Report-", "").replace(".pdf", "")
        for r in wa.parse_report(pdf):
            if (r.get("facility") == "TOTAL" and r.get("stage") == "restoration"
                    and r.get("setting") == "inpatient" and r.get("pct_within_deadline") is not None):
                by_period[r["period"]][vint] = float(r["pct_within_deadline"])

    spreads = {}
    for per, vals in by_period.items():
        if len(vals) >= 2:
            spreads[per] = max(vals.values()) - min(vals.values())

    n = len(spreads)
    gt1 = sorted([p for p, s in spreads.items() if s > 1.0], key=lambda p: -spreads[p])
    gt5 = [p for p, s in spreads.items() if s > 5.0]
    gt10 = [p for p, s in spreads.items() if s > 10.0]
    max_period = max(spreads, key=lambda p: spreads[p])
    post = {p: s for p, s in spreads.items() if p >= CHANGEOVER_SETTLED}
    post_max = max(post.values()) if post else 0.0
    return {
        "series": "statewide restoration inpatient pct_within_deadline (within 7 days of signature)",
        "n_reports_parsed": len(reports),
        "n_periods_compared": n,
        "n_revised_gt1pp": len(gt1),
        "pct_revised_gt1pp": round(100 * len(gt1) / n),
        "max_spread_pp": round(max(spreads.values())),
        "max_spread_period": max_period,
        "n_revised_gt5pp": len(gt5),
        "n_revised_gt10pp": len(gt10),
        "changeover_settled_after": CHANGEOVER_SETTLED,
        "post_changeover_max_pp": round(post_max),
        "gt5pp_periods_all_in_changeover": all(p < CHANGEOVER_SETTLED for p in gt5),
        "gt1pp_periods": gt1,
    }


def main() -> int:
    """Write the results, or compare with the saved ones."""
    check = "--check" in sys.argv
    fresh = compute()
    if check:
        if not OUT.exists():
            print(f"NO {OUT.name} — run `python vintage_stability.py` first"); return 1
        stored = json.loads(OUT.read_text())
        if stored != fresh:
            diff = sorted(k for k in set(stored) | set(fresh) if stored.get(k) != fresh.get(k))
            print(f"FAIL vintage_stability.py --check: differs from the saved {OUT.name} on {diff}"); return 1
        print(f"OK — vintage_stability.py --check ({OUT.name} matches the PDFs)"); return 0
    OUT.write_text(json.dumps(fresh, indent=2))
    print(f"wrote {OUT}: {fresh['n_revised_gt1pp']}/{fresh['n_periods_compared']} months revised >1pp "
          f"(max {fresh['max_spread_pp']}pp at {fresh['max_spread_period']}; "
          f"post-{CHANGEOVER_SETTLED} max {fresh['post_changeover_max_pp']}pp)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
