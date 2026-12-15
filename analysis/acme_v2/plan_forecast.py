"""CRP-S14 (2026-11-23) plan evidence, CPU only, reads existing Arm S samples (no Arm L outcome is recomputed).

    .venv/Scripts/python.exe -I analysis/acme_v2/plan_forecast.py   -> runs/acme-v2/plan/{openings.csv,g3_forecast.json}

1. openings.csv: per (model, numeric item), share of Arm S F0 answers (T 0.7 and 1.0, non-greedy) whose first non-space
   character is not a digit, and the four most common two-word openings.
2. g3_forecast.json: G3 recomputed with Arm S parse validity (frozen analysis/pilot/parsers.py, field `valid`) in place of
   Arm L valid mass: per (model, item, W, O, x) cell at T = 1.0, share of valid parses; pair excluded when more than 5 percent
   of cells fall below the threshold (0.9 frozen, 0.8, 0.5 = frozen sensitivity S1). Arm S covers W0-W3 only and has about 50
   samples per cell, so this is a forecast of a parser-aligned readout, not a gate result.
"""
import collections, csv, json
from pathlib import Path

R = Path("runs"); OUT = R / "acme-v2" / "plan"; OUT.mkdir(parents=True, exist_ok=True)
NEW = {"AF", "QA", "NR"}
ITEMS = ["P1", "P2a", "P2b", "P2c", "P2d", "P3", "P4", "AF", "QA", "NR"]
NUMERIC = ["P2a", "P2b", "P2c", "P2d", "P4"]
MODELS = [l.split(":")[0].strip() for l in open("analysis/acme/models.yaml", encoding="utf8")
          if l.startswith("  ") and ":" in l and not l.strip().startswith("#") and "nf4ctl" not in l]


def src(m, it):
    if it in NEW:
        return R / "acme-S" / m / f"{it}.S3.jsonl"
    p = R / "acme-S1" / m / f"{it}.jsonl"
    return p if p.exists() else R / "pilot" / m / f"{it}.jsonl"


def rows(m, it, temps):
    for line in src(m, it).open(encoding="utf8"):
        r = json.loads(line)
        if not r.get("greedy") and r.get("F") == "F0" and float(r["T"]) in temps:
            yield r


with (OUT / "openings.csv").open("w", newline="", encoding="utf8") as fo:
    w = csv.writer(fo)
    w.writerow(["model", "item", "n", "share_nondigit_start", "top_openings"])
    for m in MODELS:
        for it in NUMERIC:
            n = nd = 0
            c = collections.Counter()
            for r in rows(m, it, (0.7, 1.0)):
                n += 1
                s = r["raw"].lstrip()
                if s[:1].isdigit():
                    nd += 1
                else:
                    c[" ".join(s.split()[:2])[:30]] += 1
            w.writerow([m, it, n, round(1 - nd / n, 4), json.dumps(c.most_common(4), ensure_ascii=False)])

cells = {}
for m in MODELS:
    for it in ITEMS:
        cc = collections.defaultdict(lambda: [0, 0])
        for r in rows(m, it, (1.0,)):
            k = (r["W"], r.get("O"), r.get("x"))
            cc[k][0] += 1
            cc[k][1] += bool(r.get("valid"))
        cells[(m, it)] = [v / n for n, v in cc.values()]
out = {}
for thr in (0.9, 0.8, 0.5):
    excl = sorted(f"{m}|{it}" for (m, it), sh in cells.items() if sum(s < thr for s in sh) / len(sh) > 0.05)
    ok = lambda m, it: f"{m}|{it}" not in excl
    out[str(thr)] = dict(n_excluded=len(excl), excluded=excl,
                         models_valid_ge8=sum(sum(ok(m, it) for it in ITEMS) >= 8 for m in MODELS),
                         items_valid_ge10=sum(sum(ok(m, it) for m in MODELS) >= 10 for it in ITEMS),
                         valid_models_per_item={it: sum(ok(m, it) for m in MODELS) for it in ITEMS},
                         g3_pass=None)
    o = out[str(thr)]
    o["g3_pass"] = o["models_valid_ge8"] >= 10 and o["items_valid_ge10"] >= 8
(OUT / "g3_forecast.json").write_text(json.dumps(out, indent=1), encoding="utf8")
print({k: (v["models_valid_ge8"], v["items_valid_ge10"], v["g3_pass"]) for k, v in out.items()})
