"""Competency Restoration Observatory — shared gate primitives (RAW PROVENANCE, RE-EXECUTION,
HARMONIZED PANEL invariants).

Coherence-review fix: this logic used to be hand-duplicated, nearly verbatim, inside both
src/verify.py and release/src/verify.py — ~150 lines that could silently drift apart if a core
fix landed in one tree and was never re-ported to the other (this exact near-miss already
happened once this project: M-8, the offline-default fix). Factored into this small, generic
module so there is exactly one place to fix a bug in the gate's own logic.

This file is DUPLICATED (not imported cross-tree) between src/ and release/src/, exactly like
_util.py already is — release must stay a self-contained, deposit-able bundle with no dependency
on the dev tree's directory layout. Keep this specific file (_gate_core.py) byte-identical; `diff`
it after any edit.

_util.py and wa_trueblood.py are kept in sync in SUBSTANCE, not byte-for-byte -- their EXECUTABLE
code must match, checked the same way, but their comments legitimately diverge where release
correctly omits commentary about states it doesn't ship (CO/CA date-format notes have no reason to
exist in a tree that ships neither state). Round-2 redesign-review finding: this docstring
previously claimed "byte-identical" for all three files without that caveat -- literally false for
the other two, caught by a reviewer's plain `diff`. Verify by diffing the CODE, not the whole file.

What stays OUT of this file, deliberately: the `_builders()` dict (which parquets exist — differs
per tree), any gate steps beyond 1-3 (WA reconcile / its_analysis / phase4_analysis / dashboard
are dev-tree only), and any state-specific invariant check (e.g. dev's CO C1 guard). Those are
genuine per-tree differences, not accidental duplication, and belong in each tree's own verify.py.

Phase-2 hardening addition (2026-07-30): `payload_hash()` / `stamp_and_hash()` / `check_stamped_
file()` below are a SEPARATE, generic concern from steps 1-3 above (they don't touch raw
provenance, re-execution, or panel invariants) — a small shared primitive, same spirit as
`dfhash()` already in this file, not a "gate step" in the sense the paragraph above excludes.
They exist so `paper/its_analysis.py` and `paper/phase4_analysis.py` (dev-tree only; release ships
neither) can embed the same kind of tamper-evident `_meta` provenance block `paper/canonical.py`
already writes into `canonical.json`, without hand-rolling the hash recipe twice — once in each
script. Unused by release/src/verify.py today (release ships no its_analysis.py/phase4_analysis.py
to call them), but kept here rather than in src/ only so this file stays the single generic-
primitives module its own docstring already claims it is, and so it stays byte-identical between
the two trees as this docstring's own next paragraph requires.
"""
from __future__ import annotations
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

# Single source of truth for the pinned environment: parse requirements.txt at import time
# instead of hand-duplicating package versions in this dict. The old hardcoded dict listed only
# pandas/pyarrow/pdfplumber and never checked numpy/statsmodels/matplotlib (which
# paper/its_analysis.py and paper/phase4_analysis.py need for gate steps 7-8 -- renumbered from
# 5-6 when Phase-2 hardening, 2026-07-30, inserted two new steps 5-6 ahead of them, the fast
# its_results.json/phase4_results.json self-consistency --check pair), nor the running
# Python interpreter version -- both this dict and requirements.txt's trailing `# Python x.y.z`
# comment could silently drift apart since nothing tied them together.
#
# Candidate order matters: the dev tree's paper/supplement/requirements.txt lists BOTH the
# data-side pins (pandas/pyarrow/pdfplumber) and the analysis-side pins (numpy/statsmodels/
# matplotlib) in one file; release/ ships no paper/supplement/ at all (it runs no analysis), so
# it falls through to its own tree-local requirements.txt, which lists only the data-side pins it
# actually needs. Same code, byte-identical between src/ and release/src/, different result per
# tree because the files present on disk differ -- see this file's own module docstring.
_FALLBACK_PINNED_ENV = {"pandas": "2.3.3", "pyarrow": "24.0.0", "pdfplumber": "0.11.10"}
_FALLBACK_PINNED_PYTHON = "3.13.5"


def _find_requirements() -> Path | None:
    root = Path(__file__).resolve().parent.parent
    for candidate in (root / "paper" / "supplement" / "requirements.txt", root / "requirements.txt"):
        if candidate.exists():
            return candidate
    return None


