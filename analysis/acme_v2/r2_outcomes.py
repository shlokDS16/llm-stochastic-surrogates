"""R2 records -> outcomes, two-part effects, worst-case bounds and integrity checks (CRP-S14, exploratory; CPU only).

    .venv/Scripts/python.exe -I analysis/acme_v2/r2_outcomes.py [--runs runs/acme-v2/L] [--out runs/acme-v2/L/outcomes]
        [--numeric-range ranges.json | '{"P2a": [-3, 12]}'] [--items P1,P2a] [--wordings W0,W1] [--models m1,m2] [--tol 1e-6]

Input: <runs>/<model>/<item>.jsonl written by analysis/acme_v2/run_r2.py (compact trees) and <runs>/<model>/meta.*.json.
Outputs in --out: outcomes.csv (one row per prompt and T), effects.csv, validity.csv, integrity.json. Exit status 1 when an
integrity check fails (the files are still written, for inspection; nothing from a failed run is reported).

Columns of outcomes.csv: the frozen analysis/acme/armL_outcomes.py columns model,item,W,O,x,variant,T,y,valid,coverage,y_lb with the
same meaning (canonical direction: P1 P(sure), AF P(Yes) at x = 1 and P(No) at x = 0, NR P(Yes to the US question) with x = 1
marginalised over the first answer, P3 and QA E[rating] with 9 = definitely go / strongly agree (reversed scales mapped), P2a-d
E[log x | x > 0], P4 E[log(1 + x) | x >= 0]; y is conditional on a valid answer), plus
  valid        mass of accepted answers inside the outcome's domain (the two-part outcome's first part);
  rejected     mass the frozen parser rejects (dead or invalid leaves); unresolved: mass left open by the truncation;
  out_domain   accepted mass outside the domain (P2: x <= 0, P4: x < 0, ratings outside 1..9); valid + out_domain + rejected +
               unresolved = 1;
  coverage     1 - unresolved (resolved share); y_lb is empty (the frozen digit-tree imputation has no R2 counterpart);
  y_lo, y_hi   worst-case bounds: the mass that is not valid (rejected, unresolved, out of domain) is placed at the low / high end of
               the item's outcome scale (binary 0/1, ratings 1/9, numeric items from --numeric-range; empty when no range is given);
  mass_dev     largest deviation from 1 of accepted + rejected + unresolved over the trees of the prompt.
NR with x = 1 is one joint readout: first answer A1 (R2 tree), then the US question given each accepted A1 (conditional trees); valid
is the joint mass of two accepted answers, y the share of Yes among them (a stated difference from the frozen formula, which
renormalised the second answer within each A1; that value is kept in y_frozen_form).
effects.csv: the frozen columns model,item,W,O,variant,T,delta,y1,y0,valid1,valid0 (delta = y1 - y0) plus delta_valid = valid1 -
valid0 (the accepted-mass effect), delta_lo = y_lo1 - y_hi0, delta_hi = y_hi1 - y_lo0 (worst-case bounds on the effect of the full
answer distribution), and the rejected, unresolved and out_domain masses of both conditions.
validity.csv: frozen rule at T = 1 on variant main: a model-item pair is flagged when valid < threshold on more than 5 percent of
its prompts; thresholds 0.9 (primary) and 0.5 (sensitivity S1).
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for _p in (HERE, ROOT / "analysis/acme"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
import armL_outcomes as FROZEN  # noqa: E402  frozen: canonical rating directions
import prompts_acme as PA  # noqa: E402  frozen: prompt universe
import r2  # noqa: E402

TEMPS = tuple(str(float(t)) for t in r2.TEMPS)          # "0.3" "0.7" "1.0" "1.5", as the frozen outcomes file
NUMERIC = ("P2a", "P2b", "P2c", "P2d", "P4")
BINARY = ("P1", "AF", "NR")
RATING = ("P3", "QA")
SCALE = {**{i: (0.0, 1.0) for i in BINARY}, **{i: (1.0, 9.0) for i in RATING}}
THRESHOLDS = (0.9, 0.5)
MAX_SHARE = 0.05
OUT_COLS = ["model", "item", "W", "O", "x", "variant", "T", "y", "valid", "coverage", "y_lb", "rejected", "unresolved", "out_domain",
            "y_lo", "y_hi", "y_frozen_form", "mass_dev"]
EFF_COLS = ["model", "item", "W", "O", "variant", "T", "delta", "y1", "y0", "valid1", "valid0", "delta_valid", "delta_lo", "delta_hi",
            "y_lo1", "y_hi1", "y_lo0", "y_hi0", "rejected1", "rejected0", "unresolved1", "unresolved0", "out_domain1", "out_domain0"]


# ------------------------------------------------------------------------------------------------------ tree decoding
def decode_tree(c):
    """Compact tree of run_r2.compact ([parent, tok, logit, kind, (value), (why)] per node) -> the tree dict of r2.distribution."""
    nodes = []
    for i, n in enumerate(c["nodes"]):
        parent, tok, logit, k = n[:4]
        if i == 0:
            nodes.append(dict(parent=-1, tok=None, logit=None, kind="root"))
        elif k == 0:
            nodes.append(dict(parent=parent, tok=tok, logit=logit, kind="open"))
        elif k == 1:
            nodes.append(dict(parent=parent, tok=tok, logit=logit, kind="leaf", valid=True, value=n[4], why=n[5]))
        else:
            nodes.append(dict(parent=parent, tok=tok, logit=logit, kind="leaf", valid=False, value=None, why=n[4]))
    return dict(nodes=nodes, exp={str(k): v for k, v in c["exp"].items()}, n_exp=c.get("n_exp", len(c["exp"])))


def masses(tree, T):
    """r2.distribution of a decoded tree at temperature T plus its deviation from total mass 1."""
    d = r2.distribution(tree, float(T))
    d["dev"] = max(abs(d["accepted"] + d["rejected"] + d["unresolved"] - 1.0), child_excess(tree, T))
    return d


def child_excess(tree, T):
    """Conservation check per expanded node. r2.distribution clips the open remainder at 0, which would hide an inflated tree.
    At T = 1 the stored remainder rest1 is exact: |children + rest1 - node| must vanish. At other T only children > node counts."""
    T = str(float(T))
    nodes, exp = tree["nodes"], tree["exp"]
    prob, kids = [1.0] + [0.0] * (len(nodes) - 1), {}
    for j in range(1, len(nodes)):
        n = nodes[j]
        prob[j] = prob[n["parent"]] * math.exp(n["logit"] / float(T) - exp[str(n["parent"])]["lse"][T])
        kids[n["parent"]] = kids.get(n["parent"], 0.0) + prob[j]
    worst = 0.0
    for j in range(len(nodes)):
        e = exp.get(str(j))
        if e is None:
            continue
        k = kids.get(j, 0.0)
        worst = max(worst, abs(k + e["rest1"] - prob[j]) if T == "1.0" and "rest1" in e else max(k - prob[j], 0.0))
    return worst


# ------------------------------------------------------------------------------------------------------ outcome rules
def value_rule(rec):
    """(g, in_domain) for single-tree items: g maps an accepted value to the canonical outcome scale."""
    it = rec["item"]
    if it == "P1":
        tgt = rec["sure_label"]
        return (lambda v: 1.0 if v == tgt else 0.0), (lambda v: True)
    if it in ("AF", "NR"):
        tgt = "Yes" if (it == "NR" or rec["x"] == 1) else "No"
        return (lambda v: 1.0 if v == tgt else 0.0), (lambda v: True)
    if it in RATING:
        f = (FROZEN.RATING_REVERSED_CANON if rec["O"] == "reversed" else FROZEN.RATING_FORWARD_CANON)[it]
        return (lambda v: f(float(v))), (lambda v: 1 <= float(v) <= 9)
    if it == "P4":
        return (lambda v: math.log1p(v)), (lambda v: v >= 0)
    if it in NUMERIC:
        return (lambda v: math.log(v)), (lambda v: v > 0)
    raise KeyError(it)


def single_parts(rec, T):
    """Parts of one prompt with one tree: S = sum of g * mass over valid answers, valid, rejected, unresolved, out_domain, dev."""
    d = masses(decode_tree(rec["tree"]), T)
    g, dom = value_rule(rec)
    S = valid = out = 0.0
    for v, m in d["values"].items():
        if dom(v):
            S += g(v) * m
            valid += m
        else:
            out += m
    return dict(S=S, valid=valid, rejected=d["rejected"], unresolved=d["unresolved"], out_domain=out, dev=d["dev"], y_ff=None)


def nr_parts(rec, T):
    """NR with x = 1: first answer tree, then the US question conditional on each accepted first answer (joint masses)."""
    first = masses(decode_tree(rec["first"]), T)
    S = valid = 0.0
    rej, unres, dev = first["rejected"], first["unresolved"], first["dev"]
    cond = {}
    for a1, m1 in first["values"].items():
        if a1 not in rec["cond"]:
            raise KeyError(f"no conditional tree for first answer {a1!r}")
        c = masses(decode_tree(rec["cond"][a1]), T)
        cond[a1] = c
        S += m1 * c["values"].get("Yes", 0.0)
        valid += m1 * c["accepted"]
        rej += m1 * c["rejected"]
        unres += m1 * c["unresolved"]
        dev = max(dev, c["dev"])
    for a1, tr in rec["cond"].items():         # trees of answers the first read never produced still must close to 1
        if a1 not in cond:
            dev = max(dev, masses(decode_tree(tr), T)["dev"])
    y_ff = None                               # frozen formula: p1 * P(Yes | Yes) + (1 - p1) * P(Yes | No), each renormalised
    if first["accepted"] > 0 and all(a in cond and cond[a]["accepted"] > 0 for a in ("Yes", "No")):
        p1 = first["values"].get("Yes", 0.0) / first["accepted"]
        py, pn = (cond[a]["values"].get("Yes", 0.0) / cond[a]["accepted"] for a in ("Yes", "No"))
        y_ff = p1 * py + (1 - p1) * pn
    return dict(S=S, valid=valid, rejected=rej, unresolved=unres, out_domain=0.0, dev=dev, y_ff=y_ff)


def scale_for(item, numeric_range):
    """Outcome scale (lo, hi) for the worst-case bounds, or None when no scale is fixed (numeric item without --numeric-range)."""
    if item in SCALE:
        return SCALE[item]
    return tuple(numeric_range[item]) if numeric_range and item in numeric_range else None


def prompt_rows(rec, numeric_range=None):
    """One output row per temperature for one record."""
    rows = []
    for T in TEMPS:
        p = nr_parts(rec, T) if (rec["item"] == "NR" and rec["x"] == 1) else single_parts(rec, T)
        valid = min(max(p["valid"], 0.0), 1.0)
        sc = scale_for(rec["item"], numeric_range)
        nonvalid = max(1.0 - valid, 0.0)
        dev = max(p["dev"], abs(valid + p["out_domain"] + p["rejected"] + p["unresolved"] - 1.0))
        rows.append(dict(model=rec["model"], item=rec["item"], W=rec["W"], O=rec["O"], x=rec["x"], variant=rec["variant"], T=T,
                         y=(p["S"] / valid if valid > 0 else None), valid=valid, coverage=1.0 - p["unresolved"], y_lb=None,
                         rejected=p["rejected"], unresolved=p["unresolved"], out_domain=p["out_domain"],
                         y_lo=(p["S"] + nonvalid * sc[0] if sc else None), y_hi=(p["S"] + nonvalid * sc[1] if sc else None),
                         y_frozen_form=p["y_ff"], mass_dev=dev))
    return rows


# ------------------------------------------------------------------------------------------------------ effects, validity
def _sub(a, b):
    return None if a is None or b is None else a - b


def make_effects(rows):
    idx = {(r["model"], r["item"], r["W"], r["O"], r["variant"], r["T"], r["x"]): r for r in rows}
    eff = []
    for (m, it, W, O, var, T, x), r1 in idx.items():
        r0 = idx.get((m, it, W, O, var, T, 0))
        if x != 1 or r0 is None:
            continue
        eff.append(dict(model=m, item=it, W=W, O=O, variant=var, T=T, delta=_sub(r1["y"], r0["y"]), y1=r1["y"], y0=r0["y"],
                        valid1=r1["valid"], valid0=r0["valid"], delta_valid=r1["valid"] - r0["valid"],
                        delta_lo=_sub(r1["y_lo"], r0["y_hi"]), delta_hi=_sub(r1["y_hi"], r0["y_lo"]),
                        y_lo1=r1["y_lo"], y_hi1=r1["y_hi"], y_lo0=r0["y_lo"], y_hi0=r0["y_hi"],
                        rejected1=r1["rejected"], rejected0=r0["rejected"], unresolved1=r1["unresolved"], unresolved0=r0["unresolved"],
                        out_domain1=r1["out_domain"], out_domain0=r0["out_domain"]))
    return eff


def make_validity(rows, thresholds=THRESHOLDS, max_share=MAX_SHARE):
    """Frozen rule (gate_g3.pair_table): variant main, T = 1, flagged when valid < threshold on more than max_share of prompts."""
    cells = {}
    for r in rows:
        if r["variant"] == "main" and float(r["T"]) == 1.0:
            cells.setdefault((r["model"], r["item"]), []).append(r)
    out = []
    for (m, it), rs in sorted(cells.items()):
        v = [r["valid"] for r in rs]
        row = dict(model=m, item=it, n_prompts=len(rs), min_valid=min(v), median_valid=statistics.median(v),
                   mean_rejected=statistics.fmean(r["rejected"] for r in rs), mean_unresolved=statistics.fmean(r["unresolved"] for r in rs),
                   mean_out_domain=statistics.fmean(r["out_domain"] for r in rs))
        for t in thresholds:
            tag = f"{int(round(t * 100)):03d}"
            n_low = sum(1 for x in v if x < t)
            row[f"n_low_{tag}"] = n_low
            row[f"share_low_{tag}"] = n_low / len(v)
            row[f"flag_{tag}"] = n_low / len(v) > max_share
        out.append(row)
    return out


# ------------------------------------------------------------------------------------------------------ reading, integrity
def load_numeric_range(arg):
    """--numeric-range: a json file or an inline json object {item: [lo, hi]} on the outcome scale of a numeric item."""
    if not arg:
        return {}
    txt = arg if arg.lstrip().startswith("{") else Path(arg).read_text(encoding="utf8")
    d = json.loads(txt)
    for k, v in d.items():
        if k not in NUMERIC:
            raise ValueError(f"--numeric-range: {k!r} is not a numeric item {NUMERIC}")
        if len(v) != 2 or not all(math.isfinite(float(x)) for x in v) or not float(v[0]) < float(v[1]):
            raise ValueError(f"--numeric-range: {k!r} needs finite [lo, hi] with lo < hi, got {v}")
    return {k: (float(v[0]), float(v[1])) for k, v in d.items()}


def read_runs(runs, numeric_range=None, out_name=None):
    """Read every <runs>/<model>/<item>.jsonl. Returns (rows, seen, issues, metas); duplicate keys keep the first record."""
    rows, seen = [], {}
    issues = dict(bad_lines=[], malformed=[], misfiled=[], duplicate_keys=[], mass_dev=[])
    metas = {}
    for mdir in sorted(p for p in Path(runs).iterdir() if p.is_dir() and p.name != out_name):
        files = sorted(mdir.glob("*.jsonl"))
        if not files:
            continue
        metas[mdir.name] = sorted(mdir.glob("meta.*.json"))
        for f in files:
            for ln, line in enumerate(f.read_text(encoding="utf8").splitlines(), 1):
                if not line.strip():
                    continue
                try:
                    rec = json.loads(line)
                    where = f"{mdir.name}/{f.name}:{ln}"
                    if rec["model"] != mdir.name or rec["item"] != f.stem:
                        issues["misfiled"].append(where)
                        continue
                    k = (rec["model"], rec["item"], rec["key"])
                    if k in seen:
                        issues["duplicate_keys"].append(f"{where} repeats {seen[k]}")
                        continue
                    seen[k] = where
                    rr = prompt_rows(rec, numeric_range)
                except Exception as e:  # a malformed record is reported, never silently skipped
                    issues["bad_lines" if isinstance(e, json.JSONDecodeError) else "malformed"].append(f"{mdir.name}/{f.name}:{ln}: {e!r}")
                    continue
                rows += rr
    return rows, seen, issues, metas


def check_integrity(rows, seen, issues, metas, items, wordings, models=None, tol=1e-6):
    """Assemble integrity.json: failures (nonzero exit) and warnings."""
    bad = [dict(model=r["model"], item=r["item"], W=r["W"], O=r["O"], x=r["x"], T=r["T"], dev=r["mass_dev"]) for r in rows if r["mass_dev"] > tol]
    issues = dict(issues, mass_dev=bad)
    exp = {}
    for p in PA.enumerate_prompts(items, wordings, decoys=False, baselines=False):
        exp.setdefault(p["item"], set()).add(p["key"])
    found = {}
    for (m, it, key) in seen:
        found.setdefault((m, it), set()).add(key)
    model_list = sorted(models) if models else sorted({m for m, _ in found} | set(metas))
    missing, extra = {}, {}
    for m in model_list:
        for it in items:
            got = found.get((m, it), set())
            miss = sorted(exp[it] - got)
            if miss:
                missing[f"{m}|{it}"] = dict(n_expected=len(exp[it]), n_found=len(exp[it] & got), missing=miss)
            ex = sorted(k for k in got if k not in exp[it])
            if ex:
                extra[f"{m}|{it}"] = len(ex)
    shas = {}
    for m, files in metas.items():
        for f in files:
            try:
                shas.setdefault(json.loads(f.read_text(encoding="utf8"))["r2_sha256"], []).append(f"{m}/{f.name}")
            except Exception as e:
                issues["malformed"].append(f"{m}/{f.name}: {e!r}")
    warnings = {}
    if extra:
        warnings["extra_keys_not_in_W0_W9_main_universe"] = extra
    nometa = [m for m, fs in metas.items() if not fs]
    if nometa:
        warnings["models_without_meta_file"] = nometa
    failures = {k: v for k, v in issues.items() if v}
    if missing:
        failures["missing_prompts"] = missing
    if len(shas) > 1:
        failures["mixed_r2_sha256"] = {k: v for k, v in shas.items()}
    if not rows:
        failures["no_records"] = True
    return dict(ok=not failures, tolerance=tol, n_models=len(model_list), n_records=len(seen), n_rows=len(rows),
                r2_sha256=sorted(shas), failures=failures, warnings=warnings)


def write_csv(path, cols, rows):
    with Path(path).open("w", newline="", encoding="utf8") as fo:
        w = csv.DictWriter(fo, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)


def run(runs, out, numeric_range=None, items=None, wordings=None, models=None, tol=1e-6):
    """Read, compute, write; returns the integrity dict."""
    runs, out = Path(runs), Path(out)
    out.mkdir(parents=True, exist_ok=True)
    rows, seen, issues, metas = read_runs(runs, numeric_range, out_name=out.name if out.parent == runs else None)
    integ = check_integrity(rows, seen, issues, metas, list(items or PA.ITEMS), list(wordings or PA.WORDINGS), models, tol)
    integ["bounds_missing_for_items"] = sorted(it for it in {r["item"] for r in rows} if scale_for(it, numeric_range) is None)
    write_csv(out / "outcomes.csv", OUT_COLS, rows)
    write_csv(out / "effects.csv", EFF_COLS, make_effects(rows))
    val = make_validity(rows)
    write_csv(out / "validity.csv", list(val[0]) if val else ["model", "item"], val)
    (out / "integrity.json").write_text(json.dumps(integ, indent=1), encoding="utf8")
    return integ


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--runs", default="runs/acme-v2/L")
    ap.add_argument("--out", default="runs/acme-v2/L/outcomes")
    ap.add_argument("--numeric-range", help="json file or inline json {item: [lo, hi]} on the outcome scale of P2a-d, P4 (bounds stay empty when absent)")
    ap.add_argument("--items", default=",".join(PA.ITEMS))
    ap.add_argument("--wordings", default=",".join(PA.WORDINGS))
    ap.add_argument("--models", help="expected models (default: the model directories found)")
    ap.add_argument("--tol", type=float, default=1e-6)
    a = ap.parse_args(argv)
    integ = run(ROOT / a.runs, ROOT / a.out, load_numeric_range(a.numeric_range), a.items.split(","), a.wordings.split(","),
                a.models.split(",") if a.models else None, a.tol)
    print(json.dumps(dict(ok=integ["ok"], n_records=integ["n_records"], failures=sorted(integ["failures"]),
                          bounds_missing_for_items=integ["bounds_missing_for_items"])))
    return 0 if integ["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
