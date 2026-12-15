"""R2 rosters and column (b) decomposition inputs (CRP-S14; plan steps 4 and 5, input side; exploratory, CPU only).

    .venv/Scripts/python.exe -I analysis/acme_v2/r2_routes.py [--outcomes-dir runs/acme-v2/L/outcomes]
        [--g4-dir runs/acme-v2/L/G4] [--out runs/acme-v2/L/routes]

Reads <outcomes-dir>/{valid_mass.csv,effects.csv} (gate_g3.py and r2_outcomes.py outputs) and <g4-dir>/by_model_type.csv (gate_g4.py).
Writes <out>/rosters.csv, <out>/exclusions_{per_model,per_type}.csv, and for each column <out>/<col>/inputs/{effects.csv,
exclude.csv,roster.json} with col in b2 (every item meeting the floor) and b2-cr (AF, NR, P1, P3, QA only). It does not run
gstudy.py; it prints the frozen commands (the README of runs/acme-gstudy/A1-route-b-pertype, estimator A1, B and seed defaults).

Copied logic (frozen files untouched):
- build_rosters: analysis/acme/rosters.py lines 19-36 (TYPE map line 15; readings validmass_only, per_model, per_type). Differences:
  paths are parameters, and the D0034 rule "P2b is invalid for every model" (rosters.py line 28, `or r.item == "P2b"`) is off unless
  p2b_rule=True, a flag used only by the equivalence test. The plan (step 4) drops it: it described Defect 2, repaired in R2.
- column_inputs: analysis/acme/route_inputs.py lines 21-34 (MIN_MODELS = 3, line 18; decomposability floor).
"""
from __future__ import annotations

import argparse
import json
import shlex
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
TYPE = {"P1": "binary", "AF": "binary", "NR": "binary", "P3": "rating", "QA": "rating",
        **{k: "numeric" for k in ("P2a", "P2b", "P2c", "P2d", "P4")}}
MIN_MODELS = 3
CR_ITEMS = ("AF", "NR", "P1", "P3", "QA")
COLUMNS = {"b2": None, "b2-cr": CR_ITEMS}
SCALE = "runs/acme-gstudy/A1/inputs/scale.csv"
SE = "runs/acme-gstudy/A1/inputs/se.csv"


def build_rosters(vm: pd.DataFrame, b: pd.DataFrame, p2b_rule: bool = False):
    """Return (counts DataFrame, {'per_model': DataFrame, 'per_type': DataFrame}); logic of rosters.py main()."""
    fail_m = set(b.loc[~b.passes, "model"])
    fail_mt = set(zip(b.loc[~b.passes, "model"], b.loc[~b.passes, "type"]))
    counts, excl = [], {"per_model": [], "per_type": []}
    for r in vm.itertuples(index=False):
        base = bool(r.excluded)
        for name, bad in (("per_model", r.model in fail_m), ("per_type", (r.model, TYPE[r.item]) in fail_mt)):
            if base or bad or (p2b_rule and r.item == "P2b"):
                excl[name].append(dict(model=r.model, item=r.item))
    for it in sorted(vm.item.unique()):
        keep = vm[(vm.item == it) & (~vm.excluded)].model
        row = dict(item=it, validmass_only=len(keep))
        for name in excl:
            ex = {(e["model"], e["item"]) for e in excl[name]}
            row[name] = sum((m, it) not in ex for m in vm.model.unique())
        counts.append(row)
    cols = {n: pd.DataFrame(rows, columns=["model", "item"]) for n, rows in excl.items()}
    return pd.DataFrame(counts), cols


def read_effects(path) -> pd.DataFrame:
    return pd.read_csv(path, dtype={"W": str, "O": str, "model": str, "item": str, "variant": str})


def column_inputs(eff: pd.DataFrame, ex: pd.DataFrame, items=None, min_models: int = MIN_MODELS):
    """Return (effects restricted, n_left per item, kept items); logic of route_inputs.py main()."""
    models = sorted(eff["model"].unique())
    excl = set(zip(ex["model"], ex["item"]))
    n_left = {it: sum((m, it) not in excl for m in models) for it in sorted(eff["item"].unique())}
    keep = [it for it, n in n_left.items() if n >= min_models and (items is None or it in items)]
    return eff[eff["item"].isin(keep)], n_left, keep


def write_column(out: Path, col: str, eff, ex, source_exclusions: str, items=None) -> dict:
    sub, n_left, keep = column_inputs(eff, ex, items)
    d = out / col / "inputs"
    d.mkdir(parents=True, exist_ok=True)
    sub.to_csv(d / "effects.csv", index=False)
    ex.to_csv(d / "exclude.csv", index=False)
    info = dict(source_exclusions=source_exclusions, models_left=n_left, decomposed=keep,
                not_decomposed={k: v for k, v in n_left.items() if k not in keep}, min_models=MIN_MODELS)
    if items is not None:
        info["item_set"] = list(items)
    (d / "roster.json").write_text(json.dumps(info, indent=1))
    return info


def gstudy_command(col_dir: str) -> str:
    """The frozen gstudy.py line (A1; B = 2000 and seed 20261106 are the script defaults)."""
    parts = [".venv/Scripts/python.exe", "-I", "analysis/acme/gstudy.py",
             "--effects", f"{col_dir}/inputs/effects.csv", "--scale", SCALE, "--single-site-se", SE,
             "--out", f"{col_dir}/gstudy", "--estimator", "A1", "--exclude", f"{col_dir}/inputs/exclude.csv"]
    return " ".join(shlex.quote(p) for p in parts)


def run(outcomes_dir: Path, g4_dir: Path, out: Path, p2b_rule: bool = False) -> dict:
    vm = pd.read_csv(outcomes_dir / "valid_mass.csv")
    b = pd.read_csv(g4_dir / "by_model_type.csv")
    counts, excl = build_rosters(vm, b, p2b_rule)
    out.mkdir(parents=True, exist_ok=True)
    counts.to_csv(out / "rosters.csv", index=False)
    for name, df in excl.items():
        df.to_csv(out / f"exclusions_{name}.csv", index=False)
    eff = read_effects(outcomes_dir / "effects.csv")
    ex = pd.read_csv(out / "exclusions_per_type.csv", dtype=str)
    try:
        src = str(out.resolve().relative_to(ROOT)).replace("\\", "/") + "/exclusions_per_type.csv"
    except ValueError:
        src = str(out / "exclusions_per_type.csv")
    infos = {col: write_column(out, col, eff, ex, src, items) for col, items in COLUMNS.items()}
    return dict(counts=counts, infos=infos)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--outcomes-dir", default="runs/acme-v2/L/outcomes")
    ap.add_argument("--g4-dir", default="runs/acme-v2/L/G4")
    ap.add_argument("--out", default="runs/acme-v2/L/routes")
    a = ap.parse_args()
    res = run(Path(a.outcomes_dir), Path(a.g4_dir), Path(a.out))
    print(res["counts"].set_index("item").T.to_string())
    for col, info in res["infos"].items():
        print(col, "decomposed:", info["decomposed"], "| left:", info["models_left"])
    print("\nFrozen gstudy commands (not run):")
    for col in COLUMNS:
        print(gstudy_command(f"{a.out.rstrip('/')}/{col}"))


if __name__ == "__main__":
    main()