def _load_pinned_env() -> tuple[dict[str, str], str | None]:
    """Fall back sensibly if requirements.txt can't be found (e.g. an unusual deployment that
    ships neither file): last-known-good minimal pins, rather than refusing to import."""
    req = _find_requirements()
    if req is None:
        return dict(_FALLBACK_PINNED_ENV), _FALLBACK_PINNED_PYTHON
    pkgs: dict[str, str] = {}
    py = None
    for line in req.read_text().splitlines():
        m = re.match(r"^(\w+)==([\d.]+)", line)
        if m:
            pkgs[m.group(1)] = m.group(2)
            continue
        m = re.match(r"^#\s*Python\s+([\d.]+)", line)
        if m:
            py = m.group(1)
    return (pkgs or dict(_FALLBACK_PINNED_ENV)), (py or _FALLBACK_PINNED_PYTHON)


PINNED_ENV, PINNED_PYTHON = _load_pinned_env()


def env_note() -> None:
    import importlib
    cur = {}
    for m in PINNED_ENV:
        try:
            cur[m] = importlib.import_module(m).__version__
        except Exception:
            cur[m] = "absent"
    py_cur = ".".join(str(x) for x in sys.version_info[:3])
    mismatch = any(cur[m] != v for m, v in PINNED_ENV.items())
    py_mismatch = PINNED_PYTHON is not None and py_cur != PINNED_PYTHON
    if mismatch or py_mismatch:
        pinned_desc = ", ".join(f"{m}=={v}" for m, v in PINNED_ENV.items())
        cur_desc = ", ".join(f"{m}=={cur[m]}" for m in PINNED_ENV)
        if PINNED_PYTHON is not None:
            pinned_desc += f", Python {PINNED_PYTHON}"
            cur_desc += f", Python {py_cur}"
        print("NOTE: byte-identical re-execution is validated on the pinned versions in")
        print("      requirements.txt (" + pinned_desc + ").")
        print("      Running: " + cur_desc + ".")
        print("      A hash mismatch below on a different version may reflect PDF-parsing")
        print("      drift in the library, not a data error — re-run in the pinned env.\n")


def dfhash(df: pd.DataFrame) -> str:
    # Deterministic, library-version-robust content hash. Order rows by their
    # identifier (non-float) columns so that a difference in one measured value
    # cannot reorder the whole frame and manufacture phantom row-diffs; pin the
    # float text format so the digest is stable across pandas/pyarrow versions.
    d = df.reindex(sorted(df.columns), axis=1)
    id_cols = [c for c in d.columns if d[c].dtype.kind != "f"] or list(d.columns)
    d = d.sort_values(id_cols, kind="mergesort").reset_index(drop=True)
    return hashlib.sha256(d.to_csv(index=False, float_format="%.10g").encode("utf-8")).hexdigest()[:16]


def raw_shas(raw_root: Path) -> dict:
    out = {}
    for p in sorted(raw_root.rglob("*.pdf")) + sorted(raw_root.rglob("*.csv")) + sorted(raw_root.rglob("*.xlsx")):
        out[str(p.relative_to(raw_root))] = hashlib.sha256(p.read_bytes()).hexdigest()[:16]
    return out


def commit(manifest_path: Path, raw_root: Path, derived_root: Path, builders: dict, harmonize_build) -> None:
    man = {"raw_sha": raw_shas(raw_root), "derived_hash": {}, "derived_rows": {}}
    for name in builders:
        df = pd.read_parquet(derived_root / f"{name}.parquet")
        man["derived_hash"][name] = dfhash(df)
        man["derived_rows"][name] = len(df)
    # Hash the cross-state panel AS WRITTEN, not the in-memory build — the file that actually
    # ships is what must be pinned (a parquet round-trip normalises some dtypes, so the in-memory
    # frame and the file legitimately hash differently).
    harmonize_build().to_parquet(derived_root / "panel_cross_state.parquet", index=False)
    man["panel_hash"] = dfhash(pd.read_parquet(derived_root / "panel_cross_state.parquet"))
    manifest_path.write_text(json.dumps(man, indent=2))
    print(f"committed manifest: {manifest_path}  ({len(man['raw_sha'])} raw inputs, {len(man['derived_hash'])} derived + panel)")


