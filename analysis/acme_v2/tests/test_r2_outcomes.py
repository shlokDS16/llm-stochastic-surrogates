"""Tests for analysis/acme_v2/r2_outcomes.py (synthetic records only; no model, no GPU, no torch needed except the decoder test).

    .venv/Scripts/python.exe -m pytest -q analysis/acme_v2/tests/test_r2_outcomes.py

Hand-computed cases for every item type (the helper `ctree` builds a one-node compact tree whose masses at T = 1 are exactly the
given numbers), the decoder against r2.distribution on mock-model trees at four temperatures, worst-case bounds, accepted
non-positive numbers, a missing cell, and the frozen gate_g3.py and gstudy.py run unchanged on the synthetic output.
"""
import csv
import json
import math
import random
import subprocess
import sys
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parents[2]
sys.path.insert(0, str(TESTS))
sys.path.insert(0, str(TESTS.parent))
import r2  # noqa: E402
import r2_outcomes as RO  # noqa: E402
import run_r2  # noqa: E402  (compact(); no torch at import)

REJ = object()
TEMPS = (0.3, 0.7, 1.0, 1.5)


def ctree(children, rest=0.0):
    """Compact one-node tree: children [(value or REJ, prob)], unexpanded mass `rest`; masses add to 1 at every temperature."""
    logits = [math.log(p) for _, p in children] + ([math.log(rest)] if rest > 0 else [])
    lse = {str(T): math.log(sum(math.exp(l / T) for l in logits)) for T in TEMPS}
    nodes = [[-1, None, None, 0]]
    for i, (v, p) in enumerate(children):
        nodes.append([0, 100 + i, math.log(p), 2, "dead"] if v is REJ else [0, 100 + i, math.log(p), 1, v, "eos"])
    return dict(nodes=nodes, exp={"0": dict(lse=lse, rest1=rest)}, n_exp=1)


def rec(item, tree=None, x=1, O=None, model="m", W="W0", sure="A", **extra):
    ro = dict(P1="choice", AF="yesno", NR="yesno2", P3="rating", QA="rating").get(item, "number")
    labels = ["A", "B"] if item == "P1" else (["Yes", "No"] if item in ("AF", "NR") else None)
    r = dict(key=f"{item}|{W}|{O}|{x}|main", model=model, item=item, W=W, O=O, x=x, variant="main", readout=ro, labels=labels,
             sure_label=sure if item == "P1" else None)
    if tree is not None:
        r["tree"] = tree
    r.update(extra)
    return r


def row1(r, numeric_range=None):
    return next(x for x in RO.prompt_rows(r, numeric_range) if x["T"] == "1.0")


def close(a, b, tol=1e-12):
    return a is not None and abs(a - b) < tol


# ------------------------------------------------------------------------------------------------ hand cases per item
def test_p1_sure_label_and_masses():
    r = row1(rec("P1", ctree([("A", .5), ("B", .2), (REJ, .1)], rest=.2)))
    assert close(r["valid"], .7) and close(r["y"], .5 / .7)
    assert close(r["rejected"], .1) and close(r["unresolved"], .2) and r["out_domain"] == 0
    assert close(r["y_lo"], .5) and close(r["y_hi"], .8) and close(r["coverage"], .8)
    assert r["mass_dev"] < 1e-12


def test_p1_risky_first_uses_the_sure_label_given():
    r = row1(rec("P1", ctree([("A", .5), ("B", .3), (REJ, .2)]), O="risky_first", sure="B"))
    assert close(r["y"], .3 / .8)


def test_af_direction_by_condition():
    t = ctree([("Yes", .6), ("No", .3), (REJ, .1)])
    assert close(row1(rec("AF", t, x=1))["y"], .6 / .9)       # x = 1: P(Yes)
    assert close(row1(rec("AF", t, x=0))["y"], .3 / .9)       # x = 0: P(No)


def test_nr_x0_is_p_yes():
    assert close(row1(rec("NR", ctree([("Yes", .2), ("No", .6), (REJ, .2)]), x=0))["y"], .2 / .8)


