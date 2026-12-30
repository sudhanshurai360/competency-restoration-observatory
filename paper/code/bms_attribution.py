"""Which monthly reports name the source of the timeliness tables, and which mention the Bed Management System.
Reads the source PDFs. Writes ../outputs/bms_attribution.json.

Usage: python bms_attribution.py [--check]"""
from __future__ import annotations
import json
import re
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
REPO = _HERE.parent.parent
RAW = REPO / "data" / "raw" / "wa"
OUT = _HERE.parent / "outputs" / "bms_attribution.json"

BMS_DATE = "2024-04"

_ATTR = re.compile(r"Forensic Data System\s+and\s+Navigator Case Management System", re.I)
_BMS = re.compile(r"Bed Management System", re.I)
_FUTURE = re.compile(r"anticipated to begin|will be deployed|will be used to generate", re.I)
_INDEV = re.compile(r"ongoing reporting capabilities are still in development", re.I)
_DEPLOYED = re.compile(r"has been deployed|currently being utilized", re.I)
_SENT = {
    "attribution": re.compile(r"[^.]*Forensic Data System and Navigator Case Management System[^.]*\.", re.I),
    "future_tense": re.compile(r"[^.]*anticipated to begin[^.]*\.", re.I),
    "in_development": re.compile(r"[^.]*ongoing reporting capabilities are still in development[^.]*\.", re.I),
}


def _report_text(pdf: Path) -> str:
    """Text of one report."""
    import pymupdf
    doc = pymupdf.open(pdf)
    try:
        txt = "\n".join(doc[i].get_text() for i in range(doc.page_count))
    finally:
        doc.close()
    return re.sub(r"\s+", " ", txt)


def _ym(pdf: Path) -> str:
    """Report month from the file name."""
    return pdf.name.replace("Trueblood-Report-", "").replace(".pdf", "")


def compute() -> dict:
    """Collect the statements from every report."""
    reports = sorted(RAW.glob("Trueblood-Report-*.pdf"))
    if not reports:
        raise FileNotFoundError(f"no raw reports under {RAW} -- cannot derive BMS attribution")
    attr, bms, future, indev, deployed = [], [], [], [], []
    quotes: dict[str, str] = {}
    for pdf in reports:
        ym, t = _ym(pdf), _report_text(pdf)
        if _ATTR.search(t):
            attr.append(ym)
        if _BMS.search(t):
            bms.append(ym)
        if _FUTURE.search(t):
            future.append(ym)
        if _INDEV.search(t):
            indev.append(ym)
        if _DEPLOYED.search(t):
            deployed.append(ym)
        for kind in _SENT:
            if not quotes.get(kind):
                s = _first_sentence(kind, t)
                if s:
                    quotes[kind] = s

    all_ym = [_ym(p) for p in reports]
    post_break = [y for y in all_ym if y >= BMS_DATE]
    attr_missing_post_break = [y for y in post_break if y not in attr]

    return {
        "bms_date": BMS_DATE,
        "attribution_reports_n": len(attr),
        "attribution_first": attr[0] if attr else None,
        "attribution_last": attr[-1] if attr else None,
        "attribution_covers_every_post_break_report": not attr_missing_post_break,
        "attribution_missing_post_break": attr_missing_post_break,
        "bms_mention_reports": bms,
        "bms_mention_n": len(bms),
        "bms_first_mention": bms[0] if bms else None,
        "bms_last_mention": bms[-1] if bms else None,
        "bms_future_tense_reports": future,
        "bms_in_development_reports": indev,
        "bms_deployed_tool_reports": deployed,


        "quote_attribution": quotes.get("attribution"),
        "quote_future_tense": quotes.get("future_tense"),
        "quote_in_development": quotes.get("in_development"),
    }


def _first_sentence(kind: str, text: str) -> str | None:
    """First sentence of a given kind."""
    m = _SENT[kind].search(text)
    return m.group(0).strip() if m else None


def _load() -> dict:
    """Saved results."""
    return json.loads(OUT.read_text())


def main() -> int:
    """Write the results, or compare with the saved ones."""
    check = "--check" in sys.argv
    fresh = compute()
    if check:
        if not OUT.exists():
            print(f"NO {OUT.name} — run `python bms_attribution.py` first"); return 1
        stored = _load()
        if stored != fresh:
            diff = [k for k in set(stored) | set(fresh) if stored.get(k) != fresh.get(k)]
            print(f"FAIL bms_attribution.py --check: re-derivation differs from the saved "
                  f"{OUT.name} on {sorted(diff)}"); return 1
        print(f"OK — bms_attribution.py --check ({OUT.name} matches the PDFs)"); return 0
    OUT.write_text(json.dumps(fresh, indent=2))
    print(f"wrote {OUT}  (attribution {fresh['attribution_first']}..{fresh['attribution_last']}, "
          f"{fresh['attribution_reports_n']} reports; BMS mentioned {fresh['bms_mention_reports']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
