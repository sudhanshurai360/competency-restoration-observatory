"""Competency Restoration Observatory — re-executing verify gate (RE-EXECUTE, do not re-read).

Two responsibilities:
  1. RAW PROVENANCE: every raw input PDF's SHA-256 must match the committed manifest (results/canonical.json).
     A swapped/re-downloaded source fails here.
  2. RE-EXECUTION: re-run every extractor build() from data/raw/ and assert the output is content-identical
     to the committed derived parquet (catches code/version drift + the R1 "committed code != committed
     artifact" hole). Plus harmonized-panel SCHEMA + PERIOD invariants (catches C2/C4/C5 regressions).

Steps 1-3 (raw provenance, re-execution, harmonized-panel invariants) are shared, generic gate
logic factored into `_gate_core.py` — see that module's docstring for why it's a small duplicated
file (ported from src/verify.py) rather than a cross-tree import: this bundle must stay
self-contained and deposit-able, with no dependency on the dev tree's directory layout. Everything
below is what's genuinely specific to THIS (public, WA+OR-only) tree: `_builders()` and the
correctness-anchor step. The dev tree additionally runs a CO-only invariant and 4 more gate steps
(WA outlier reconcile, its_analysis/phase4_analysis re-execution, dashboard reproduction) that have
no counterpart here. This gate ships no dashboard, `its_analysis.py`, or `phase4_analysis.py`; it
does ship `wa_outliers.py` and the two WA series it builds, but does not run the outlier-reconcile
step over them (that step belongs to the full dev gate).

Usage:
  python verify.py            -> verify against results/canonical.json (fails on drift)
  python verify.py --commit   -> (re)generate results/canonical.json from current raw+derived state
"""
from __future__ import annotations
import sys, json
from pathlib import Path
import config as C
import _gate_core as G

MANIFEST = C.RESULTS / "canonical.json"


def _builders():
    import wa_trueblood, or_osh, co_special_master
    return {
        # offline=True is mandatory here: the gate re-executes against the SHA-pinned raw inputs
        # in canonical.json. Previously build_panel fetched any report missing from data/raw/,
        # so every run hit the network for months that were never published (2022-12, 2023-03)
        # and a later backfill by the publisher could have silently changed a panel we assert is
        # content-addressed. The gate must be deterministic and runnable with no network.
        "wa_trueblood_panel": lambda: wa_trueblood.build_panel(wa_trueblood.canonical_months(), offline=True),
        "or_osh":             lambda: or_osh.build(),
        # Colorado special-master series (Tier-1/Tier-2 wait days + waitlist counts), re-executed
        # from the raw reports in data/raw/co/ exactly like WA/OR. One report (sm_2024-11-28.pdf,
        # Doc 301) has a broken cid-encoded font; six of its values are recovered by OCR of the
        # page render (needs Tesseract on PATH -- see requirements.txt). Not part of the harmonized
        # cross-state panel: a standalone second-jurisdiction validation series.
        "co_special_master":  lambda: co_special_master.build(),
    }


def commit():
    import harmonize
    G.commit(MANIFEST, C.RAW, C.DERIVED, _builders(), harmonize.build)


def verify() -> int:
    if not MANIFEST.exists():
        print("NO canonical.json — run `python verify.py --commit` first"); return 1
    man = json.loads(MANIFEST.read_text())
    fails = []
    def chk(ok, msg):
        print(("  OK  " if ok else "  FAIL ") + msg); (fails.append(msg) if not ok else None)

    G.env_note()
    G.verify_provenance_and_reexecution(man, C.RAW, C.DERIVED, _builders(), chk)

    import harmonize
    G.verify_panel_invariants(man, C.DERIVED, harmonize.build, chk)

    print("\n=== 4. CORRECTNESS anchors (checks.py) ===")
    try:
        import checks
        rc = checks.main()
        chk(rc == 0, f"checks.py value-anchor suite passed (rc={rc})")
    except Exception as e:
        chk(False, f"checks.py raised {type(e).__name__}: {e}")

    print(f"\n{'PASSED' if not fails else 'FAILED'} — {len(fails)} failure(s)")
    return 0 if not fails else 1


if __name__ == "__main__":
    if "--commit" in sys.argv:
        commit()
    else:
        sys.exit(verify())
