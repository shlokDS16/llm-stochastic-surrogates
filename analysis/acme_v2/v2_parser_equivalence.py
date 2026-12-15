"""V2 (CRP-S14, 2026-11-23): R2's closing logic against the frozen Arm S parser on every Arm S F0 answer (CPU, tokenizers only).

    .venv/Scripts/python.exe -I analysis/acme_v2/v2_parser_equivalence.py [--models m1,m2] [--noncanon 0.2]
    -> runs/acme-v2/V2/<model>.json (resumable per model), runs/acme-v2/V2/summary.csv, hedges.csv, verdict.json

For each answer string x (field `raw`, NR also `first_answer`): the frozen parser's verdict on x is the target. The string is
tokenised with the model's own tokenizer (canonical path) and, for a random share, split at random character positions and
tokenised piecewise (a non-canonical path with the same decoded text). Along each path R2's rules are applied exactly as in
r2.expand: a prefix that is not viable closes as rejected; a prefix for which Grammar.decided is true closes with the parser
result of that prefix; otherwise the full string is read at end of turn (or at the horizon H). Agreement = R2's result equals
the parser's result on the full string. Rule fixed now (plan section 7, F4): every (model, item) cell with >= 100 strings needs
agreement >= 0.99 on canonical and non-canonical paths, and every disagreement is listed. Also counted: the approximate
viability pre-check (token texts) against exact decoding, the stated choice-prose deviation, and (hedges.csv) for numeric
items the share of answers that do not start with a digit, split into parser-accepted (hedged or word numbers) and rejected.
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "analysis/acme"))
import r2  # noqa: E402

OUT = ROOT / "runs/acme-v2/V2"
NEW = {"AF", "QA", "NR"}
ITEMS = ["P1", "P2a", "P2b", "P2c", "P2d", "P3", "P4", "AF", "QA", "NR"]
KIND = dict(P1="choice", P2a="number", P2b="number", P2c="number", P2d="number", P4="number", P3="rating", QA="rating",
            AF="yesno", NR="yesno")


def models():
    import yaml
    m = yaml.safe_load((ROOT / "analysis/acme/models.yaml").read_text(encoding="utf8"))["models"]
    return {k: v for k, v in m.items() if not v.get("control")}


def sources(m, it):
    if it in NEW:
        return [ROOT / "runs/acme-S" / m / f"{it}.S3.jsonl"]
    p = ROOT / "runs/acme-S1" / m / f"{it}.jsonl"
    return [p if p.exists() else ROOT / "runs/pilot" / m / f"{it}.jsonl"]


def walk(g, ids, decode, H):
    """R2's result for one token path (None if the path is longer than H after re-tokenisation)."""
    L = len(ids)
    for k in range(1, min(L, H) + 1):
        s = decode(ids[:k])
        if not g.viable(s):
            return (False, None), "dead", k
        if k == H:
            return g.oracle(s), "horizon", k
        if k < L and g.decided(s):
            return g.oracle(s), "decided", k
    return g.oracle(decode(ids)), "eos", L


def piecewise(tok, x, rng):
    cuts = sorted(rng.sample(range(1, len(x)), min(len(x) - 1, rng.randint(1, 4)))) if len(x) > 1 else []
    ids, a = [], 0
    for c in cuts + [len(x)]:
        ids += tok(x[a:c], add_special_tokens=False)["input_ids"]
        a = c
    return ids


