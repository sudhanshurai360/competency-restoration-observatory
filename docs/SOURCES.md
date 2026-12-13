# Sources

This deposit covers **Washington** and **Oregon** (the harmonized panel) plus a **Colorado** second-jurisdiction validation series, each under a
**federal court order on competency-restoration admission timeliness**. Each state's
series is rebuilt from that state's own public reports. **Per-file provenance** — exact filename, source
URL where a stable one is known, and SHA-256 — is in `SOURCES.csv` at the archive root (95 Washington + 20 Oregon + 11 Colorado =
126 documents). The bundled source documents live under `data/raw/<state>/`; the terms of
their redistribution are in `data/raw/NOTICE`.

Direct PDF links to these reports are unstable and rot over time — Washington's own monthly reports moved
hosts partway through the series (`www.dshs.wa.gov` → `manuals.dshs.wa.gov`). Provenance is therefore
anchored on a **stable landing / docket page per state plus a SHA-256 for every file** (in `SOURCES.csv`),
`url_confidence="confirmed"` means the file was fetched directly from the recorded URL (byte-for-byte
verified by its SHA-256) and then renamed locally to this project's `YYYY.MM.DD-...` convention — the two
differ by design, not a provenance error (e.g. the v2.1.0 Oregon additions: the recorded URLs still carry
the publisher's own "4th"/"5th Report" filenames).
not on direct download URLs.

## Landing pages

| State | Governing matter | Stable source (landing / docket) |
|---|---|---|
| Washington | *Trueblood v. DSHS*, No. 2:14-cv-01178 (W.D. Wash.) — federal settlement/injunction, 7-day admission standard | https://www.dshs.wa.gov/bha/court-monitor-reports |
| Oregon | *Oregon Advocacy Center v. Mink* / *Bowman*, No. 3:02-cv-00339 (D. Or.) — federal injunction, 7-day admission standard | https://www.oregon.gov/oha/osh/pages/mink-bowman.aspx |
| Colorado | *Center for Legal Advocacy v. Barnes*, No. 1:11-cv-02285-NYW (D. Colo.) — federal consent decree; Tier-1 (7-day) / Tier-2 (phased) deadlines, special-master reports | https://storage.courtlistener.com/recap/gov.uscourts.cod.128117/ |

## Washington — *Trueblood v. DSHS* (No. 2:14-cv-01178, W.D. Wash.)
Federal settlement/injunction with a 7-day admission standard for restoration and inpatient
evaluation, and a looser 14-day standard for jail-based evaluation only, monitored
monthly. This is the dense, load-bearing series.
- **Publisher:** WA DSHS, Office of Forensic Mental Health Services.
- **Documents:** monthly *Trueblood* court-monitor compliance reports (`data/raw/wa/`).
- **Landing page:** https://www.dshs.wa.gov/bha/court-monitor-reports

## Oregon — *Oregon Advocacy Center v. Mink* / *Bowman* (No. 3:02-cv-00339, D. Or.)
Federal injunction requiring admission of aid-and-assist defendants to the Oregon State Hospital within
7 days; a court-appointed neutral expert / monitor reports periodically, and contempt fines accrue under
the order. A sparser, decree-vs-decree comparison series.
- **Publisher:** Oregon Health Authority / Oregon State Hospital; the court's neutral expert / monitor.
- **Documents:** neutral-expert (Pinals) & court-monitor reports and status filings (`data/raw/or/`).
- **Landing page:** https://www.oregon.gov/oha/osh/pages/mink-bowman.aspx

---

Washington and Oregon share the same 7-day admission decree but still measure and publish somewhat different
things (a wait *time* vs. a waitlist *stock*; admission time vs. completion time; monthly vs. periodic
cadence). Every measure in the harmonized panel carries an explicit basis flag so non-comparable measures
are never silently mixed — see `docs/PIPELINE.md` and `src/harmonize.py`. For the exact file-by-file list,
source URLs, and checksums, see `SOURCES.csv`.