def verify_provenance_and_reexecution(man: dict, raw_root: Path, derived_root: Path, builders: dict, chk) -> None:
    """Steps 1+2: raw SHA provenance, and rebuild-from-raw == committed + on-disk integrity."""
    print("=== 1. RAW PROVENANCE (SHA-256 vs manifest) ===")
    now = raw_shas(raw_root)
    for k, v in man["raw_sha"].items():
        chk(now.get(k) == v, f"{k}: {'matches' if now.get(k) == v else 'DRIFT/MISSING'}")
    # symmetric: fail on UNTRACKED raw inputs too (a new file must not slip in unpinned)
    extra = sorted(set(now) - set(man["raw_sha"]))
    chk(not extra, "no untracked raw inputs" + (f" — {len(extra)} extra e.g. {extra[:3]}" if extra else ""))

    print("\n=== 2. RE-EXECUTION (rebuild from raw == committed) + ON-DISK integrity ===")
    # Symmetric manifest check: a derived series deleted from builders() must not silently stop
    # being tested while the gate still reports PASSED.
    chk(set(man["derived_hash"]) == set(builders),
        "manifest and builder set agree"
        + ("" if set(man["derived_hash"]) == set(builders) else
           f" — only-in-manifest {sorted(set(man['derived_hash']) - set(builders))}, "
           f"only-in-code {sorted(set(builders) - set(man['derived_hash']))}"))
    for name, build in builders.items():
        # TWO distinct assertions per series: the shipped file matches the manifest, AND the code
        # still reproduces it — hashing only the rebuild would never read the parquet that
        # actually ships, so a corrupted or stale on-disk file would pass cleanly.
        f = derived_root / f"{name}.parquet"
        chk(f.exists(), f"{name}: {f.name} present on disk")
        if f.exists():
            hd = dfhash(pd.read_parquet(f))
            chk(hd == man["derived_hash"][name],
                f"{name}: file on disk {'==' if hd == man['derived_hash'][name] else '!= (' + hd + ' vs ' + man['derived_hash'][name] + ')'} committed hash")
        try:
            df = build()
            h = dfhash(df)
            chk(h == man["derived_hash"][name],
                f"{name}: rebuilt {len(df)} rows, hash {'==' if h == man['derived_hash'][name] else '!= (' + h + ' vs ' + man['derived_hash'][name] + ')'} committed")
            # Independent-audit fix (2026-07-27): `man.get("derived_rows", {}).get(name, len(df))`
            # defaulted to the CURRENT row count when the manifest was missing this key for a
            # series — an assertion that cannot fail if the thing it's checking is absent. A
            # manifest missing `derived_rows` for a builder should fail loudly, not silently pass.
            committed_rows = man.get("derived_rows", {}).get(name)
            chk(committed_rows is not None and len(df) == committed_rows,
                f"{name}: row count {len(df)} == committed {committed_rows}"
                + (" (MISSING from manifest)" if committed_rows is None else ""))
        except Exception as e:
            chk(False, f"{name}: build raised {type(e).__name__}: {e}")


def verify_panel_invariants(man: dict, derived_root: Path, harmonize_build, chk) -> pd.DataFrame:
    """Step 3: harmonized panel invariants + content hash. Returns the rebuilt panel so a caller
    can layer additional, tree-specific invariant checks on top (e.g. dev's CO C1 guard)."""
    print("\n=== 3. HARMONIZED PANEL invariants + content hash ===")
    panel_file = derived_root / "panel_cross_state.parquet"
    chk(panel_file.exists(), f"{panel_file.name} present on disk")
    on_disk = pd.read_parquet(panel_file) if panel_file.exists() else pd.DataFrame()
    chk(dfhash(on_disk) == man.get("panel_hash"), "panel file on disk == committed hash")
    rebuilt = harmonize_build()                                 # no print/no write
    _tmp = derived_root / ".panel_roundtrip.tmp.parquet"
    rebuilt.to_parquet(_tmp, index=False)
    _rt = dfhash(pd.read_parquet(_tmp)); _tmp.unlink(missing_ok=True)
    chk(_rt == man.get("panel_hash"), "panel rebuilt from source == committed hash")
    panel = rebuilt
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
    return panel


# --- Provenance stamping for directly-written results files (Phase-2 hardening, 2026-07-30) ----
#
# paper/canonical.json (MERGED from per-stage fragments, validated against independent
# re-derivations) already gets a tamper-evident `_meta` block from paper/canonical.py's own
# main(). paper/its_results.json and paper/phase4_results.json are simpler: each is written
# directly, once, by its own script's `out` dict -- no merge, no cross-check re-derivation, just a
# dict that goes straight to disk. They had ZERO embedded provenance before this: their only
# protection was src/verify.py's isolated-subprocess re-execution (steps 7-8), real but only as
# good as someone remembering to run the full gate. The three functions below give them the same
# kind of `_meta` block canonical.json has, shared here (not duplicated into both analysis
# scripts) for the exact reason dfhash() above is shared rather than hand-copied per builder.

