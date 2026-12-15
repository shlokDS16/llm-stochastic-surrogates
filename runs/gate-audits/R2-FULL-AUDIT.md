VERDICT: PASS WITH CORRECTIONS (steps 1 to 5 and all r2.* numbers verified; 2 FAIL items: step 6 summary and step 7 bounds table were not produced; wording corrections in section 4)

# Audit of the R2 analysis against `research/relaunch/R2-ANALYSIS-PLAN.md` (2026-12-15, independent; nothing edited except this file)
Independent scripts: `$TEMP/aud.py`, `$TEMP/aud2.py` (own code, not r2_numbers.py), run with `.venv/Scripts/python.exe -I`.

## 1. Steps 1 to 5 ran as planned
- PASS frozen scripts unchanged. `git diff --stat bc3d927 -- analysis/acme analysis/pilot` is empty (working tree included); `git log bc3d927..c6eb680 -- analysis` shows only r2_* work under analysis/acme_v2. Last commits of gate_g3.py c46b5d3, yardsticks.py c46b5d3, gate_g4.py 8174d16, gstudy.py 3fef16b, all before bc3d927.
- PASS integrity: `runs/acme-v2/L/outcomes/integrity.json` ok=true, 14 models, 4200 records, 16800 rows, failures {}; outcomes.log `ok true, failures []`. Each of the 14 model dirs holds 300 jsonl records (own `wc -l`). queue.log: all 14 `exit 0`, "all done" 22:20.
- PASS model list: 14 dirs equal the 14 non-control entries of analysis/acme/models.yaml (NF4 control `qwen2.5-1.5b-instruct-nf4ctl` absent).
- PASS G3 at 0.9 (G3.json rule threshold 0.9, max_share 0.05, T=1); G4 three readings; routes via r2_routes.py; gstudy A1 on b2-cr (`routes/b2-cr-gstudy.log` "gstudy exit 0").
- NOTE the logs for G3/G4 hold only the result line, not the command; the G4 run settings are evidenced by G4.json (effects path acme-v2/L/outcomes/effects.csv; `exclusions: []` in G4-noexcl; same G4 pass lists in G4 and G4-sampledSE). The gstudy commands are printed in routes.log. Acceptable, but the command lines are not on disk for G3/G4.
- NOTE plan header says "written 12:55 IST" but bc3d927 commit time is 12:42 IST. The queue shows 5 models finished by then; the plan says only counts and one mass check were read. Cannot be verified further; mention in the paper's provenance note only if the 12:55 time is quoted.
- NOTE b2 (all items meeting the floor) was not run separately. Valid because no numeric item meets the floor (left: P2a 1, P2b 0, P2c 2, P2d 1, P4 0), and `routes/b2/inputs/effects.csv` and `exclude.csv` are byte-identical to b2-cr (diff). b2 = b2-cr.

## 2. Independent recomputation: all match
- G3: excluded 61 of 140 pairs (also recomputed from n_low/n_prompts > 0.05: 61, identical to the excluded column); models valid on >= 8 items = 3 (need 10); items with >= 10 valid models = 5 (need 8). Matches r2.g3.* (three, five, 61, 140).
- G4: main 4 pass / 10 fail; sampledSE 4 / 10; no-exclusion 3 / 11 (1568 cells; main 1008). Matches r2.g4.*.
- Rosters per type AF 11, NR 11, P1 9, P2a 1, P2b 0, P2c 2, P2d 1, P3 6, P4 0, QA 6; valid-mass-only 13 13 11 6 3 6 4 10 3 10; per-type counts recomputed from exclusions_per_type.csv agree. cr max 11, min 6. Match.
- 30 share-group values (grouping rule as given; analysis 4facet): AF M .347 O .230 W .019 T .112 MW .245 WO .036 res .010; NR .241 .210 -.028 .036 .381 .135 .025; P1 .435 .374 -.002 .034 -.008 .137 .030; P3 -.020 .248 -.007 .027 .309 .355 .089; QA .368 .409 -.007 .010 .030 .171 .019. All r2.M/O/W/T/MW/WO/res macros equal these at printed precision; M+O sums (.58 .45 .81 .23 .78) and cr min/max (T .01 to .11; M+O .23 to .81; W max abs .03) match. (P1 W is -0.002, printed 0.00; fine.)
- Column (b) from `runs/acme-gstudy/route-table/route_table.csv` (column (b), basis A1, analysis 4facet, items AF NR P1 P3 QA, same grouping): count |R2 - (b)| <= 0.06 over 30 pairs = 27; max difference 0.2104 (QA O). The three above 0.06: QA M -0.176, QA O +0.210, QA MW -0.065. Matches r2.cmp.k 30, within 27, max 0.21; `compare_b_r2.csv` has 35 rows (adds the res group), its 30-pair subset agrees.
- Yardsticks (c_p, model `__median__`): median set-up SD 0.66 0.35 0.40 0.29 0.66 (AF NR P1 P3 QA), all above c_p (about 0.19): 5 of 5; lower bound separated True for AF, P1, QA, False for NR, P3: 3 of 5. Match r2.ys.*.
- Unresolved mass: cr max 0.0187 (0.019), numeric max 0.278 (0.28), numeric median 0.0257 (0.026). Match.

