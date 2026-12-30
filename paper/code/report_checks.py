"""Checks that read the monthly Trueblood reports themselves (data/raw/wa/): how much later reports revised a month's
on-time share, and which reports mention the state's Bed Management dashboard. Writes ../outputs/report_checks.json.

Usage: python report_checks.py     (15 to 30 minutes; needs pdfplumber and pymupdf)"""
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path[:0] = [str(HERE), str(ROOT / "src")]
import wa_trueblood as WA
from bms_attribution import _report_text

OUT = HERE.parent / "outputs" / "report_checks.json"
SERVICES = {"restoration": ("restoration", "inpatient"), "jail_evaluation": ("evaluation", "jail")}


SOURCE = re.compile(r"pulled from|drawn from|source of (?:the|these) data|data source", re.I)


def main():
    pdfs = sorted((ROOT / "data/raw/wa").glob("Trueblood-Report-*.pdf")); name = lambda p: p.stem.replace("Trueblood-Report-", "")
    seen = {k: defaultdict(dict) for k in SERVICES}; dash, forensic, both, credited = {}, [], [], []
    for p in pdfs:
        text = _report_text(p); m = re.search(r"[^.]*Bed Management dashboard[^.]*\.", text, re.I)
        if re.search(r"Forensic Data System|FORENSIC DATA SYSTEM", text): forensic.append(name(p))
        if re.search(r"Forensic Data System\s+and\s+Navigator", text, re.I): both.append(name(p))
        if any(re.search(r"bed management", s, re.I) and SOURCE.search(s) for s in text.split(".")): credited.append(name(p))
        if m: dash[name(p)] = m.group(0).strip().replace("\ufb00", "ff").replace("\u019f", "ti").replace("commitee", "committee")
        for row in WA.parse_report(p):
            for k, (stage, setting) in SERVICES.items():
                if (row.get("facility"), row.get("stage"), row.get("setting")) == ("TOTAL", stage, setting) and row.get("pct_within_deadline") is not None: seen[k][row["period"]][name(p)] = float(row["pct_within_deadline"])
    out = {"reports": len(pdfs), "dashboard_mentions": dash, "reports_naming_the_forensic_data_system": len(forensic), "reports_naming_it_with_navigator": len(both), "reports_naming_bed_management_as_a_data_source": credited, "revisions": {}}
    for k, months in seen.items():
        d = {m: max(v.values()) - min(v.values()) for m, v in months.items() if len(v) > 1}; top = max(d, key=d.get)
        out["revisions"][k] = {"months_in_more_than_one_report": len(d), "of_these_from_january_2018": sum(m >= "2018-01" for m in d), "largest_points": round(d[top], 1), "largest_month": top, "months_over_1_point": sorted(m for m in d if d[m] > 1), "largest_from_july_2019": round(max(v for m, v in d.items() if m >= "2019-07"), 1),
                                "first_and_latest_printed_2018_2019": {m: [months[m][min(months[m])], months[m][max(months[m])]] for m in sorted(months) if "2018-01" <= m <= "2019-06"}}
    w = {m: {n: x for n, x in v.items() if "2024-03" <= n <= "2024-10"} for m, v in seen["jail_evaluation"].items()}; d = {m: max(v.values()) - min(v.values()) for m, v in w.items() if len(v) > 1}
    out["jail_evaluation_reports_march_to_october_2024"] = {"reports": sorted({n for v in w.values() for n in v}), "months_compared": len(d), "largest_points": round(max(d.values()), 1), "largest_month": max(d, key=d.get)}
    OUT.write_text(json.dumps(out, indent=1) + "\n"); print("wrote", OUT)


if __name__ == "__main__":
    main()
