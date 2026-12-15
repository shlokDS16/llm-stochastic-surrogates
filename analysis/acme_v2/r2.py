"""R2: parser-aligned full-vocabulary readout (CRP-S14, 2026-11-23; exploratory, research/relaunch/EXPLORATORY-acme-v2.md).

Estimand. For one prompt, the probability (at each analysis temperature) that an F0 answer sampled from the model, cut at the
first end-of-turn token or at the Arm S horizon H (max_new_tokens F0 = 24), is accepted by the FROZEN Arm S parser with value v
(analysis/pilot/parsers.py; analysis/acme/parsers_acme.py for yes/no). One stated deviation: for choices, the frozen parser
also accepts "I would choose Program X" anywhere in the text; R2 accepts it only at the start of the answer (after the frozen
skipped prefix), because a prose match later in the text is not a prefix language. Its share of Arm S answers is measured by V2.
The parser itself is the oracle at every leaf, so a value
is never read by a second rule: '2.7 million' -> 2.7e6, 'Approximately 2,450' -> 2450, 'Three times.' -> 3, '2,000-3,000' invalid.

Computation. Best-first expansion of the answer's token trie. Each expanded node is read from ONE forward row and all of its
children come from that row, so the masses of one prompt add up to exactly 1 (accepted + rejected + unresolved); this replaces
the separate answer-path passes whose logits drifted (Defect 1 of G3G4-FINDINGS.md). A node closes as
  dead     - the text can no longer become an accepted answer (viability regex, partial match; rejected mass),
  decided  - the parser's result is valid and does not change under any probe continuation (number, separator, multiplier,
             range and label continuations; PROBES below), so every extension has that result,
  eos      - the child is an end-of-turn token: the parser reads the text so far,
  horizon  - depth H reached: the parser reads the truncated text, as Arm S did.
Children are stored when within `thresh` nats of the row's best token and above `min_child` absolute probability; the mass of
the other tokens and of open nodes left unexpanded is unresolved and is reported (it enters the worst-case bounds downstream).
Stopping constants are those of the frozen digit tree (A-L2) except that the 1 % rule is on the total mass.
Raw logits (fp32 head) and per-temperature log-sum-exp are stored, so the tree's distribution is exact at every temperature.
Frozen modules are imported, never edited.
"""
from __future__ import annotations

import functools
import heapq
import math
import sys
from pathlib import Path

