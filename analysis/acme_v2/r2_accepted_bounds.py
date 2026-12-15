"""Steps 6 and 7 of research/relaunch/R2-ANALYSIS-PLAN.md (CRP-S14, exploratory, descriptive; CPU only).

Step 6, accepted mass: per model and item at T = 1, variant main, from runs/acme-v2/L/outcomes/validity.csv (written by r2_outcomes.py):
  median valid mass, share of prompts under 0.9, mean unresolved, mean rejected, mean out-of-domain; plus the per-item summary over models.
Step 7, bounds: per item, on the per-type roster of runs/acme-v2/L/routes/exclusions_per_type.csv, at T = 1, variant main, the mean
  effect over retained cells beside the mean worst-case bounds (delta_lo, delta_hi) from runs/acme-v2/L/outcomes/effects.csv. Binary and
  rating items carry true worst-case bounds; numeric items carry bounds over the human answer range (EXPLORATORY-acme-v2.md section 5),
  named as such in the 'bound_kind' column. Items with no retained model get an empty row.
Writes runs/acme-v2/L/accepted_mass.csv, accepted_mass_by_item.csv and bounds.csv.

    .venv/Scripts/python.exe -I analysis/acme_v2/r2_accepted_bounds.py
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
L = ROOT / "runs/acme-v2/L"
NUMERIC = {"P2a", "P2b", "P2c", "P2d", "P4"}


def main():
    v = pd.read_csv(L / "outcomes/validity.csv")
    cols = ["model", "item", "n_prompts", "median_valid", "share_low_090", "mean_unresolved", "mean_rejected", "mean_out_domain", "flag_090"]
    v[cols].to_csv(L / "accepted_mass.csv", index=False)
    by_item = v.groupby("item").agg(models=("model", "count"), median_valid_median=("median_valid", "median"),
                                    median_valid_min=("median_valid", "min"), mean_unresolved_max=("mean_unresolved", "max"),
                                    pairs_flagged_090=("flag_090", "sum")).reset_index()
    by_item.to_csv(L / "accepted_mass_by_item.csv", index=False)

    e = pd.read_csv(L / "outcomes/effects.csv", dtype={"W": str, "O": str})
    e = e[(e["variant"] == "main") & (e["T"].astype(float) == 1.0)]
    ex = pd.read_csv(L / "routes/exclusions_per_type.csv", dtype=str)
    excl = set(zip(ex["model"], ex["item"]))
    e = e[[(m, i) not in excl for m, i in zip(e["model"], e["item"])]]
    rows = []
    for it in sorted(v["item"].unique()):
        d = e[e["item"] == it]
        kind = "human answer range" if it in NUMERIC else "worst case"
        if d.empty:
            rows.append(dict(item=it, models=0, cells=0, bound_kind=kind))
            continue
        rows.append(dict(item=it, models=d["model"].nunique(), cells=len(d), bound_kind=kind, effect_mean=d["delta"].mean(),
                         bound_lo_mean=d["delta_lo"].mean(), bound_hi_mean=d["delta_hi"].mean(),
                         bound_width_median=(d["delta_hi"] - d["delta_lo"]).median()))
    pd.DataFrame(rows).to_csv(L / "bounds.csv", index=False)
    print(by_item.to_string(index=False))
    print(pd.DataFrame(rows).to_string(index=False))


if __name__ == "__main__":
    main()