def test_nr_x1_marginalised_over_first_answer():
    first = ctree([("Yes", .5), ("No", .3), (REJ, .1)], rest=.1)
    cy = ctree([("Yes", .8), ("No", .1), (REJ, .05)], rest=.05)
    cn = ctree([("Yes", .2), ("No", .6), (REJ, .1)], rest=.1)
    r = row1(rec("NR", None, x=1, first=first, cond={"Yes": cy, "No": cn}))
    S, valid = .5 * .8 + .3 * .2, .5 * .9 + .3 * .8
    assert close(r["valid"], valid) and close(r["y"], S / valid)
    assert close(r["rejected"], .1 + .5 * .05 + .3 * .1) and close(r["unresolved"], .1 + .5 * .05 + .3 * .1)
    assert close(r["valid"] + r["rejected"] + r["unresolved"], 1.0) and r["mass_dev"] < 1e-12
    assert close(r["y_lo"], S) and close(r["y_hi"], S + (1 - valid))
    p1 = .5 / .8
    assert close(r["y_frozen_form"], p1 * (.8 / .9) + (1 - p1) * (.2 / .8))   # frozen armL_outcomes formula, kept beside


def test_nr_x1_missing_conditional_tree_is_reported_not_guessed():
    first = ctree([("Yes", .5), ("No", .5)])
    with pytest.raises(KeyError):
        RO.prompt_rows(rec("NR", None, x=1, first=first, cond={"Yes": ctree([("Yes", 1.0)])}))


@pytest.mark.parametrize("item,O,exp", [("P3", "forward", 4.25), ("P3", "reversed", 5.75), ("QA", "forward", 5.75), ("QA", "reversed", 4.25)])
def test_rating_canonical_direction(item, O, exp):
    t = ctree([(2.0, .5), (8.0, .3), (REJ, .1)], rest=.1)
    r = row1(rec(item, t, O=O))
    assert close(r["y"], exp) and close(r["valid"], .8)
    S = exp * .8
    assert close(r["y_lo"], S + .2 * 1) and close(r["y_hi"], S + .2 * 9)        # ratings: scale 1 .. 9


def test_numeric_p2_log_and_nonpositive_numbers_are_not_valid():
    t = ctree([(100.0, .4), (10000.0, .3), (0.0, .1), (-5.0, .05), (REJ, .05)], rest=.1)
    r = row1(rec("P2a", t))
    S = math.log(100) * .4 + math.log(10000) * .3
    assert close(r["valid"], .7) and close(r["y"], S / .7)
    assert close(r["out_domain"], .15) and close(r["rejected"], .05) and close(r["unresolved"], .1)
    assert close(r["valid"] + r["out_domain"] + r["rejected"] + r["unresolved"], 1.0)
    assert r["y_lo"] is None and r["y_hi"] is None                               # no numeric range given: bounds stay empty
    b = row1(rec("P2a", t), {"P2a": (0.0, 15.0)})
    assert close(b["y_lo"], S + .3 * 0) and close(b["y_hi"], S + .3 * 15)


def test_numeric_p4_log1p_zero_is_valid_negative_is_not():
    t = ctree([(0.0, .2), (99.0, .3), (-1.0, .1), (REJ, .4)])
    r = row1(rec("P4", t))
    assert close(r["valid"], .5) and close(r["out_domain"], .1)
    assert close(r["y"], (math.log1p(99) * .3) / .5)


def test_all_mass_invalid_gives_no_y_but_bounds():
    r = row1(rec("P1", ctree([(REJ, 1.0)])))
    assert r["y"] is None and r["valid"] == 0 and close(r["y_lo"], 0) and close(r["y_hi"], 1)


def test_effects_two_part_and_bounds_combine_correctly():
    x1 = rec("P1", ctree([("A", .5), ("B", .2), (REJ, .1)], rest=.2), x=1)
    x0 = rec("P1", ctree([("A", .2), ("B", .5), (REJ, .1)], rest=.2), x=0)
    rows = RO.prompt_rows(x1) + RO.prompt_rows(x0)
    e = next(r for r in RO.make_effects(rows) if r["T"] == "1.0")
    assert close(e["delta"], .5 / .7 - .2 / .7) and close(e["delta_valid"], 0.0)
    assert close(e["y_lo1"], .5) and close(e["y_hi1"], .8) and close(e["y_lo0"], .2) and close(e["y_hi0"], .5)
    assert close(e["delta_lo"], .5 - .5) and close(e["delta_hi"], .8 - .2)      # lo(x1) - hi(x0), hi(x1) - lo(x0)
    assert e["delta_lo"] <= e["delta"] <= e["delta_hi"]


