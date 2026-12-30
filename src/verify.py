"""Checks the data: source checksums, a full rebuild from the source documents, the shared table, and hand-read values.

Usage: python verify.py            check everything against results/canonical.json
       python verify.py --commit   record new checksums"""
from __future__ import annotations
import sys, json
import config as C
import _gate_core as G

MANIFEST = C.RESULTS / "canonical.json"


def _builders():
    """The function that builds each table."""
    import wa_trueblood, wa_outliers, or_osh, co_special_master
    return {
        "wa_trueblood_panel": lambda: wa_trueblood.build_panel(wa_trueblood.canonical_months(), offline=True),
        "wa_outliers":        lambda: wa_outliers.build("outliers"),
        "wa_delay_reasons":   lambda: wa_outliers.build("delay"),
        "or_osh":             lambda: or_osh.build(),
        "co_special_master":  lambda: co_special_master.build(),
    }


def commit():
    """Record the current checksums."""
    import harmonize
    G.commit(MANIFEST, C.RAW, C.DERIVED, _builders(), harmonize.build)


def verify() -> int:
    """Run all checks; 0 if they pass."""
    if not MANIFEST.exists():
        print("results/canonical.json is missing; `python verify.py --commit` writes it"); return 1
    man = json.loads(MANIFEST.read_text())
    fails = []
    def chk(ok, msg):
        print(("  OK  " if ok else "  FAIL ") + msg); (fails.append(msg) if not ok else None)

    G.env_note()
    G.verify_provenance_and_reexecution(man, C.RAW, C.DERIVED, _builders(), chk)

    import harmonize
    G.verify_panel_invariants(man, C.DERIVED, harmonize.build, chk)

    print("\n=== 4. HAND-READ VALUES (checks.py) ===")
    try:
        import checks
        rc = checks.main()
        chk(rc == 0, "hand-read values agree")
    except Exception as e:
        chk(False, f"checks.py raised {type(e).__name__}: {e}")

    print(f"\n{'PASSED' if not fails else 'FAILED'} — {len(fails)} failure(s)")
    return 0 if not fails else 1


if __name__ == "__main__":
    if "--commit" in sys.argv:
        commit()
    else:
        sys.exit(verify())
