"""Evaluation metrics. Kept free of any project logic so they can be checked by hand."""
from __future__ import annotations

from collections.abc import Sequence
from itertools import permutations


def edit_distance(a: Sequence[object], b: Sequence[object]) -> int:
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        new = [i]
        for j, y in enumerate(b, 1):
            new.append(min(row[j] + 1, new[-1] + 1, row[j - 1] + (x != y)))
        row = new
    return row[-1]


def error_rate(refs: Sequence[Sequence[object]], hyps: Sequence[Sequence[object]]) -> float:
    """Total edits over total reference length (word or character error rate)."""
    total = sum(len(r) for r in refs)
    return sum(edit_distance(r, h) for r, h in zip(refs, hyps, strict=True)) / total if total else 0.0


Turn = tuple[float, float, str]


def diarization_error(ref: Sequence[Turn], hyp: Sequence[Turn], collar: float = 0.25, step: float = 0.02) -> float:
    """DER on a frame grid: (missed + false alarm + wrong speaker) / reference speech."""
    end = max([t[1] for t in (*ref, *hyp)], default=0.0)
    edges = [e for t in ref for e in t[:2]]
    names_r, names_h = sorted({t[2] for t in ref}), sorted({t[2] for t in hyp})
    frames = []
    for i in range(int(end / step)):
        t = (i + 0.5) * step
        if any(abs(t - e) < collar for e in edges):
            continue
        frames.append(({x[2] for x in ref if x[0] <= t < x[1]}, {x[2] for x in hyp if x[0] <= t < x[1]}))
    speech = sum(len(r) for r, _ in frames)
    if not speech:
        return 0.0
    base = sum(max(len(r), len(h)) for r, h in frames)
    padded = names_h + [""] * max(0, len(names_r) - len(names_h))
    best = max((sum(len({m.get(x) for x in r} & h) for r, h in frames) for p in permutations(padded, len(names_r)) for m in [dict(zip(names_r, p, strict=True))]), default=0)
    return (base - best) / speech


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% interval for a proportion; honest about small samples and zero counts."""
    if n == 0:
        return 0.0, 1.0
    p, d = k / n, 1 + z * z / n
    c, h = p + z * z / (2 * n), z * ((p * (1 - p) + z * z / (4 * n)) / n) ** 0.5
    return max(0.0, (c - h) / d), min(1.0, (c + h) / d)