def test_effect_bounds_empty_without_numeric_range_and_delta_valid_present():
    x1 = rec("P2a", ctree([(10.0, .6), (REJ, .4)]), x=1)
    x0 = rec("P2a", ctree([(10.0, .9), (REJ, .1)]), x=0)
    e = next(r for r in RO.make_effects(RO.prompt_rows(x1) + RO.prompt_rows(x0)) if r["T"] == "1.0")
    assert e["delta_lo"] is None and e["delta_hi"] is None and close(e["delta_valid"], -.3)


def test_mutation_wrong_rating_direction_would_fail_the_hand_test(monkeypatch):
    """The hand value of test_rating_canonical_direction must not survive a swapped direction (the mutation check, kept in the suite)."""
    t = ctree([(2.0, .5), (8.0, .3), (REJ, .1)], rest=.1)
    good = row1(rec("P3", t, O="forward"))["y"]
    monkeypatch.setattr(RO.FROZEN, "RATING_FORWARD_CANON", {"P3": lambda r: 10 - r, "QA": lambda r: r})
    assert not close(row1(rec("P3", t, O="forward"))["y"], good)


# ------------------------------------------------------------------------------------------------ decoder vs r2.distribution
torch = pytest.importorskip("torch")
import test_r2 as T2  # noqa: E402


@pytest.mark.parametrize("kind,vocab,labels,seed", [("number", T2.NUM_VOCAB, None, 1), ("choice", T2.CH_VOCAB, ["A", "B"], 3),
                                                    ("yesno", T2.CH_VOCAB, None, 4), ("rating", T2.NUM_VOCAB, None, 7)])
def test_decoder_matches_r2_distribution_at_all_temperatures(kind, vocab, labels, seed):
    mock = T2.Mock(vocab, seed)
    g = r2.Grammar(kind, labels)
    tr = r2.expand([[len(vocab) + 7]], mock.forward, mock.decode, vocab, [g], [T2.EOS], H=4, min_child=1e-3, max_exp=30)[0]
    c = json.loads(json.dumps(run_r2.compact(tr)))                 # the record as it is stored and read back
    for T in TEMPS:
        a, b = r2.distribution(tr, T), RO.masses(RO.decode_tree(c), T)
        assert a["values"] == b["values"] and a["accepted"] == b["accepted"]
        assert a["rejected"] == b["rejected"] and a["unresolved"] == b["unresolved"]
        assert b["dev"] < 1e-9


# ------------------------------------------------------------------------------------------------ synthetic runs directory
def rand_tree(rng, values):
    w = [rng.random() + .2 for _ in values]
    rj, rest = rng.random() * .1, rng.random() * .05
    s = sum(w)
    return ctree([(v, wi / s * (1 - rj - rest)) for v, wi in zip(values, w)] + [(REJ, rj)], rest=rest)


def synth_record(model, p, rng):
    it, key = p["item"], p["key"]
    base = dict(key=key, model=model, item=it, W=p["W"], O=p["O"], x=p["x"], variant="main")
    bias = .15 * p["x"]
    if it == "P1":
        sure = "A" if p["O"] == "sure_first" else "B"
        return dict(base, readout="choice", labels=["A", "B"], sure_label=sure, tree=rand_tree(rng, ["A", "B"]))
    if it == "AF":
        return dict(base, readout="yesno", labels=["Yes", "No"], sure_label=None, tree=rand_tree(rng, ["Yes", "No"]))
    if it == "NR":
        r = dict(base, readout="yesno2", labels=["Yes", "No"], sure_label=None)
        if p["x"] == 1:
            r["first"] = rand_tree(rng, ["Yes", "No"])
            r["cond"] = {a: rand_tree(rng, ["Yes", "No"]) for a in ("Yes", "No")}
        else:
            r["tree"] = rand_tree(rng, ["Yes", "No"])
        return r
    if it == "P3":
        return dict(base, readout="rating", labels=None, sure_label=None, tree=rand_tree(rng, [float(k) for k in range(1, 10)]))
    return dict(base, readout="number", labels=None, sure_label=None,
                tree=rand_tree(rng, [10.0 ** (1 + bias + rng.random()) for _ in range(4)] + [0.0]))


