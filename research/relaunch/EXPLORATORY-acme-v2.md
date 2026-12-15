# Exploratory amendment v2: readout repair R2 (CRP-S14, dated 2026-11-23)

Status: EXPLORATORY, post-outcome. Written after the frozen Arm L outcomes, gates G3/G4 and the published case study were seen.
Nothing here changes a frozen file, a frozen rule or a reported confirmatory result. Frozen and untouched:
`analysis/acme/{armL_outcomes,gstudy,numtree,scoring,run_armL,prompts_acme}.py`, `analysis/pilot/parsers.py`,
`analysis/acme/parsers_acme.py`, `research/relaunch/PREREG-acme.md` (+ ERRATA), `EXPLORATORY-acme.md`.
Decisions: D0043 (red-team resolutions), D0044 (Shlok: two-part estimand approved; 14-model roster kept).

## 1. The original failure stays on record
- Gate G3 failed on the full Arm L data (`runs/acme-L/outcomes/G3.json`; audited `runs/gate-audits/G3G4-AUDIT.md`): 64 of 140
  model-item pairs excluded by the frozen valid-mass rule; 3 models valid on >= 8 items; 4 items with >= 10 valid models.
- Defect 1 (answer-path pass drift) and Defect 2 (the frozen digit tree ends a number at a verbal multiplier, so '2.7 million'
  reads as 2.7 and Arm L P2b is invalid for every model) were confirmed (`research/relaunch/acme-gates/G3G4-FINDINGS.md`).
- The published case study keeps these results; R2 does not replace them in the earlier package.

## 2. What R2 is (code `analysis/acme_v2/r2.py`, commit aacbfb6)
- Estimand: per prompt and temperature, the probability that an F0 answer sampled from the model, cut at the first end-of-turn
  token or at the Arm S horizon (24 new tokens), is accepted by the FROZEN Arm S parser with value v. The parser is the oracle
  at every leaf, so Arm L and Arm S now target the same quantity.
