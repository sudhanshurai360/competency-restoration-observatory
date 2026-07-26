"""Competency Restoration Observatory — re-executing verify gate (RE-EXECUTE, do not re-read).

Two responsibilities:
  1. RAW PROVENANCE: every raw input PDF's SHA-256 must match the committed manifest (results/canonical.json).
     A swapped/re-downloaded source fails here.
  2. RE-EXECUTION: re-run every extractor build() from data/raw/ and assert the output is content-identical
     to the committed derived parquet (catches code/version drift + the R1 "committed code != committed
     artifact" hole). Plus harmonized-panel SCHEMA + PERIOD invariants (catches C2/C4/C5 regressions).

Usage:
  python verify.py            -> verify against results/canonical.json (fails on drift)
  python verify.py --commit   -> (re)generate results/canonical.json from current raw+derived state
"""
from __future__ import annotations
import sys, json, hashlib, re
from pathlib import Path
import pandas as pd
import config as C

MANIFEST = C.RESULTS / "canonical.json"

# The gate asserts *byte-identical* re-execution; that guarantee holds on the
# dependency versions this release was built with (requirements.txt). On other
# versions, PDF-table parsing can differ for a few early reports, so a hash
# mismatch there may reflect library drift, not a data error. Surface the running
# versions rather than silently pass or fail.
PINNED_ENV = {"pandas": "2.3.3", "pyarrow": "24.0.0", "pdfplumber": "0.11.10"}

def _env_note() -> None:
    import importlib
    cur = {}
    for m in PINNED_ENV:
        try:
            cur[m] = importlib.import_module(m).__version__
        except Exception:
            cur[m] = "absent"
    if any(cur[m] != v for m, v in PINNED_ENV.items()):
        print("NOTE: byte-identical re-execution is validated on the pinned versions in")
        print("      requirements.txt (" + ", ".join(f"{m}=={v}" for m, v in PINNED_ENV.items()) + ").")
        print("      Running: " + ", ".join(f"{m}=={cur[m]}" for m in PINNED_ENV) + ".")
        print("      A hash mismatch below on a different version may reflect PDF-parsing")
        print("      drift in the library, not a data error — re-run in the pinned env.\n")

# derived parquet -> how to rebuild it from raw (re-execution)
def _builders():
    import wa_trueblood, or_osh
    return {
        "wa_trueblood_panel": lambda: wa_trueblood.build_panel(wa_trueblood.canonical_months()),
        "or_osh":             lambda: or_osh.build(),
    }

def _dfhash(df: pd.DataFrame) -> str:
    # Deterministic, library-version-robust content hash. Order rows by their
    # identifier (non-float) columns so that a difference in one measured value
    # cannot reorder the whole frame and manufacture phantom row-diffs; pin the
    # float text format so the digest is stable across pandas/pyarrow versions.
    d = df.reindex(sorted(df.columns), axis=1)
    id_cols = [c for c in d.columns if d[c].dtype.kind != "f"] or list(d.columns)
    d = d.sort_values(id_cols, kind="mergesort").reset_index(drop=True)
    return hashlib.sha256(d.to_csv(index=False, float_format="%.10g").encode("utf-8")).hexdigest()[:16]

def _raw_shas() -> dict:
    out = {}
    for p in sorted((C.RAW).rglob("*.pdf")) + sorted((C.RAW).rglob("*.csv")) + sorted((C.RAW).rglob("*.xlsx")):
        out[str(p.relative_to(C.RAW))] = hashlib.sha256(p.read_bytes()).hexdigest()[:16]
    return out

def commit():
    import harmonize
    builders = _builders()
    man = {"raw_sha": _raw_shas(), "derived_hash": {}, "derived_rows": {}}
    for name in builders:
        df = pd.read_parquet(C.DERIVED / f"{name}.parquet")
        man["derived_hash"][name] = _dfhash(df)
        man["derived_rows"][name] = len(df)
    man["panel_hash"] = _dfhash(harmonize.build())   # content-hash the cross-state panel too
    MANIFEST.write_text(json.dumps(man, indent=2))
    print(f"committed manifest: {MANIFEST}  ({len(man['raw_sha'])} raw inputs, {len(man['derived_hash'])} derived + panel)")

def verify() -> int:
    if not MANIFEST.exists():
        print("NO canonical.json — run `python verify.py --commit` first"); return 1
    man = json.loads(MANIFEST.read_text())
    fails = []
    def chk(ok, msg):
        print(("  OK  " if ok else "  FAIL ") + msg); (fails.append(msg) if not ok else None)

    _env_note()
    print("=== 1. RAW PROVENANCE (SHA-256 vs manifest) ===")
    now = _raw_shas()
    for k, v in man["raw_sha"].items():
        chk(now.get(k) == v, f"{k}: {'matches' if now.get(k)==v else 'DRIFT/MISSING'}")
    # symmetric: fail on UNTRACKED raw inputs too (a new file must not slip in unpinned)
    extra = sorted(set(now) - set(man["raw_sha"]))
    chk(not extra, f"no untracked raw inputs" + (f" — {len(extra)} extra e.g. {extra[:3]}" if extra else ""))

    print("\n=== 2. RE-EXECUTION (rebuild from raw == committed) ===")
    builders = _builders()
    for name, build in builders.items():
        try:
            df = build()
            h = _dfhash(df)
            chk(h == man["derived_hash"][name],
                f"{name}: rebuilt {len(df)} rows, hash {'==' if h==man['derived_hash'][name] else '!= ('+h+' vs '+man['derived_hash'][name]+')'} committed")
        except Exception as e:
            chk(False, f"{name}: build raised {type(e).__name__}: {e}")

    print("\n=== 3. HARMONIZED PANEL invariants + content hash ===")
    import harmonize
    panel = harmonize.build()                                   # no print/no write
    chk(_dfhash(panel) == man.get("panel_hash"), "panel content hash == committed")
    pat = re.compile(r'^\d{4}-\d{2}$')
    chk(panel["period"].dropna().map(lambda p: bool(pat.match(str(p)))).all(), "all periods strict YYYY-MM (C2)")
    chk(panel["wait_basis"].notna().all(), "wait_basis non-null all rows")
    chk(panel.groupby("state")["has_decree"].nunique().eq(1).all(), "has_decree consistent within state")
    # C4 guard: wait_stat present + non-null wherever a wait_days value exists (no silent median/mean mix)
    chk("wait_stat" in panel.columns and panel.loc[panel.wait_days.notna(), "wait_stat"].notna().all(),
        "C4: every wait_days has a wait_stat (median/mean) label")
    chk(panel.loc[panel.state == "WA", "wait_stat"].dropna().eq("median").all(), "C4: WA wait_stat=median")
    # C5 guard: is_aggregate flag present + WA TOTAL flagged True, components False
    chk("is_aggregate" in panel.columns, "C5: is_aggregate column present")
    wa = panel[panel.state == "WA"]
    chk(wa[wa.unit.str.startswith("TOTAL")]["is_aggregate"].all()
        and not wa[~wa.unit.str.startswith("TOTAL")]["is_aggregate"].any(),
        "C5: WA TOTAL rows flagged is_aggregate, components not")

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
