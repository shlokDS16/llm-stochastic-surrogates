"""Tests V1 (hand cases) and V3 (synthetic exactness against an exhaustive oracle) for analysis/acme_v2/r2.py.

    .venv/Scripts/python.exe -m pytest -q analysis/acme_v2/tests/test_r2.py

V3: a mock language model with an adversarial vocabulary (hedges, split multipliers, ranges, number words, labels, yes/no
look-alikes) and deterministic pseudo-random logits. The oracle enumerates EVERY answer sequence up to the horizon and parses
each with the frozen parser (never with R2's own rules); R2 must reproduce its accepted value masses and rejected mass.
"""
import hashlib
import math
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import r2  # noqa: E402

torch = pytest.importorskip("torch")


# ----------------------------------------------------------------------------------------------- V1 hand cases
@pytest.mark.parametrize("s,exp", [
    ("2.7 million", (True, 2.7e6)), ("Approximately 2,450", (True, 2450.0)), ("Around 2,700,000.", (True, 2.7e6)),
    ("2,000-3,000", (False, None)), ("2,000 to 3,000", (False, None)), ("Three times.", (True, 3.0)),
    ("I don't know", (False, None)), ("2.7 Millionen", (True, 2.7)), ("**29,029 feet**", (True, 29029.0)),
    ("twenty", (False, None)), ("I would estimate about 300", (True, 300.0)), ("5k", (True, 5000.0)),
])
def test_v1_number_oracle(s, exp):
    assert r2.Grammar("number").oracle(s) == exp


def test_v1_number_viable_and_decided():
    g = r2.Grammar("number")
    for s in ("", "Approx", "Approximately ", "I would", "thr", "**", "Answer: ", "~"):
        assert g.viable(s), s
    for s in ("I don't", "The distance", "twe", "Chicago"):
        assert not g.viable(s), s
    assert not g.decided("2.7")            # could become 2.75 or 2.7 million
    assert not g.decided("2.7 mil")        # could become 2.7 million
    assert not g.decided("2,000 t")        # could become a range
    assert not g.decided("2")
    assert g.decided("2,450 miles")
    assert g.decided("2.7 million people")
    assert g.decided("The distance")       # dead -> decided (rejected)


def test_v1_rating_choice_yesno():
    gr = r2.Grammar("rating")
    assert gr.oracle("7") == (True, 7.0) and gr.oracle("10") == (False, None) and not gr.decided("1")
    gc = r2.Grammar("choice", labels=["A", "B"])
    assert gc.oracle("Program A") == (True, "A") and gc.oracle("A.") == (True, "A") and gc.oracle("C") == (False, None)
    assert gc.oracle("I would choose Program B") == (True, "B")
    assert gc.viable("Prog") and gc.viable("I would ch") and not gc.viable("Given the")
    assert not gc.decided("Program")       # label still to come
    assert not gc.decided("I would choose Program A")   # '... and Program B' makes it invalid
    gy = r2.Grammar("yesno")
    assert gy.oracle("Yes.") == (True, "Yes") and gy.oracle("Yesterday") == (False, None)
    assert not gy.decided("Yes") and gy.decided("Yes, ") and gy.viable("Ye") and not gy.viable("Maybe")


# ----------------------------------------------------------------------------------------------- V3 mock model
EOS = 0


class Mock:
    def __init__(self, vocab, seed, sharp=2.0):
        self.vocab, self.seed, self.sharp = vocab, seed, sharp

    def row(self, ids):
        h = hashlib.sha256((str(self.seed) + "|" + ",".join(map(str, ids))).encode()).digest()
        rng = random.Random(h)
        return [rng.gauss(0.0, self.sharp) for _ in self.vocab]

    def forward(self, id_lists):
        return torch.tensor([self.row(x) for x in id_lists], dtype=torch.float32)

    def decode(self, ids):
        return "".join(self.vocab[t] for t in ids if t != EOS)