## 3. Deviations from the plan
- PASS P2b: `analysis/acme_v2/r2_routes.py` turns the D0034 P2b rule off (`p2b_rule=False`; the frozen rosters.py line 28 applies it). R2 valid-mass-only P2b = 3 models, so it is judged by the valid-mass rule. Claim "P2b no longer excluded by the D0034 rule" is implemented and correct.
- NOTE reason for the numeric floor failure. Valid-mass alone leaves 6, 3, 6, 4, 3 models on P2a, P2b, P2c, P2d, P4, so each item would meet the 3-model floor on valid mass alone. The floor fails only through the combination: G4 per-type (numeric type: 3 of 9 evaluated models pass: olmo2-13b, olmo2-7b, phi4-mini) intersected with valid-mass exclusions (olmo2-13b loses P2b-d, olmo2-7b loses P2a/P2b, phi4 loses P2a/P2b/P2d). Say "valid-mass and G4 per-type exclusions together", never "valid mass" alone. The 3 passing numeric G4 models are judged on 8 to 16 cells each (thin).
- FAIL (step 6, accepted mass): `outcomes/validity.csv` has n_low_090, share_low_090, median and min valid mass and mean_unresolved per model and item, but no per-model-item mean valid mass table and no summary; only the three r2.unres.* macros derive from it. The plan's "mean valid mass" is not on disk as such. Descriptive only, cheap to add.
- FAIL (step 7, bounds): no output puts the pooled effect beside (delta_lo, delta_hi) per roster item, and no human-range-bound table for numeric items. Only the row-level delta_lo/delta_hi columns exist in effects.csv. D0043 and D0044 require this table before bounds are quoted. The paper must not quote any bound until it exists.
- PASS step 8 exists (compare_b_r2.csv) but is a long table of differences, not a side-by-side layout; layout is a writer task.
- NOTE additions not in the plan: M+O sum macros (r2.MplusO.*) and the res group. Harmless, but the M+O grouping is a post-hoc presentation choice; label it so.

## 4. Interpretation risks for the writer
1. QA shift (model 0.37 vs 0.54, order 0.41 vs 0.20; also MW 0.03 vs 0.09) cannot be attributed to the readout repair. The QA roster changed: Arm L (`runs/acme-L/exclusions_per_type.csv`) left 5 models (mistral-7b, olmo2-1b-instruct, qwen0.5b, qwen14b, qwen7b); R2 leaves 6 (same 5 plus granite-3.3-2b). Readout and roster change together. The model-share interval is wide (QA M 0.37, bootstrap 0.19 to 0.49, 6 models), so (b)'s 0.54 sits just outside it, while order O+MO has no interval in the macros. Other roster changes: AF and NR lose granite-2b (12 to 11), P1 swaps granite-2b for olmo2-1b-instruct (9 vs 9), P3 gains granite-2b (5 to 6). A clean attribution needs R2 recomputed on the Arm L roster; this was not done, so say "differs, with a different roster" and stop there. 27 of 30 within 0.06 is agreement of point estimates; those within 0.06 also span different rosters for AF, NR, P1, P3.
2. 0.06 is the ERRATA E7a "not interpreted" threshold (r2_numbers.py line 27), not a statistical equivalence margin; do not say "equivalent" or "replicates".
3. "G4 still fails although both readouts target the same quantity": defensible as a description of design (EXPLORATORY section 2 line 19: Arm L and Arm S target the same quantity) but unfair as a causal statement. G4 compares noisy Arm S effects (n 50 per condition) with Arm L, uses per-model slope and z_sd rules, and its pass counts move with the exclusion rule (4 pass main; 3 pass, with a different set including qwen2.5-0.5b, when nothing is excluded). Failures are mostly slope on rating (7 of 11 pass slope) and z_sd on binary (12 of 14), so sampling noise in S, not only readout mismatch, can drive them. Suggested wording: "G4 is still not met (4 of 14 models) under every reading."
4. Negative shares (P3 M -0.02, several W) are untruncated component estimates; describe as "indistinguishable from zero", not as negative variance.
5. G3 fails again (3 models valid on >= 8 items; 5 items with >= 10 valid models), so per plan the case study stays descriptive; the numeric items cannot be decomposed (floor).
6. The decomposed set is five choice and rating items on 6 to 11 models; the yardstick result (all five above c_p, only three separated by lower bound) must not be pooled with numeric items.

## Summary
FAIL items: 2 (step 6 mean-valid-mass summary missing; step 7 pooled effect beside bounds missing). All numbers in `% BEGIN r2 ... % END r2` reproduced independently. Most important correction: do not attribute the QA shift to the readout repair (roster changed from 5 to 6 models); and produce or have waived the step 6 and 7 outputs before the gate is ticked.

## Lead's disposition (2026-12-15)
- FAIL 1 and 2 closed: steps 6 and 7 now have outputs, `analysis/acme_v2/r2_accepted_bounds.py` -> runs/acme-v2/L/accepted_mass.csv,
  accepted_mass_by_item.csv, bounds.csv. The text quotes only the median bound widths (r2.bw.bin.max, r2.bw.rat.max).
- QA: the text describes the QA difference beside the roster change and no longer credits it to the repair (07 5.5, 11, s-case).
- G4: text now says G4 "is not met under any reading, also with both defects removed"; the source is "not identified".
- b2 not run separately: inputs byte-identical to b2-cr (noted).
