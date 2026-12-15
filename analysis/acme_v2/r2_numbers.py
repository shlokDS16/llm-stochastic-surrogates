"""Numbers of the repaired readout R2 for the CHB Reports manuscript (CRP-S14, exploratory; R2-ANALYSIS-PLAN.md steps 1 to 8).

Reads only files written by the scripts of the plan:
  runs/acme-v2/L/outcomes/{integrity.json,G3.json,validity.csv,effects.csv}   (r2_outcomes.py, frozen gate_g3.py)
  runs/acme-v2/L/{G4,G4-sampledSE,G4-noexcl}/G4.json                          (frozen gate_g4.py, three recorded readings)
  runs/acme-v2/L/routes/{rosters.csv,b2-cr/gstudy/components_by_item.csv,b2-cr/gstudy/yardsticks.csv}  (r2_routes.py, frozen gstudy.py, yardsticks.py)
  runs/acme-gstudy/route-table/route_table.csv                                 (published column (b), for the side-by-side comparison)
Writes runs/acme-v2/L/compare_b_r2.csv (share groups of column (b) and R2 per item) and replaces the block between the markers
'% BEGIN r2' and '% END r2' at the end of paper/chb-reports/autonumbers.tex (appended when absent). Every macro carries its source.
Share groups and number formats copy analysis/acme/make_autonumbers.py (_grp, _sg, _fx, _WORDS, CR_ITEMS, THR_E7A).

    .venv/Scripts/python.exe -I analysis/acme_v2/r2_numbers.py
"""
from __future__ import annotations

import csv
import json
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
L = "runs/acme-v2/L"
AUTONUM = ROOT / "paper/chb-reports/autonumbers.tex"
CR_ITEMS = ["AF", "NR", "P1", "P3", "QA"]
NUM_ITEMS = ["P2a", "P2b", "P2c", "P2d", "P4"]
GROUPS = ["M", "O", "W", "T", "MW", "WO", "res"]
THR = 0.06  # PREREG-acme-ERRATA.md E7a item 3: differences under this value are not interpreted
_WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen",
          "fourteen", "fifteen"]


def _grp(comp: str) -> str:
    if comp.startswith("res"):
        return "res"
    if comp == "draw":
        return "draw"
    if comp in ("O", "MO"):
        return "O"
    if comp in ("WO", "MWO"):
        return "WO"
    if "T" in comp:
        return "T"
    return comp


def _sg(x, nd):
    v = round(float(x), nd)
    if v == 0:
        v = 0.0  # no negative zero
    s = f"{abs(v):.{nd}f}"
    return "$-$" + s if v < 0 else s


def _fx(x, nd):
    return f"{float(x):.{nd}f}"