def payload_hash(payload: dict, *, default=None) -> str:
    """SHA-256 of a JSON payload, independent of dict insertion order -- the exact recipe
    paper/canonical.py's own payload_hash() uses (json.dumps(..., sort_keys=True,
    separators=(",", ":"))). Shared here so its_analysis.py's/phase4_analysis.py's own provenance
    stamping (stamp_and_hash()/check_stamped_file() below) doesn't hand-roll a second copy of this
    one-liner in each script -- the drifted-dfhash lesson (see this file's own module docstring
    history) is exactly the risk of letting two "obviously the same" copies of a hash recipe exist
    independently.

    `default` is passed straight through to json.dumps(): phase4_results.json's in-memory payload
    can carry numpy scalars that plain json.dumps() can't serialize on its own (the same reason
    phase4_analysis.py's final write already uses default=str) -- passing the SAME default here
    means the hash is computed over the same serialized representation the file on disk actually
    ships, not a stricter one that would raise where the real write does not."""
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":"), default=default).encode()
    ).hexdigest()


def stamp_and_hash(payload: dict, out_path: Path | None = None, *, default=None) -> dict:
    """Wrap a directly-written results dict (its_results.json / phase4_results.json -- NOT merged
    from fragments the way paper/canonical.json is) with the same _meta provenance shape
    canonical.py's own main() writes: a version counter, the payload hash, and a UTC generation
    timestamp. Returns {"_meta": {...}, **payload}, ready for json.dumps().

    version bumps only when the payload's hash actually changed relative to whatever is currently
    on disk at `out_path` (mirrors canonical.py's "bump only when the content changes" rule) -- if
    `out_path` doesn't exist yet, or exists but isn't parseable/stamped, this starts a fresh
    counter at 1 rather than failing the write over a version-counter nicety; the field exists for
    human legibility across runs, not as something check_stamped_file() below depends on.

    Unlike canonical.py's main(), this always rewrites the file (no "unchanged, skip the write"
    short-circuit) -- these two scripts are always run standalone and always intended to
    regenerate their own output wholesale from a fresh analysis, not merged incrementally from
    independent per-stage fragments the way canonical.json's merge() is."""
    digest = payload_hash(payload, default=default)
    version = 1
    if out_path is not None and out_path.exists():
        try:
            prev_meta = json.loads(out_path.read_text()).get("_meta", {})
            prev_version = prev_meta.get("version")
            if isinstance(prev_version, int):
                version = prev_version if prev_meta.get("hash") == digest else prev_version + 1
        except (json.JSONDecodeError, OSError):
            pass  # corrupt/unreadable prior file -- restart the counter rather than fail the write
    return {"_meta": {
        "version": version,
        "hash": digest,
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }, **payload}


def check_stamped_file(path: Path) -> int:
    """Fast, standalone self-consistency check for a stamp_and_hash()-written file: recompute the
    payload hash (every top-level key except the file's own "_meta") and compare it against the
    _meta.hash the file itself stores. Prints an OK/TAMPERED-style line and returns a process exit
    code (0 ok, 1 not) -- the same OK/TAMPERED contract paper/canonical.py --check already prints
    for canonical.json.

    This does NOT re-execute the script that produced `path` -- it only proves the file already on
    disk has not been hand-edited since it was legitimately written. src/verify.py's isolated-
    subprocess re-execution steps are the expensive, authoritative check underneath this one;
    treat a clean result here as "not hand-edited," never as "definitely correct" -- the same
    caveat paper/canonical.py's own module docstring carries for its own standalone --check."""
    if not path.exists():
        print(f"  \033[31mMISSING\033[0m — {path} does not exist")
        return 1
    try:
        doc = json.loads(path.read_text())
    except json.JSONDecodeError as e:
        print(f"  \033[31mINVALID JSON\033[0m — {path.name}: {e}")
        return 1
    meta = doc.get("_meta")
    if not isinstance(meta, dict) or "hash" not in meta:
        print(f"  \033[31mUNSTAMPED\033[0m — {path.name} has no _meta.hash "
              f"(was it ever written by stamp_and_hash()?)")
        return 1
    payload = {k: v for k, v in doc.items() if k != "_meta"}
    live = payload_hash(payload)
    if live != meta["hash"]:
        print(f"  \033[31mTAMPERED\033[0m — {path.name}: stored _meta.hash {meta['hash'][:12]} != "
              f"recomputed {live[:12]} (hand-edited since it was last legitimately written)")
        return 1
    print(f"  {path.name} current (v{meta.get('version')}, {live[:12]})")
    return 0