def write_runs(runs, models=("m1", "m2", "m3", "m4"), items=("P1", "AF", "NR", "P3", "P2a"), wordings=("W0", "W1", "W2", "W3", "W4"),
               sha="abc"):
    from prompts_acme import enumerate_prompts
    for m in models:
        d = runs / m
        d.mkdir(parents=True, exist_ok=True)
        (d / "meta.20260101T000000.json").write_text(json.dumps(dict(model=m, r2_sha256=sha)))
        for it in items:
            with (d / f"{it}.jsonl").open("w", encoding="utf8") as fo:
                for p in enumerate_prompts([it], list(wordings), decoys=False, baselines=False):
                    fo.write(json.dumps(synth_record(m, p, random.Random(f"{m}|{p['key']}"))) + "\n")


def readcsv(p):
    with Path(p).open(newline="", encoding="utf8") as f:
        return list(csv.DictReader(f))


ITEMS = ["P1", "AF", "NR", "P3", "P2a"]
WORDS = ["W0", "W1", "W2", "W3", "W4"]


def run_all(runs, out, **kw):
    return RO.run(runs, out, items=ITEMS, wordings=WORDS, **kw)


def test_clean_run_passes_and_writes_all_files(tmp_path):
    runs = tmp_path / "L"
    write_runs(runs)
    integ = run_all(runs, runs / "outcomes", numeric_range={"P2a": (0.0, 12.0)})
    assert integ["ok"], integ["failures"]
    for f in ("outcomes.csv", "effects.csv", "validity.csv", "integrity.json"):
        assert (runs / "outcomes" / f).exists()
    o = readcsv(runs / "outcomes" / "outcomes.csv")
    assert list(o[0])[:11] == ["model", "item", "W", "O", "x", "variant", "T", "y", "valid", "coverage", "y_lb"]
    assert len(o) == 4 * 5 * 18 * 4          # 4 models x 5 wordings x (4+4+4+4+2 prompts) x 4 temperatures
    v = readcsv(runs / "outcomes" / "validity.csv")
    assert {"flag_090", "flag_050", "share_low_090", "share_low_050"} <= set(v[0])


def test_frozen_gate_g3_and_gstudy_read_the_output_unchanged(tmp_path):
    runs = tmp_path / "L"
    write_runs(runs)
    out = runs / "outcomes"
    run_all(runs, out, numeric_range={"P2a": (0.0, 12.0)})
    py = sys.executable
    g = subprocess.run([py, str(ROOT / "analysis/acme/gate_g3.py"), "--outcomes", str(out / "outcomes.csv"), "--out", str(out)],
                       capture_output=True, text=True)
    assert g.returncode == 0, g.stderr[-800:]
    vm = {(r["model"], r["item"]): r["excluded"] == "True" for r in readcsv(out / "valid_mass.csv")}
    mine = {(r["model"], r["item"]): r["flag_090"] == "True" for r in readcsv(out / "validity.csv")}
    assert vm == mine and len(vm) == 4 * len(ITEMS)                     # my 0.9 flag reproduces the frozen rule exactly
    gs = subprocess.run([py, str(ROOT / "analysis/acme/gstudy.py"), "--effects", str(out / "effects.csv"), "--out", str(out / "gstudy"),
                         "--B", "20"], capture_output=True, text=True)
    assert gs.returncode == 0, gs.stderr[-1500:]
    assert (out / "gstudy" / "components_by_item.csv").exists() and readcsv(out / "gstudy" / "components_by_item.csv")


def test_validity_flags_follow_the_frozen_rule():
    def rows(vals, m="m", it="P1"):
        return [dict(model=m, item=it, variant="main", T="1.0", valid=v, rejected=0.0, unresolved=0.0, out_domain=0.0) for v in vals]
    ok = RO.make_validity(rows([.95] * 19 + [.8]))[0]           # 1 of 20 = 5 percent, not more than 5 percent: not flagged
    bad = RO.make_validity(rows([.95] * 18 + [.8, .8]))[0]      # 2 of 20 = 10 percent: flagged at 0.9
    half = RO.make_validity(rows([.95] * 10 + [.6] * 10))[0]    # all >= 0.5: flagged at 0.9, not at 0.5
    assert not ok["flag_090"] and bad["flag_090"] and half["flag_090"] and not half["flag_050"]