def _csv(rel):
    with open(ROOT / rel, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _json(rel):
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


def main():
    out: dict[str, tuple[str, str]] = {}
    integ = _json(f"{L}/outcomes/integrity.json")
    assert integ["ok"] and integ["n_models"] == 14 and integ["n_records"] == 4200, integ
    out["r2.records"] = (f"{integ['n_records']:,}", f"{L}/outcomes/integrity.json#n_records")
    out["r2.prompts.model"] = (str(integ["n_records"] // integ["n_models"]), f"{L}/outcomes/integrity.json#n_records / n_models")

    g3 = _json(f"{L}/outcomes/G3.json")
    out["r2.g3.a"] = (_WORDS[g3["G3_reading_a"]["models_valid_on_8plus_items"]], f"{L}/outcomes/G3.json#G3_reading_a.models_valid_on_8plus_items")
    out["r2.g3.b"] = (_WORDS[g3["G3_reading_b"]["items_with_10plus_valid_models"]], f"{L}/outcomes/G3.json#G3_reading_b.items_with_10plus_valid_models")
    out["r2.g3.excl"] = (str(g3["n_excluded"]), f"{L}/outcomes/G3.json#n_excluded")
    out["r2.g3.pairs"] = (str(g3.get("n_pairs", 140)), f"{L}/outcomes/G3.json#n_pairs")
    assert g3["G3_pass"] is False

    for tag, d in (("main", "G4"), ("sampledSE", "G4-sampledSE"), ("noexcl", "G4-noexcl")):
        g4 = _json(f"{L}/{d}/G4.json")
        out[f"r2.g4.{tag}.pass"] = (_WORDS[len(g4["models_pass"])], f"{L}/{d}/G4.json#models_pass (count)")
        out[f"r2.g4.{tag}.fail"] = (_WORDS[len(g4["models_fail"])], f"{L}/{d}/G4.json#models_fail (count)")
    out["r2.g4.cells"] = (f"{_json(f'{L}/G4/G4.json')['n_cells']:,}", f"{L}/G4/G4.json#n_cells")

    for r in _csv(f"{L}/routes/rosters.csv"):
        out[f"r2.n.{r['item']}"] = (_WORDS[int(r["per_type"])], f"{L}/routes/rosters.csv#per_type ({r['item']})")
        out[f"r2.nd.{r['item']}"] = (r["per_type"], f"{L}/routes/rosters.csv#per_type ({r['item']}, digits)")
        out[f"r2.vmonly.{r['item']}"] = (_WORDS[int(r["validmass_only"])], f"{L}/routes/rosters.csv#validmass_only ({r['item']})")
    nmin = min(int(r["per_type"]) for r in _csv(f"{L}/routes/rosters.csv") if r["item"] in CR_ITEMS)
    nmax = max(int(r["per_type"]) for r in _csv(f"{L}/routes/rosters.csv") if r["item"] in CR_ITEMS)
    out["r2.n.cr.min"], out["r2.n.cr.max"] = (_WORDS[nmin], f"{L}/routes/rosters.csv#per_type (minimum over AF NR P1 P3 QA)"), \
        (_WORDS[nmax], f"{L}/routes/rosters.csv#per_type (maximum over AF NR P1 P3 QA)")

    # unresolved mass at the frozen horizon on the numeric items (mean per model-item pair, T = 1)
    val = _csv(f"{L}/outcomes/validity.csv")
    un = [float(r["mean_unresolved"]) for r in val if r["item"] in NUM_ITEMS]
    out["r2.unres.num.max"] = (_fx(max(un), 2), f"{L}/outcomes/validity.csv#mean_unresolved (numeric items, maximum over model-item pairs)")
    out["r2.unres.num.med"] = (_fx(statistics.median(un), 3), f"{L}/outcomes/validity.csv#mean_unresolved (numeric items, median over model-item pairs)")
    unc = [float(r["mean_unresolved"]) for r in val if r["item"] in CR_ITEMS]
    out["r2.unres.cr.max"] = (_fx(max(unc), 3), f"{L}/outcomes/validity.csv#mean_unresolved (choice and rating items, maximum)")

    # share groups: R2 (4facet, all temperatures) and published column (b)
    comp = [r for r in _csv(f"{L}/routes/b2-cr/gstudy/components_by_item.csv") if r["analysis"] == "4facet"]
    r2g: dict[tuple[str, str], float] = {}
    for r in comp:
        k = (r["item"], _grp(r["component"]))
        r2g[k] = r2g.get(k, 0.0) + float(r["share"])
    bg: dict[tuple[str, str], float] = {}
    for r in _csv("runs/acme-gstudy/route-table/route_table.csv"):
        if r["column"] == "(b)" and r["basis"] == "A1" and r["analysis"] == "4facet" and r["component"]:
            k = (r["item"], _grp(r["component"]))
            bg[k] = bg.get(k, 0.0) + float(r["share"])
    src = f"{L}/routes/b2-cr/gstudy/components_by_item.csv#share (analysis 4facet, item {{}}, group {{}} = sum of components)"
    rows, diffs = [], []
    for it in CR_ITEMS:
        for g in GROUPS:
            v = r2g.get((it, g), 0.0)
            out[f"r2.{g}.{it}"] = (_sg(v, 2), src.format(it, g))
            b = bg.get((it, g))
            rows.append(dict(item=it, group=g, b=b, r2=v, diff=None if b is None else v - b))
            if b is not None and g != "res":
                diffs.append(abs(v - b))
        out[f"r2.MplusO.{it}"] = (_sg(r2g.get((it, "M"), 0) + r2g.get((it, "O"), 0), 2), src.format(it, "M + O"))
    with open(ROOT / f"{L}/compare_b_r2.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["item", "group", "b", "r2", "diff"])
        w.writeheader()
        w.writerows(rows)
    cf = f"{L}/compare_b_r2.csv"
    out["r2.cmp.k"] = (str(len(diffs)), f"{cf}#diff (count of item-group pairs, groups M O W T MW WO, five choice and rating items)")
    out["r2.cmp.within"] = (str(sum(d <= THR for d in diffs)), f"{cf}#diff (count |R2 - (b)| <= {THR})")
    out["r2.cmp.max"] = (_fx(max(diffs), 2), f"{cf}#diff (maximum absolute)")
    mo = {it: r2g.get((it, "M"), 0) + r2g.get((it, "O"), 0) for it in CR_ITEMS}
    out["r2.MplusO.cr.min"] = (_sg(min(mo.values()), 2), src.format("five choice and rating items", "M + O, minimum"))
    out["r2.MplusO.cr.max"] = (_sg(max(mo.values()), 2), src.format("five choice and rating items", "M + O, maximum"))
    t = {it: r2g.get((it, "T"), 0) for it in CR_ITEMS}
    out["r2.T.cr.min"] = (_sg(min(t.values()), 2), src.format("five choice and rating items", "T, minimum"))
    out["r2.T.cr.max"] = (_sg(max(t.values()), 2), src.format("five choice and rating items", "T, maximum"))
    wabs = max(abs(r2g.get((it, "W"), 0)) for it in CR_ITEMS)
    out["r2.W.cr.maxabs"] = (_sg(wabs, 2), src.format("five choice and rating items", "W, maximum absolute"))

    # yardsticks at T = 1.0 (median over the roster against c_p)
    yf = f"{L}/routes/b2-cr/gstudy/yardsticks.csv"
    cp = {r["item"]: r for r in _csv(yf) if r["model"] == "__median__" and r["yardstick"] == "c_p" and r["item"] in CR_ITEMS}
    out["r2.ys.cr.k"] = (_WORDS[len(cp)], f"{yf}#item (c_p, five choice and rating items)")
    out["r2.ys.cr.exceed.n"] = (_WORDS[sum(r["position"] == "above" for r in cp.values())], f"{yf}#position (c_p, median over models, count above)")
    out["r2.ys.cr.lb.n"] = (_WORDS[sum(r["separated"] == "True" for r in cp.values())], f"{yf}#separated (c_p, count True)")
    for it, r in cp.items():
        out[f"r2.ys.{it}.sd"] = (_fx(r["setup_sd"], 2), f"{yf}#setup_sd (model __median__, item {it}, c_p)")

    # step 7: median width of the worst-case bounds on the retained cells at T = 1 (analysis/acme_v2/r2_accepted_bounds.py)
    bf = f"{L}/bounds.csv"
    bw = {r["item"]: float(r["bound_width_median"]) for r in _csv(bf) if r["bound_width_median"]}
    out["r2.bw.bin.max"] = (_fx(max(bw[i] for i in ("AF", "NR", "P1")), 3), f"{bf}#bound_width_median (maximum over AF NR P1)")
    out["r2.bw.rat.max"] = (_fx(max(bw[i] for i in ("P3", "QA")), 2), f"{bf}#bound_width_median (maximum over P3 QA, rating points)")

    block = ["% BEGIN r2 (generated by analysis/acme_v2/r2_numbers.py; do not edit by hand)"]
    for k in sorted(out):
        v, s = out[k]
        block.append(f"\\expandafter\\newcommand\\csname NUM:{k}\\endcsname{{{v}}} % src: {s}")
    block.append("% END r2")
    txt = AUTONUM.read_text(encoding="utf-8")
    if "% BEGIN r2" in txt:
        a, rest = txt.split("% BEGIN r2", 1)
        b = rest.split("% END r2", 1)[1]
        txt = a.rstrip("\n") + "\n" + "\n".join(block) + b
    else:
        txt = txt.rstrip("\n") + "\n" + "\n".join(block) + "\n"
    AUTONUM.write_text(txt, encoding="utf-8", newline="\n")
    print(f"{len(out)} keys written; compare table {cf}")


if __name__ == "__main__":
    main()
