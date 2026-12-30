"""Folders and Washington report addresses."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
DERIVED = ROOT / "data" / "derived"
RESULTS = ROOT / "results"
for d in (RAW, DERIVED, RESULTS):
    d.mkdir(parents=True, exist_ok=True)

WA_FILES = "https://www.dshs.wa.gov/sites/default/files"
WA_HOSTS = [
    "https://www.dshs.wa.gov/sites/default/files/BHSIA/FMHS/Trueblood",
    "https://manuals.dshs.wa.gov/sites/default/files/BHSIA/FMHS/Trueblood",
]
def wa_report_urls(year: int, month: int):
    """Addresses a monthly report may have: in the folder of the month it was uploaded, then the two older ones."""
    ym = f"{year:04d}-{month:02d}"
    n = 12 * year + month - 1
    uploads = [f"{(n + k) // 12}-{(n + k) % 12 + 1:02d}" for k in (1, 0, 2)]
    return [f"{WA_FILES}/{u}/Trueblood-Report-{ym}.pdf" for u in uploads] + \
           [f"{h}/{year}Trueblood/Trueblood-Report-{ym}.pdf" for h in WA_HOSTS]