import regex

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for p in (ROOT / "analysis/pilot", ROOT / "analysis/acme"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
import parsers as P          # noqa: E402  frozen
import parsers_acme as PAC   # noqa: E402  frozen

TEMPS = (0.3, 0.7, 1.0, 1.5)
H_F0 = 24                    # analysis/acme/config_S.yaml generation.max_new_tokens.F0
_PFX = P._PREFIX[1:]         # frozen skipped prefix without its '^'
_WORDS = "zero|one|two|three|four|five|six|seven|eight|nine|ten"
_FLAGS = regex.S

_V_NUM = regex.compile(r"(?i:" + _PFX + r")(?:[\$£€]\s*)?(?i:\d|\.\d|(?:" + _WORDS + r")(?![a-z])).*", _FLAGS)
_V_YN = regex.compile(r"(?i:" + _PFX + r")(?i:(?:yes|no)\b).*", _FLAGS)
_CHOOSE = r"(?:i\s+(?:would\s+)?(?:choose|pick|select|go\s+with|prefer|opt\s+for)|choose|pick|select)\s+(?:program\s+)?[a-z]\b"
_V_CH = regex.compile(r"(?i:" + _PFX + r")(?:(?i:program\s+[a-z](?![a-z0-9])).*|[A-Z]\s*(?:[\.\,\:\;\!\)\]\*\"'_\-–—\n].*)?|[a-z]\s*"
                      r"|(?i:" + _CHOOSE + r").*)", _FLAGS)

_V_CH_PROSE0 = regex.compile(r"(?i:" + _PFX + r")(?i:" + _CHOOSE + r")", _FLAGS)

_TRIG = ("k", "thousand", "million", "billion", "m", "to", "and", "or")


def _probes(kind):
    p = [str(d) for d in range(10)] + ["00", "000", "12", "123", ".5", ".0"]
    for sep in (",", "_", " ", "\u2009", "\u202f", "\u00a0"):
        p += [sep + "000", sep + "123", sep + "5"]
    p += [chr(c) for c in range(97, 123)] + [chr(c) for c in range(65, 91)]
    p += [" ", "\n", ".", ",", ")", ":", "!", "*"]
    for w in _TRIG:
        for i in range(len(w)):
            for tail in ("", " 5", "5"):
                p += [w[i:] + tail]
        for tail in ("", " 5", "5"):
            p += [" " + w + tail]
    for d in ("-", "–", "—"):
        p += [d + "5", " " + d + " 5", " " + d + "5", d + " 5"]
    p += [" i", " e", " y"]
    if kind == "choice":
        for L in "ABCDEF":
            p += [" " + L, " Program " + L, " and Program " + L, " or Program " + L, " program " + L, " " + L + ".", L]
    return tuple(dict.fromkeys(p))


class Grammar:
    """Viability, decision and oracle for one readout kind: number | rating | choice | yesno."""

    def __init__(self, kind, labels=None):
        assert kind in ("number", "rating", "choice", "yesno"), kind
        self.kind, self.labels = kind, tuple(labels) if labels else None
        self.vre = {"number": _V_NUM, "rating": _V_NUM, "choice": _V_CH, "yesno": _V_YN}[kind]
        self.probes = _probes(kind)
        self.oracle = functools.lru_cache(maxsize=1 << 20)(self._oracle)
        self.viable = functools.lru_cache(maxsize=1 << 20)(self._viable)

    def _oracle(self, s):
        if self.kind == "number":
            r = P.parse_number(s, "F0", allow_zero=True)
        elif self.kind == "rating":
            r = P.parse_response("rating", s, "F0")
        elif self.kind == "choice":
            r = P.parse_choice(s, list(self.labels), "F0")
            if r["valid"] and r["method"] == "prose" and not _V_CH_PROSE0.match(s.replace("’", "'").strip()):
                return (False, None)     # stated deviation: prose choice only at the start of the answer (EXPLORATORY-acme-v2)
        else:
            r = PAC.parse_yesno(s, "F0")
        return (True, r["value"]) if r["valid"] else (False, None)

    def _viable(self, s):
        t = s.replace("\u2019", "'").lstrip()
        return self.oracle(s)[0] or self.vre.fullmatch(t, partial=True) is not None

    def decided(self, s):
        """True when every continuation of s gets the parser result of s: s is dead, or s is valid and no probe changes it."""
        if not self.viable(s):
            return True
        o = self.oracle(s)
        if not o[0]:
            return False
        return all(self.oracle(s + q) == o for q in self.probes)


def expand(id_lists, forward, decode, texts, grammars, eos_ids, H=H_F0, temps=TEMPS, max_exp=1024, stop_unresolved=0.01,
           min_prob=1e-5, thresh=12.0, min_child=1e-7, batch=32):
    """Best-first trie expansion for several prompts at once.
    id_lists: prompt token ids (rendered with the generation prompt); forward(list of id lists) -> float32 tensor [B, V] of
    next-token logits; decode(ids) -> text exactly as Arm S decoded it (skip special tokens); texts: per-token surface text
    (scoring.token_texts) used only for the viability pre-check; grammars: one Grammar per prompt."""
    import torch
    eos = set(eos_ids)
    trees = [dict(nodes=[dict(parent=-1, tok=None, logit=None, kind="root", depth=0, ids=[], s="", p1=1.0)], exp={}, n_exp=0)
             for _ in id_lists]
    heaps = [[(-1.0, 0)] for _ in id_lists]
    unres = [1.0] * len(id_lists)            # running unresolved mass at T = 1
    done = [False] * len(id_lists)

    def close(i, j, why, s):
        n = trees[i]["nodes"][j]
        v, val = grammars[i].oracle(s)
        n.update(kind="leaf", why=why, valid=v, value=val)

    while not all(done):
        work = []
        for i in range(len(id_lists)):
            while not done[i]:
                if not heaps[i] or trees[i]["n_exp"] >= max_exp or unres[i] <= stop_unresolved:
                    done[i] = True
                    break
                negp, j = heaps[i][0]
                if j != 0 and -negp < min_prob:
                    done[i] = True
                    break
                heapq.heappop(heaps[i])
                node = trees[i]["nodes"][j]
                if j != 0:
                    s = decode(node["ids"])
                    node["s"] = s
                    if grammars[i].decided(s):
                        close(i, j, "decided", s)
                        unres[i] -= node["p1"]
                        continue
                work.append((i, j))
                break
        for st in range(0, len(work), batch):
            chunk = work[st:st + batch]
            rows = forward([id_lists[i] + trees[i]["nodes"][j]["ids"] for i, j in chunk])
            for (i, j), v in zip(chunk, rows):
                v = v.double()                       # fp32 logits, normalised in fp64 so a tree's masses add to 1 exactly
                tr, g = trees[i], grammars[i]
                node = tr["nodes"][j]
                lse = {str(T): float(torch.logsumexp(v / T, -1)) for T in temps}
                mx = float(v.max())
                ci = torch.nonzero(v >= mx - thresh).flatten()
                cand, clog = ci.tolist(), v[ci].tolist()
                p_here, kept1 = node["p1"], 0.0
                unres[i] -= p_here
                for t, lg in zip(cand, clog):
                    pt = math.exp(lg - lse["1.0"])
                    if p_here * pt < min_child:
                        continue
                    kept1 += pt
                    ch = dict(parent=j, tok=t, logit=lg, depth=node["depth"] + 1, ids=node["ids"] + [t], p1=p_here * pt, kind="open")
                    tr["nodes"].append(ch)
                    k = len(tr["nodes"]) - 1
                    if t in eos:
                        close(i, k, "eos", node["s"])
                    elif not g.viable(node["s"] + texts[t]) and not g.viable(decode(ch["ids"])):
                        ch.update(kind="leaf", why="dead", valid=False, value=None)
                    elif ch["depth"] >= H:
                        close(i, k, "horizon", decode(ch["ids"]))
                    else:
                        heapq.heappush(heaps[i], (-ch["p1"], k))
                        unres[i] += ch["p1"]
                rest = max(p_here * (1.0 - kept1), 0.0)
                unres[i] += rest
                tr["exp"][j] = dict(lse=lse, rest1=rest)
                tr["n_exp"] += 1
            del rows
    for tr in trees:
        tr["exp"] = {str(k): v for k, v in tr["exp"].items()}
        for n in tr["nodes"]:
            n.pop("ids", None)
            n.pop("s", None)
    return trees


def distribution(tree, T=1.0):
    """Accepted value masses, rejected mass and unresolved mass of a stored tree at temperature T (they sum to 1)."""
    T = str(T)
    nodes, exp = tree["nodes"], tree["exp"]
    prob = [0.0] * len(nodes)
    prob[0] = 1.0
    kids = {}
    for j, n in enumerate(nodes):
        if j:
            prob[j] = prob[n["parent"]] * math.exp(n["logit"] / float(T) - exp[str(n["parent"])]["lse"][T])
            kids.setdefault(n["parent"], []).append(j)
    vals, rej, unres = {}, 0.0, 0.0
    for j, n in enumerate(nodes):
        if n["kind"] == "leaf":
            if n["valid"]:
                vals[n["value"]] = vals.get(n["value"], 0.0) + prob[j]
            else:
                rej += prob[j]
        elif str(j) in exp:
            unres += max(prob[j] - sum(prob[c] for c in kids.get(j, [])), 0.0)
        elif j:
            unres += prob[j]
    return dict(values=vals, accepted=sum(vals.values()), rejected=rej, unresolved=unres)
