"""Tests for analysis/acme_v2/r2_routes.py (synthetic fixtures; the equivalence tests read the frozen Arm L files only).

    .venv/Scripts/python.exe -I -m pytest -q analysis/acme_v2/tests/test_r2_routes.py

Never touches runs/acme-v2/L. Equivalence: the roster logic with the D0034 P2b rule on reproduces runs/acme-L/exclusions_per_type.csv
and exclusions_per_model.csv, and the column logic reproduces runs/acme-gstudy/A1-route-b-pertype/inputs/effects.csv row for row.
"""
import filecmp
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parents[2]
sys.path.insert(0, str(TESTS.parent))
import r2_routes as RR  # noqa: E402

L = ROOT / "runs" / "acme-L"
B = ROOT / "runs" / "acme-gstudy" / "A1-route-b-pertype" / "inputs"
frozen = pytest.mark.skipif(not (L / "G4" / "by_model_type.csv").exists(), reason="frozen Arm L files absent")


def _vm(rows):
    return pd.DataFrame([dict(model=m, item=i, excluded=e) for m, i, e in rows])


def _b(rows):
    return pd.DataFrame([dict(model=m, type=t, passes=p) for m, t, p in rows])


def _fixture(tmp, models=("a", "b", "c", "d"), bad=()):
    items = ["AF", "NR", "P1", "P2b", "P3", "QA"]
    vm = _vm([(m, i, (m, i) in bad) for m in models for i in items])
    g4 = _b([(m, t, True) for m in models for t in ("binary", "rating", "numeric")])
    eff = pd.DataFrame([dict(model=m, item=i, W="W0", O="yes_first", variant="main", T=1.0, delta=0.1, y1=0.5, y0=0.4,
                             valid1=1.0, valid0=1.0) for m in models for i in items])
    od, gd = tmp / "outcomes", tmp / "G4"
    od.mkdir(); gd.mkdir()
    vm.to_csv(od / "valid_mass.csv", index=False)
    eff.to_csv(od / "effects.csv", index=False)
    g4.to_csv(gd / "by_model_type.csv", index=False)
    return od, gd, g4


def test_p2b_not_excluded_by_default_but_by_flag():
    vm = _vm([(m, "P2b", False) for m in "abc"] + [(m, "AF", False) for m in "abc"])
    g4 = _b([(m, t, True) for m in "abc" for t in ("binary", "numeric")])
    _, ex = RR.build_rosters(vm, g4)
    assert len(ex["per_type"]) == 0 and len(ex["per_model"]) == 0
    _, ex = RR.build_rosters(vm, g4, p2b_rule=True)
    assert set(ex["per_type"].item) == {"P2b"} and len(ex["per_type"]) == 3


def test_per_type_vs_per_model_and_counts():
    vm = _vm([(m, i, m == "c" and i == "P1") for m in "abcd" for i in ("AF", "P1", "P3")])
    g4 = _b([("a", "binary", True), ("a", "rating", False), ("b", "binary", True), ("b", "rating", True),
             ("c", "binary", True), ("c", "rating", True), ("d", "binary", False), ("d", "rating", True)])
    counts, ex = RR.build_rosters(vm, g4)
    pt = set(zip(ex["per_type"].model, ex["per_type"].item))
    pm = set(zip(ex["per_model"].model, ex["per_model"].item))
    assert pt == {("c", "P1"), ("a", "P3"), ("d", "AF"), ("d", "P1")}
    assert pm == pt | {("a", "AF"), ("a", "P1"), ("d", "P3")}
    c = counts.set_index("item")
    assert c.loc["P1"].tolist() == [3, 1, 2] and c.loc["AF"].tolist() == [4, 2, 3]


def test_floor_and_two_columns(tmp_path):
    # P3: 4 models, 2 excluded per type -> 2 left < 3, dropped; QA keeps 4
    od, gd, _ = _fixture(tmp_path, bad={("a", "P3"), ("b", "P3")})
    out = tmp_path / "routes"
    res = RR.run(od, gd, out)
    ex = pd.read_csv(out / "exclusions_per_type.csv")
    assert set(zip(ex.model, ex.item)) == {("a", "P3"), ("b", "P3")}
    b2 = res["infos"]["b2"]
    assert b2["decomposed"] == ["AF", "NR", "P1", "P2b", "QA"] and b2["not_decomposed"] == {"P3": 2}
    cr = res["infos"]["b2-cr"]
    assert cr["decomposed"] == ["AF", "NR", "P1", "QA"] and cr["item_set"] == list(RR.CR_ITEMS)
    e = pd.read_csv(out / "b2-cr" / "inputs" / "effects.csv")
    assert set(e.item) == {"AF", "NR", "P1", "QA"}
    assert set(pd.read_csv(out / "b2" / "inputs" / "effects.csv").item) == {"AF", "NR", "P1", "P2b", "QA"}
    assert pd.read_csv(out / "b2" / "inputs" / "exclude.csv").equals(ex)
    assert json.loads((out / "b2" / "inputs" / "roster.json").read_text())["min_models"] == 3


def test_gstudy_command_frozen_flags():
    c = RR.gstudy_command("runs/acme-v2/L/routes/b2")
    for s in ("analysis/acme/gstudy.py", "--estimator A1", "--scale runs/acme-gstudy/A1/inputs/scale.csv",
              "--single-site-se runs/acme-gstudy/A1/inputs/se.csv", "--exclude runs/acme-v2/L/routes/b2/inputs/exclude.csv"):
        assert s in c
    assert "--seed" not in c and "--B" not in c


def test_r2_paths_not_read_by_tests():
    assert "acme-v2" not in str(L)


@frozen
def test_equivalence_rosters_with_p2b_rule(tmp_path):
    vm = pd.read_csv(L / "outcomes" / "valid_mass.csv")
    b = pd.read_csv(L / "G4" / "by_model_type.csv")
    counts, ex = RR.build_rosters(vm, b, p2b_rule=True)
    for name in ("per_type", "per_model"):
        ex[name].to_csv(tmp_path / f"e_{name}.csv", index=False)
        assert filecmp.cmp(tmp_path / f"e_{name}.csv", L / f"exclusions_{name}.csv", shallow=False), name
    counts.to_csv(tmp_path / "rosters.csv", index=False)
    assert filecmp.cmp(tmp_path / "rosters.csv", L / "rosters.csv", shallow=False)


@frozen
def test_equivalence_route_b_inputs(tmp_path):
    eff = RR.read_effects(L / "outcomes" / "effects.csv")
    ex = pd.read_csv(L / "exclusions_per_type.csv", dtype=str)
    info = RR.write_column(tmp_path, "col", eff, ex, "runs/acme-L/exclusions_per_type.csv")
    d = tmp_path / "col" / "inputs"
    for f in ("effects.csv", "exclude.csv", "roster.json"):
        assert filecmp.cmp(d / f, B / f, shallow=False), f
    got, want = pd.read_csv(d / "effects.csv"), pd.read_csv(B / "effects.csv")
    pd.testing.assert_frame_equal(got, want, check_exact=True)
    assert info["decomposed"] == ["AF", "NR", "P1", "P2c", "P3", "QA"]