NUM_VOCAB = ["<eos>", "Approx", "imately", " 2", "7", ",", "000", ".", " million", " mil", "lion", " to", " 3", "Three",
             " times", "I", " don't", "\n", "k", "-", " A"]
CH_VOCAB = ["<eos>", "Program", " A", " B", "A", "B", ".", " and", "I", " would", " choose", "Given", "\n", "Yes", "terday", ","]


def exhaustive(mock, prompt, g, H, T=1.0):
    vals, rej = {}, 0.0

    def rec(prefix, p):
        nonlocal rej
        row = torch.tensor(mock.row(prompt + prefix), dtype=torch.float32).double() / T
        lp = row - torch.logsumexp(row, -1)
        for t in range(len(mock.vocab)):
            q = p * math.exp(float(lp[t]))
            if t == EOS:
                s = mock.decode(prefix)
            elif len(prefix) + 1 == H:
                s = mock.decode(prefix + [t])
            else:
                rec(prefix + [t], q)
                continue
            v, val = g.oracle(s)
            if v:
                vals[val] = vals.get(val, 0.0) + q
            else:
                rej += q
    rec([], 1.0)
    return vals, rej


@pytest.mark.parametrize("kind,vocab,labels,seed", [("number", NUM_VOCAB, None, 1), ("number", NUM_VOCAB, None, 2),
                                                    ("choice", CH_VOCAB, ["A", "B"], 3), ("yesno", CH_VOCAB, None, 4),
                                                    ("rating", NUM_VOCAB, None, 7), ("rating", NUM_VOCAB, None, 8)])
def test_v3_exact_against_exhaustive_oracle(kind, vocab, labels, seed):
    H = 4
    mock = Mock(vocab, seed)
    prompt = [len(vocab) + 7]                       # an id outside the answer vocabulary
    g = r2.Grammar(kind, labels)
    tr = r2.expand([prompt], mock.forward, mock.decode, vocab, [g], [EOS], H=H, max_exp=10 ** 7, stop_unresolved=0.0,
                   min_prob=0.0, thresh=1e9, min_child=0.0)[0]
    for T in (0.7, 1.0, 1.5):
        ev, erej = exhaustive(mock, prompt, g, H, T)
        d = r2.distribution(tr, T)
        assert abs(d["unresolved"]) < 1e-9
        assert abs(d["rejected"] - erej) < 1e-9, (T, d["rejected"], erej)
        assert set(d["values"]) == set(ev)
        for k in ev:
            assert abs(d["values"][k] - ev[k]) < 1e-9, (T, k)
        assert abs(d["accepted"] + d["rejected"] + d["unresolved"] - 1.0) < 1e-9


@pytest.mark.parametrize("seed", [5, 6])
def test_v3_default_constants_bounded_by_unresolved(seed):
    H = 4
    mock = Mock(NUM_VOCAB, seed)
    prompt = [99]
    g = r2.Grammar("number")
    tr = r2.expand([prompt], mock.forward, mock.decode, NUM_VOCAB, [g], [EOS], H=H, min_child=1e-3, max_exp=40)[0]
    ev, erej = exhaustive(mock, prompt, g, H)
    d = r2.distribution(tr)
    assert d["accepted"] + d["rejected"] + d["unresolved"] == pytest.approx(1.0, abs=1e-9)
    assert d["rejected"] <= erej + 1e-12 and d["accepted"] <= sum(ev.values()) + 1e-12
    for k, m in d["values"].items():
        assert m <= ev[k] + 1e-12
    assert sum(ev.values()) - d["accepted"] <= d["unresolved"] + 1e-12


def test_masses_never_exceed_one():
    mock = Mock(NUM_VOCAB, 11, sharp=6.0)
    g = r2.Grammar("number")
    trees = r2.expand([[50], [51], [52]], mock.forward, mock.decode, NUM_VOCAB, [g, g, g], [EOS], H=6)
    for tr in trees:
        for T in r2.TEMPS:
            d = r2.distribution(tr, T)
            assert d["accepted"] + d["rejected"] + d["unresolved"] == pytest.approx(1.0, abs=1e-9)
