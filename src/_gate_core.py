"""Functions used by verify.py."""
from __future__ import annotations
import hashlib
import json
import re
import sys
from pathlib import Path

import pandas as pd

_FALLBACK_PINNED_ENV = {"pandas": "2.3.3", "pyarrow": "24.0.0", "pdfplumber": "0.11.10"}
_FALLBACK_PINNED_PYTHON = "3.13.5"


def _find_requirements() -> Path | None:
    """Path of requirements.txt."""
    root = Path(__file__).resolve().parent.parent
    path = root / "requirements.txt"
    return path if path.exists() else None


def _load_pinned_env() -> tuple[dict[str, str], str | None]:
    """Package and Python versions named in requirements.txt."""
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
    """Print a note if the installed versions differ from requirements.txt."""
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
        print("NOTE: the rebuild was tested with the versions in")
        print("      requirements.txt (" + pinned_desc + ").")
        print("      Running: " + cur_desc + ".")
        print("      With other versions a difference below may come from the library that")
        print("      reads the PDFs, not from the data.\n")


def dfhash(df: pd.DataFrame) -> str:
    """Checksum of a table's content, independent of row and column order."""
    d = df.reindex(sorted(df.columns), axis=1)
    id_cols = [c for c in d.columns if d[c].dtype.kind != "f"] or list(d.columns)
    d = d.sort_values(id_cols, kind="mergesort").reset_index(drop=True)
    return hashlib.sha256(d.to_csv(index=False, float_format="%.10g").encode("utf-8")).hexdigest()[:16]


def raw_shas(raw_root: Path) -> dict:
    """First 16 characters of the SHA-256 checksum of every source file."""
    out = {}
    for p in sorted(raw_root.rglob("*.pdf")) + sorted(raw_root.rglob("*.csv")) + sorted(raw_root.rglob("*.xlsx")):
        out[str(p.relative_to(raw_root))] = hashlib.sha256(p.read_bytes()).hexdigest()[:16]
    return out


def commit(manifest_path: Path, raw_root: Path, derived_root: Path, builders: dict, harmonize_build) -> None:
    """Rebuild the shared table, then record checksums and row counts of the source files and tables."""
    man = {"raw_sha": raw_shas(raw_root), "derived_hash": {}, "derived_rows": {}}
    for name in builders:
        df = pd.read_parquet(derived_root / f"{name}.parquet")
        man["derived_hash"][name] = dfhash(df)
        man["derived_rows"][name] = len(df)
    harmonize_build().to_parquet(derived_root / "panel_cross_state.parquet", index=False)
    man["panel_hash"] = dfhash(pd.read_parquet(derived_root / "panel_cross_state.parquet"))
    manifest_path.write_text(json.dumps(man, indent=2))
    print(f"wrote {manifest_path}  ({len(man['raw_sha'])} raw inputs, {len(man['derived_hash'])} derived + panel)")


def verify_provenance_and_reexecution(man: dict, raw_root: Path, derived_root: Path, builders: dict, chk) -> None:
    """Compare source files with their checksums, rebuild each table and compare it too."""
    print("=== 1. SOURCE FILES (SHA-256 checksums) ===")
    now = raw_shas(raw_root)
    for k, v in man["raw_sha"].items():
        chk(now.get(k) == v, f"{k}: {'matches' if now.get(k) == v else 'DIFFERENT OR MISSING'}")
    extra = sorted(set(now) - set(man["raw_sha"]))
    chk(not extra, "no unlisted source files" + (f" — {len(extra)} extra e.g. {extra[:3]}" if extra else ""))

    print("\n=== 2. TABLES (saved file and rebuild from the source files) ===")
    chk(set(man["derived_hash"]) == set(builders),
        "list of tables agrees"
        + ("" if set(man["derived_hash"]) == set(builders) else
           f" — only recorded {sorted(set(man['derived_hash']) - set(builders))}, "
           f"only in the code {sorted(set(builders) - set(man['derived_hash']))}"))
    for name, build in builders.items():
        f = derived_root / f"{name}.parquet"
        chk(f.exists(), f"{name}: {f.name} present on disk")
        if f.exists():
            hd = dfhash(pd.read_parquet(f))
            chk(hd == man["derived_hash"][name],
                f"{name}: file on disk {'==' if hd == man['derived_hash'][name] else '!= (' + hd + ' vs ' + man['derived_hash'][name] + ')'} recorded checksum")
        try:
            df = build()
            h = dfhash(df)
            chk(h == man["derived_hash"][name],
                f"{name}: rebuilt {len(df)} rows, checksum {'==' if h == man['derived_hash'][name] else '!= (' + h + ' vs ' + man['derived_hash'][name] + ')'} recorded")
            recorded_rows = man.get("derived_rows", {}).get(name)
            chk(recorded_rows is not None and len(df) == recorded_rows,
                f"{name}: row count {len(df)} == recorded {recorded_rows}"
                + (" (not recorded)" if recorded_rows is None else ""))
        except Exception as e:
            chk(False, f"{name}: build raised {type(e).__name__}: {e}")


def verify_panel_invariants(man: dict, derived_root: Path, harmonize_build, chk) -> pd.DataFrame:
    """Check the shared table's content and labels."""
    print("\n=== 3. SHARED TABLE (Washington and Oregon) ===")
    panel_file = derived_root / "panel_cross_state.parquet"
    chk(panel_file.exists(), f"{panel_file.name} present on disk")
    on_disk = pd.read_parquet(panel_file) if panel_file.exists() else pd.DataFrame()
    chk(dfhash(on_disk) == man.get("panel_hash"), "saved table == recorded checksum")
    rebuilt = harmonize_build()
    _tmp = derived_root / ".panel_roundtrip.tmp.parquet"
    rebuilt.to_parquet(_tmp, index=False)
    _rt = dfhash(pd.read_parquet(_tmp)); _tmp.unlink(missing_ok=True)
    chk(_rt == man.get("panel_hash"), "rebuilt table == recorded checksum")
    panel = rebuilt
    pat = re.compile(r'^\d{4}-\d{2}$')
    chk(panel["period"].dropna().map(lambda p: bool(pat.match(str(p)))).all(), "all periods are YYYY-MM")
    chk(panel["wait_basis"].notna().all(), "wait_basis present in all rows")
    chk(panel.groupby("state")["has_decree"].nunique().eq(1).all(), "has_decree consistent within state")
    chk("wait_stat" in panel.columns and panel.loc[panel.wait_days.notna(), "wait_stat"].notna().all(),
        "every wait_days has a wait_stat (median or mean)")
    chk(panel.loc[panel.state == "WA", "wait_stat"].dropna().eq("median").all(), "Washington wait_stat is median")
    chk("is_aggregate" in panel.columns, "is_aggregate present")
    wa = panel[panel.state == "WA"]
    chk(wa[wa.unit.str.startswith("TOTAL")]["is_aggregate"].all()
        and not wa[~wa.unit.str.startswith("TOTAL")]["is_aggregate"].any(),
        "is_aggregate marks Washington's TOTAL rows only")
    return panel
