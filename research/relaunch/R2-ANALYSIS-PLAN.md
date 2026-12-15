# Analysis plan for the repaired readout R2 (CRP-S14, written 2026-12-15 12:55 IST)

Written while the W0-W9 run is in progress. No R2 outcome has been computed or read from `runs/acme-v2/L` before this file was
committed (the only reads were record counts and the mass-deviation check of `qwen2.5-0.5b-instruct`, which reports no outcome).
Status: exploratory, post-outcome with respect to the frozen Arm L results (EXPLORATORY-acme-v2.md section 1). Every rule below
reuses a frozen script or a rule already on record; nothing is tuned to the R2 data. Deviations found later are dated amendments.

## Inputs
- Records: `runs/acme-v2/L/<model>/<item>.jsonl`, 14 models of `analysis/acme/models.yaml` (the NF4 control excluded), W0-W9,
  variant main, decoys and P2 baselines off (run_r2.py defaults; 300 prompts per model).

## Steps (in order; a step that fails stops the chain and is reported)
1. Outcomes: `r2_outcomes.py --runs runs/acme-v2/L --out runs/acme-v2/L/outcomes --numeric-range analysis/acme_v2/numeric_range.json
   --models <the 14>`. Integrity must pass (exit 0: every expected prompt present, mass deviation <= 1e-6). Failure: no number is used.
2. Valid-mass exclusions and gate G3: frozen `gate_g3.py --outcomes runs/acme-v2/L/outcomes/outcomes.csv --out runs/acme-v2/L/outcomes`
   (threshold 0.9 primary; sensitivity S1 at 0.5 from validity.csv). G3 criteria unchanged from PREREG-acme section 6.
3. Gate G4 (agreement with the sampled Arm S effects; R2 now targets the same quantity): frozen `gate_g4.py run --effects
   runs/acme-v2/L/outcomes/effects.csv --exclude runs/acme-v2/L/outcomes/exclusions.csv --out runs/acme-v2/L/G4`, plus the two
   recorded readings `--binary-se sampled` and `--no-exclude` (outputs G4-sampledSE, G4-noexcl). No reading is called primary in text
   beyond what the frozen rule says; all three are reported, as now.
4. Rosters: per-type and per-model exclusion lists by the rules of `analysis/acme/rosters.py` (D0034), applied to the R2 outputs by a
   path-parameterized copy `analysis/acme_v2/r2_routes.py` (frozen scripts unchanged). The P2b rule of D0034 (invalid for every model)
   is NOT carried over: it described Defect 2, which R2 repairs; P2b is judged by the valid-mass rule like every item.
5. Decomposition, column (b) recipe: items with at least 3 models left on the per-type roster (MIN_MODELS = 3, route_inputs.py);
   frozen `gstudy.py --estimator A1` (B = 2000, seed 20261106) with `runs/acme-gstudy/A1/inputs/scale.csv` and `se.csv`, all ten wordings,
   four temperatures. Two outputs: (b2) every item that meets the floor; (b2-cr) the choice and rating items AF, NR, P1, P3, QA only,
   the set the paper reports now (red-team REDTEAM-final MAJOR 1). Numeric items that meet the floor are reported apart, with their
   human-range bounds named as such (EXPLORATORY section 5), never pooled with the choice and rating items.
6. Accepted mass: per model and item, mean valid mass and share of prompts under 0.9 at T = 1 (validity.csv); unresolved mass per model
   on the numeric items (V4 observation). Descriptive.
7. Bounds: for each item on the roster, the pooled effect beside its worst-case bounds (delta_lo, delta_hi; human-range bounds for the
   numeric items), as D0043 and D0044 require.
8. Comparison with the published Arm L column (b): same table layout, side by side, without calling either primary.

## Reporting rules
- Every number enters the paper only through `\NUM` keys generated from these run directories, after a gate-auditor verdict on steps
  1 to 7 (proposer is never validator).
- Whatever G3 and G4 show is reported; if G3 fails again, the case study stays descriptive and says so.
- The frozen Arm L results stay on record and are described as superseded readout values, not deleted.
