"""R2 readout of the frozen prompt universe for one model on the GPU (CRP-S14, exploratory; EXPLORATORY-acme-v2.md).

    .venv/Scripts/python.exe -I analysis/acme_v2/run_r2.py --model qwen2.5-0.5b-instruct [--items P2b] [--wordings W0,W1]
                                                       [--out runs/acme-v2/L] [--limit N]

Same prompts as Arm L (frozen prompts_acme.py and MANIFEST checks; decoys and P2 baselines off by default), same model loading
and fp32 output layer (frozen scoring.py), readout analysis/acme_v2/r2.py. One process per model. Output
<out>/<model>/<item>.jsonl: one record per prompt key, appended and flushed per chunk only after every tree in the chunk is
complete; keys already written are skipped, so a crash loses at most one chunk (resumable). Before each chunk: a file
<out>/STOP stops the run cleanly; available RAM under 6 GB pauses it (checked every 60 s).
NR with x = 1 (two turns): the first answer is read by R2; the second question is read conditional on each accepted first
answer, with the assistant turn holding the bare label as in the frozen run_armL.py. Stated deviation: Arm S conditions on
the sampled first-answer text (run_armS.py), so hedged first answers ('Yes, I think ...') differ in context.
Node storage per tree: [parent, token, logit, kind] with kind 0 open, 1 accepted leaf, 2 rejected leaf, plus value for
accepted leaves; expanded nodes keep their per-temperature log-sum-exp.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "analysis/acme"))
import prompts_acme as PA  # noqa: E402  frozen
import r2  # noqa: E402
import scoring  # noqa: E402  frozen

CHUNK = 16
KIND = dict(choice="choice", yesno="yesno", yesno2="yesno", rating="rating", number="number")


def compact(tr):
    nodes = []
    for n in tr["nodes"]:
        k = 0 if n["kind"] in ("open", "root") else (1 if n.get("valid") else 2)
        nodes.append([n["parent"], n["tok"], n["logit"], k] + ([n["value"]] if k == 1 else []) + ([n["why"]] if k else []))
    return dict(nodes=nodes, exp=tr["exp"], n_exp=tr["n_exp"])


def messages(pr, a1=None):
    msgs = [{"role": "system", "content": pr["system"]}]
    for role, text in pr["turns"]:
        msgs.append({"role": role, "content": text.replace("{A1}", a1) if a1 else text})
    return msgs


def arm_s_eos(model, tok):
    """The end-of-turn ids Arm S stopped on (same rule as analysis/pilot/run_pilot.py eos_ids, copied, not imported)."""
    ids = set()
    gc = model.generation_config.eos_token_id
    if gc is not None:
        ids |= set(gc if isinstance(gc, (list, tuple)) else [gc])
    if tok.eos_token_id is not None:
        ids.add(tok.eos_token_id)
    for t in ("<|im_end|>", "<|end_of_text|>", "<|endoftext|>", "<|eot_id|>", "<end_of_turn>"):
        i = tok.convert_tokens_to_ids(t)
        if isinstance(i, int) and i >= 0 and i != tok.unk_token_id:
            ids.add(i)
    return ids


def wait_ram(stop, need=6.0):
    """Pause while available RAM < need GB (8 at start, the project rule; 6 while running, as the frozen queue did)."""
    while True:
        if stop.exists():
            sys.exit("STOP file present: stopped cleanly")
        r = scoring.free_ram_gb()
        if r is None or r["avail_phys_gb"] >= need:
            return
        print(f"RAM {r['avail_phys_gb']} GB < {need}: waiting", flush=True)
        time.sleep(60)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--items", default=",".join(PA.ITEMS))
    ap.add_argument("--wordings", default=",".join(PA.WORDINGS))
    ap.add_argument("--decoys", action="store_true")
    ap.add_argument("--baselines", action="store_true")
    ap.add_argument("--out", default="runs/acme-v2/L")
    ap.add_argument("--limit", type=int, help="first N prompts per item (timing pilot)")
    a = ap.parse_args()
    import importlib.util
    for name, path in (("pm_acme", ROOT / "analysis/acme/prompt_manifest.py"), ("pm_pilot", ROOT / "analysis/pilot/prompt_manifest.py")):
        spec = importlib.util.spec_from_file_location(name, path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        bad = mod.verify()
        if bad:
            sys.exit(f"{name}: prompt files changed after freezing: {bad}")
    m = yaml.safe_load((ROOT / "analysis/acme/models.yaml").read_text(encoding="utf8"))["models"][a.model]
    common = PA.load_common()
    out = ROOT / a.out / a.model
    out.mkdir(parents=True, exist_ok=True)
    stop = ROOT / a.out / "STOP"
    items = a.items.split(",")
    allp = [p for p in PA.enumerate_prompts(items, a.wordings.split(","), decoys=a.decoys, baselines=a.baselines) if p["item"] in items]

    wait_ram(stop, need=8.0)
    import torch
    import transformers
    t0 = time.time()
    model, tok = scoring.load(m)
    V = model.get_output_embeddings().weight.shape[0]
    texts = scoring.token_texts(tok, V)
    eos = arm_s_eos(model, tok) | {scoring.end_of_turn_id(tok)}
    eos = sorted(eos)
    fwd = lambda id_lists: scoring._forward(model, tok, id_lists, keep=1)[:, -1, :]
    dec = lambda ids: tok.decode(ids, skip_special_tokens=True)
    bs = int(m.get("tree_bs", 32))
    meta = dict(model=a.model, repo=m["repo"], revision=m["revision"], quant=m["quant"], torch=torch.__version__,
                transformers=transformers.__version__, gpu=torch.cuda.get_device_name(0), load_seconds=round(time.time() - t0, 1),
                git_sha=subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip(),
                r2_sha256=hashlib.sha256((HERE / "r2.py").read_bytes()).hexdigest(), eos=eos, H=r2.H_F0, temps=list(r2.TEMPS),
                started=time.strftime("%Y-%m-%dT%H:%M:%S"), ram_after_load=scoring.free_ram_gb())
    (out / f"meta.{time.strftime('%Y%m%dT%H%M%S')}.json").write_text(json.dumps(meta, indent=1), encoding="utf8")

    def read(rendered_list, grammars):
        ids = [tok(r, add_special_tokens=False)["input_ids"] for r in rendered_list]
        return r2.expand(ids, fwd, dec, texts, grammars, eos, batch=bs)

    for item in items:
        f = out / f"{item}.jsonl"
        done = set()
        if f.exists():
            raw = f.read_bytes()
            if raw and not raw.endswith(b"\n"):          # a crash mid-write: drop the partial last line before appending
                raw = raw[: raw.rfind(b"\n") + 1]
                f.write_bytes(raw)
            done = {json.loads(l)["key"] for l in raw.decode("utf8").splitlines() if l.strip()}
        todo = [p for p in allp if p["item"] == item and p["key"] not in done]
        if a.limit:
            todo = todo[: max(a.limit - len(done), 0)]
        print(f"{a.model} {item}: {len(todo)} to do, {len(done)} done", flush=True)
        ti = time.time()
        with f.open("a", encoding="utf8") as fo:
            for s in range(0, len(todo), CHUNK):
                wait_ram(stop)
                recs, jobs = [], []          # jobs: (rec, slot, rendered, grammar)
                for p in todo[s:s + CHUNK]:
                    pr = PA.build_from(p, common)
                    g = r2.Grammar(KIND[pr["readout"]], pr["labels"]) if pr["readout"] == "choice" else r2.Grammar(KIND[pr["readout"]])
                    rec = dict(key=p["key"], model=a.model, item=item, W=p["W"], O=p["O"], x=p["x"], variant=p["variant"],
                               readout=pr["readout"], labels=pr["labels"], sure_label=pr["sure_label"])
                    if pr["readout"] == "yesno2" and p["x"] == 1:
                        r1 = scoring.render(tok, pr["system"], pr["turns"][0][1])
                        jobs.append((rec, "first", r1, g))
                        for A1 in pr["labels"]:
                            rr = tok.apply_chat_template(messages(pr, A1), add_generation_prompt=True, tokenize=False)
                            jobs.append((rec, f"cond:{A1}", rr, g))
                    else:
                        rr = tok.apply_chat_template(messages(pr), add_generation_prompt=True, tokenize=False)
                        rec["rendered_sha16"] = hashlib.sha256(rr.encode()).hexdigest()[:16]
                        jobs.append((rec, "tree", rr, g))
                    recs.append(rec)
                trees = read([j[2] for j in jobs], [j[3] for j in jobs])
                for (rec, slot, _, _), tr in zip(jobs, trees):
                    d1 = r2.distribution(tr, 1.0)
                    if slot.startswith("cond:"):
                        rec.setdefault("cond", {})[slot[5:]] = compact(tr)
                    else:
                        rec[slot] = compact(tr)
                    rec.setdefault("summary_T1", {})[slot] = dict(accepted=d1["accepted"], rejected=d1["rejected"], unresolved=d1["unresolved"])
                for rec in recs:
                    fo.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
                fo.flush()
        print(f"{a.model} {item}: {len(todo)} prompts in {time.time() - ti:.1f}s, peak {torch.cuda.max_memory_allocated() / 2 ** 30:.2f} GiB", flush=True)
    print("done", flush=True)


if __name__ == "__main__":
    main()