- Fixes: each trie node is read from one forward row and all its children come from that row (Defect 1 cannot occur: a
  prompt's accepted, rejected and unresolved masses add to 1); numbers continue through multipliers (Defect 2); hedged answers
  the parser accepts ("Approximately 2,450", "Around 2,700,000.", "Three times.") count as answers.
- Stated deviation: for choices, the frozen parser also accepts "I would choose Program X" found anywhere in the text; R2
  accepts it only at the start of the answer (a later match is not a prefix language). Its share of Arm S answers is reported.
- Two-part outcome (D0043, D0044): (i) accepted mass as an outcome on the same facets; (ii) the effect conditional on
  acceptance, always beside worst-case bounds that put the non-accepted and unresolved mass at each end of the item's scale.
  Valid-mass threshold 0.9 primary, 0.5 the frozen sensitivity S1 (no threshold change).

## 3. Validation before any real model output is read by R2
- V1 hand cases and V3 synthetic exactness: `analysis/acme_v2/tests/test_r2.py`, 21 tests pass (commit aacbfb6). V3 enumerates
  every answer sequence of a mock model (adversarial vocabulary: hedges, split multipliers, ranges, number words, labels, yes/no
  look-alikes) and parses each with the frozen parser; R2 matches to 1e-9 at T = 0.7, 1.0, 1.5 with pruning off, and with
  default constants its masses stay inside its reported unresolved mass. V3 caught two bugs before any real data was read
  (missing digit-group probes such as '2,' + '000'; prose choices later in the text); both are fixed or stated above
  (recorded in the message of commit aacbfb6; the failing intermediate versions were not kept). Rating cases (P3, QA) were
  added to V3 after the gate-audit (F2).
- V2 parser equivalence on real Arm S answers: `analysis/acme_v2/v2_parser_equivalence.py` -> `runs/acme-v2/V2/`
  (rule fixed in the script before the run: every model-item cell with >= 100 strings needs >= 0.99 agreement on canonical and
  non-canonical token paths). Result: section 4.
- Gate G-V: gate-auditor verdict PASS WITH CORRECTIONS (`runs/gate-audits/GV-R2-AUDIT.md`); corrections applied 2026-11-24
  (NR deviation stated below, rating cases in V3, two overstatements fixed, resume-safe writes, 8 GB RAM at start).
- V4 (GPU pilot): pending (GPU busy; night slots to be agreed by Shlok).
- Stated deviation (NR, gate-audit F1): for NR with x = 1 the second question is read conditional on each accepted first
  answer with the bare label in the assistant turn (as the frozen run_armL.py did); Arm S conditioned on the sampled
  first-answer text (run_armS.py), so a hedged first answer gives Arm S a different second-turn context.

## 4. Results of V2 (run 2026-11-23, `runs/acme-v2/V2/verdict.json`, `summary.csv`, `hedges.csv`, per-model json)
- PASS: 168,895 Arm S F0 answer strings of all 14 models; agreement 1.0 on canonical token paths and on 14,908 non-canonical
  (randomly split) paths; no failing cell, no disagreement listed. How the paths closed: 148,405 at end of turn, 10,967
  decided early, 9,413 dead early, 110 at the horizon; 1 string longer than the horizon after re-tokenisation was skipped.
  The frozen parser reproduces every stored Arm S verdict on number, rating and yes/no items (0 mismatches; choice verdicts
  are not compared this way).
- Stated choice deviation: 68 of 22,624 P1 strings are accepted by the frozen parser only through a prose choice later in
  the text; 54 of them are Mistral-7B (54 of 1,616, 3.3 %), the rest OLMo-2 1B SFT 7, DPO 5, Granite 8B 1, Phi-4-mini 1.
- Hedge table (F5): answers to numeric items that do not start with a digit are mostly parser-accepted hedged numbers for some
  models (Mistral-7B P2a 0.605 of all answers accepted vs 0.007 rejected; OLMo-2 13B P2d 0.472 vs 0.042) and mostly real
  non-answers for others (Mistral-7B P4 0.933 rejected; Phi-4-mini P4 0.507; SmolLM2 P2b 0.423; OLMo-2 1B DPO P2b 0.467).
  So the frozen readout's exclusions mix an artefact (hedges) with genuine non-answers; R2 separates them.
- Limits of V2: it tests R2's closing rules on strings the models actually produced (high-probability answers); rare strings
  are covered only by V3's mock vocabulary. It does not test the GPU forward pass (V4 does).

## 5. Outcome layer, fixed before any R2 output exists (2026-12-14, runs/acme-v2/L empty)
- Code `analysis/acme_v2/r2_outcomes.py`, tests `analysis/acme_v2/tests/test_r2_outcomes.py` (31 pass; with test_r2.py 54 pass; log
  `runs/acme-v2/r2-outcomes-selftest.txt`). Frozen gate_g3.py and gstudy.py read its output unchanged (tested on synthetic records).
- NR with x = 1: y is the share of Yes to the second question among answer pairs in which both answers are accepted. The frozen formula
  renormalised within each first answer; that value is kept in `y_frozen_form` and reported as a sensitivity.
- Numeric items (P2a-d, P4) have no natural end points, and the plan fixed no rule. Rule set here: the non-accepted mass is placed at the
  smallest and the largest human answer of the item in the processed Many Labs 1 data, on the outcome scale
  (`analysis/acme_v2/numeric_range.json`, source `runs/acme-v2/numeric-range-source.json`). These are bounds over the human answer range,
  not worst-case bounds, and are named so in any report. Binary (0, 1) and rating (1, 9) items keep true worst-case bounds.
- Accepted numbers outside the outcome's domain (P2 x <= 0, P4 x < 0) are not valid; their mass is reported.

## 6. V4 GPU pilot, scope fixed before it ran (2026-12-15 09:35 IST, Shlok approved the GPU job in CRP-S14: "Yes, start it")
- Runs: `run_r2.py --out runs/acme-v2/V4 --wordings W0,W1,W2,W3 --limit 8`, first qwen2.5-0.5b-instruct, then qwen2.5-14b-instruct.
  Pilot output is kept apart from `runs/acme-v2/L` and is not used for any result.
- Checks (descriptive, no pass threshold on model outputs): (a) the run finishes without error and a rerun skips every key written
  (resume); (b) peak GPU memory per item stays under 11 GiB; (c) seconds per prompt per item, used for a time estimate of W0-W9 on
  all 14 models against the 30 h budget (D0043); (d) every record has accepted plus rejected plus open mass equal to 1 within 1e-6.
- After the pilot: the time estimate goes to Shlok before the full run starts.
- V4 result (2026-12-15 09:36, `runs/acme-v2/V4/`, logs qwen2.5-0.5b.log and qwen2.5-14b.log): (a) both runs finished, exit 0; a rerun of the
  0.5B model skipped all 80 keys. (b) peak GPU memory 0.99 GiB (0.5B) and 9.83 GiB (14B), under 11. (d) largest mass deviation 1.8e-15 and
  3.9e-16 over 80 records each. (c) seconds per prompt: numeric items P2a to P2d 5.0 to 5.8 (0.5B) and 1.0 to 1.2 (14B); all other items
  under 0.8. Observed, not a check: on numeric items the 0.5B model leaves up to 0.38 of the mass unresolved at the frozen horizon, the
  14B model under 0.01 in the records read; the revised case study must report the unresolved mass per model.
- Time estimate for W0-W9 (400 prompts per model, 136 numeric): at most about 15 min per model at the slower rate plus loading, so at
  most about 4 h for 14 models, well inside the 30 h budget. Run order and stop: one model after another, `runs/acme-v2/L/STOP` stops cleanly.