def run_model(name, cfg, frac_nc, seed=20261123):
    from transformers import AutoTokenizer
    tok = AutoTokenizer.from_pretrained(ROOT / cfg["path"])
    dec = lambda ids: tok.decode(ids, skip_special_tokens=True)
    rng = random.Random(f"{seed}|{name}")
    res = dict(model=name, cells={}, disagreements=[], hedges={})
    gcache = {}

    def grammar(kind, labels):
        key = (kind, tuple(labels or ("A", "B")) if kind == "choice" else None)
        if key not in gcache:
            gcache[key] = r2.Grammar(kind, list(key[1]) if key[1] else None)
        return gcache[key]
    for it in ITEMS:
        c = dict(n=0, agree=0, n_nc=0, agree_nc=0, retok_changed=0, too_long=0, record_mismatch=0, prose_dev=0, close={})
        hd = dict(n=0, nondigit=0, nondigit_accepted=0)
        for src in sources(name, it):
            if not src.exists():
                continue
            for line in src.open(encoding="utf8"):
                r = json.loads(line)
                if r.get("F") != "F0":
                    continue
                texts = [(r.get("raw"), r.get("labels"))]
                if it == "NR" and r.get("first_answer") is not None:
                    texts.append((r["first_answer"], None))
                for x, labels in texts:
                    if x is None:
                        continue
                    g = grammar(KIND[it], labels)
                    target_frozen = g._oracle(x) if KIND[it] != "choice" else None
                    ids = tok(x, add_special_tokens=False)["input_ids"]
                    xd = dec(ids)
                    if xd != x:
                        c["retok_changed"] += 1
                    target = g.oracle(xd)
                    if KIND[it] == "choice":
                        import parsers as P
                        fr = P.parse_choice(xd, labels or ["A", "B"], "F0")
                        if fr["valid"] and not target[0]:
                            c["prose_dev"] += 1
                    elif x == r.get("raw") and "valid" in r and bool(r["valid"]) != target_frozen[0]:
                        c["record_mismatch"] += 1
                    if KIND[it] == "number" and x == r.get("raw"):
                        hd["n"] += 1
                        if not x.lstrip()[:1].isdigit():
                            hd["nondigit"] += 1
                            hd["nondigit_accepted"] += target[0]
                    if len(ids) > r2.H_F0:
                        c["too_long"] += 1
                        continue
                    got, why, k = walk(g, ids, dec, r2.H_F0)
                    c["n"] += 1
                    c["close"][why] = c["close"].get(why, 0) + 1
                    if got == target:
                        c["agree"] += 1
                    elif len(res["disagreements"]) < 400:
                        res["disagreements"].append(dict(item=it, path="canonical", x=xd, r2=list(got), parser=list(target), why=why, k=k))
                    if rng.random() < frac_nc:
                        ids2 = piecewise(tok, xd, rng)
                        if dec(ids2) == xd and ids2 != ids and len(ids2) <= r2.H_F0:
                            got2, why2, k2 = walk(g, ids2, dec, r2.H_F0)
                            c["n_nc"] += 1
                            if got2 == target:
                                c["agree_nc"] += 1
                            elif len(res["disagreements"]) < 400:
                                res["disagreements"].append(dict(item=it, path="noncanonical", x=xd, r2=list(got2), parser=list(target), why=why2, k=k2))
        res["cells"][it] = c
        if hd["n"]:
            res["hedges"][it] = hd
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models")
    ap.add_argument("--noncanon", type=float, default=0.2)
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    ms = models()
    names = a.models.split(",") if a.models else list(ms)
    for n in names:
        f = OUT / f"{n}.json"
        if f.exists():
            continue
        t0 = time.time()
        res = run_model(n, ms[n], a.noncanon)
        res["seconds"] = round(time.time() - t0, 1)
        f.write_text(json.dumps(res, indent=1, ensure_ascii=False, default=str), encoding="utf8")
        print(n, res["seconds"], "s", flush=True)
    rows, hrows, fails = [], [], []
    for n in ms:
        f = OUT / f"{n}.json"
        if not f.exists():
            continue
        res = json.loads(f.read_text(encoding="utf8"))
        for it, c in res["cells"].items():
            ag = c["agree"] / c["n"] if c["n"] else None
            agn = c["agree_nc"] / c["n_nc"] if c["n_nc"] else None
            rows.append(dict(model=n, item=it, n=c["n"], agreement=ag, n_noncanon=c["n_nc"], agreement_noncanon=agn,
                             retok_changed=c["retok_changed"], too_long=c["too_long"], record_mismatch=c["record_mismatch"],
                             prose_deviation=c["prose_dev"], closes=json.dumps(c["close"])))
            if c["n"] >= 100 and (ag < 0.99 or (c["n_nc"] >= 100 and agn < 0.99)):
                fails.append(f"{n}|{it}")
        for it, h in res["hedges"].items():
            hrows.append(dict(model=n, item=it, n=h["n"], share_nondigit_start=h["nondigit"] / h["n"],
                              share_nondigit_parser_accepted=h["nondigit_accepted"] / h["n"],
                              share_nondigit_rejected=(h["nondigit"] - h["nondigit_accepted"]) / h["n"]))
    for name, rr in (("summary.csv", rows), ("hedges.csv", hrows)):
        if rr:
            with (OUT / name).open("w", newline="", encoding="utf8") as fo:
                w = csv.DictWriter(fo, fieldnames=list(rr[0]))
                w.writeheader()
                w.writerows(rr)
    tot = sum(r["n"] for r in rows)
    agree = sum(r["agreement"] * r["n"] for r in rows if r["n"])
    v = dict(rule="every cell with n >= 100: agreement >= 0.99 (canonical and non-canonical)", n_strings=tot,
             overall_agreement=agree / tot if tot else None, failing_cells=fails, models_done=len({r["model"] for r in rows}),
             verdict="PASS" if rows and not fails else "FAIL")
    (OUT / "verdict.json").write_text(json.dumps(v, indent=1), encoding="utf8")
    print(json.dumps(v))


if __name__ == "__main__":
    main()