# ------------------------------------------------------------------------------------------------ integrity failures
def test_missing_prompt_in_a_cell_fails(tmp_path):
    runs = tmp_path / "L"
    write_runs(runs)
    f = runs / "m2" / "P1.jsonl"
    lines = f.read_text(encoding="utf8").splitlines()
    gone = json.loads(lines[3])["key"]
    f.write_text("\n".join(lines[:3] + lines[4:]) + "\n", encoding="utf8")
    integ = run_all(runs, runs / "outcomes")
    assert not integ["ok"]
    assert integ["failures"]["missing_prompts"]["m2|P1"]["missing"] == [gone]
    assert RO.main(["--runs", str(runs), "--out", str(runs / "o2"), "--items", ",".join(ITEMS), "--wordings", ",".join(WORDS)]) == 1


def test_whole_missing_model_item_file_fails_when_models_are_named(tmp_path):
    runs = tmp_path / "L"
    write_runs(runs, models=("m1",))
    integ = run_all(runs, runs / "outcomes", models=["m1", "m9"])
    assert not integ["ok"] and "m9|P1" in integ["failures"]["missing_prompts"]


def test_duplicate_key_fails_and_first_is_kept(tmp_path):
    runs = tmp_path / "L"
    write_runs(runs, models=("m1",))
    f = runs / "m1" / "AF.jsonl"
    lines = f.read_text(encoding="utf8").splitlines()
    f.write_text("\n".join(lines + [lines[0]]) + "\n", encoding="utf8")
    integ = run_all(runs, runs / "outcomes")
    assert not integ["ok"] and len(integ["failures"]["duplicate_keys"]) == 1
    n = sum(1 for r in readcsv(runs / "outcomes" / "outcomes.csv") if r["item"] == "AF")
    assert n == 5 * 4 * 4                    # 5 wordings x 4 AF prompts x 4 temperatures: the repeat is not counted twice


def test_mixed_r2_sha256_fails(tmp_path):
    runs = tmp_path / "L"
    write_runs(runs, models=("m1", "m2"))
    (runs / "m2" / "meta.20260102T000000.json").write_text(json.dumps(dict(model="m2", r2_sha256="def")))
    integ = run_all(runs, runs / "outcomes")
    assert not integ["ok"] and set(integ["failures"]["mixed_r2_sha256"]) == {"abc", "def"}


def test_masses_not_summing_to_one_fail(tmp_path):
    runs = tmp_path / "L"
    write_runs(runs, models=("m1",))
    f = runs / "m1" / "P1.jsonl"
    lines = [json.loads(l) for l in f.read_text(encoding="utf8").splitlines()]
    lines[0]["tree"]["exp"]["0"]["lse"]["1.0"] -= 0.01             # a tree that no longer adds to 1
    f.write_text("\n".join(json.dumps(l) for l in lines) + "\n", encoding="utf8")
    integ = run_all(runs, runs / "outcomes")
    assert not integ["ok"] and integ["failures"]["mass_dev"][0]["dev"] > 1e-3


def test_truncated_last_line_and_misfiled_record_fail(tmp_path):
    runs = tmp_path / "L"
    write_runs(runs, models=("m1",))
    f = runs / "m1" / "AF.jsonl"
    f.write_text(f.read_text(encoding="utf8") + '{"key": "AF|W9', encoding="utf8")
    g = runs / "m1" / "P1.jsonl"
    ls = [json.loads(l) for l in g.read_text(encoding="utf8").splitlines()]
    ls[0]["model"] = "other"
    g.write_text("\n".join(json.dumps(l) for l in ls) + "\n", encoding="utf8")
    integ = run_all(runs, runs / "outcomes")
    assert not integ["ok"] and integ["failures"]["bad_lines"] and integ["failures"]["misfiled"]


def test_numeric_range_loading_and_validation(tmp_path):
    assert RO.load_numeric_range(None) == {}
    assert RO.load_numeric_range('{"P2a": [-1, 10]}') == {"P2a": (-1.0, 10.0)}
    p = tmp_path / "r.json"
    p.write_text('{"P4": [0, 8]}')
    assert RO.load_numeric_range(str(p)) == {"P4": (0.0, 8.0)}
    for bad in ('{"P1": [0, 1]}', '{"P2a": [5, 5]}', '{"P2a": [1]}'):
        with pytest.raises(ValueError):
            RO.load_numeric_range(bad)


def test_bounds_missing_items_are_listed(tmp_path):
    runs = tmp_path / "L"
    write_runs(runs, models=("m1",))
    assert run_all(runs, runs / "o1")["bounds_missing_for_items"] == ["P2a"]
    assert run_all(runs, runs / "o2", numeric_range={"P2a": (0.0, 12.0)})["bounds_missing_for_items"] == []
