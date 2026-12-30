"""CTC tools: tokenizer, phrase scoring and forced alignment on recogniser posteriors."""
from __future__ import annotations

from collections.abc import Sequence
from itertools import pairwise
from pathlib import Path

import numpy as np

from .base import SAMPLE_RATE, Word

HOP = 160
FRAME_S = HOP * 4 / SAMPLE_RATE  # encoder output step (4x subsampling) = 40 ms
NEG = -1e30


class Tokenizer:
    """BPE encoder rebuilt from the exported vocabulary (token id order is merge priority)."""

    SPACE = "\u2581"

    def __init__(self, vocab_file: Path) -> None:
        pairs = [line.rsplit(" ", 1) for line in vocab_file.read_text("utf-8").splitlines() if line.strip()]
        self.tokens = [p[0] for p in sorted(pairs, key=lambda p: int(p[1]))]
        self.ids = {t: i for i, t in enumerate(self.tokens)}
        self.blank = self.ids.get("<blk>", len(self.tokens) - 1)

    def encode_word(self, word: str) -> list[int] | None:
        parts = [self.SPACE, *word]
        while len(parts) > 1:
            ranked = [(self.ids.get(a + b, 1 << 30), i) for i, (a, b) in enumerate(pairwise(parts))]
            rank, i = min(ranked)
            if rank == 1 << 30:
                break
            parts[i : i + 2] = [parts[i] + parts[i + 1]]
        ids = [self.ids.get(p) for p in parts]
        return None if any(i is None for i in ids) else [i for i in ids if i is not None]

    def encode(self, text: str) -> list[int] | None:
        out: list[int] = []
        for w in text.split():
            ids = self.encode_word(w)
            if ids is None:
                return None
            out += ids
        return out


def ctc_log_likelihood(logp: np.ndarray, sequences: Sequence[Sequence[int]], blank: int) -> np.ndarray:
    """Batched CTC forward algorithm: log P(sequence | audio) for each sequence."""
    n, frames = len(sequences), logp.shape[0]
    longest = max((len(s) for s in sequences), default=0)
    states = 2 * longest + 1
    labels = np.full((n, states), blank)
    valid = np.zeros((n, states), bool)
    for i, s in enumerate(sequences):
        labels[i, 1 : 2 * len(s) : 2] = s
        valid[i, : 2 * len(s) + 1] = True
    skip = np.zeros((n, states), bool)  # may jump over a blank between two different labels
    skip[:, 3::2] = labels[:, 3::2] != labels[:, 1:-2:2]
    alpha = np.full((n, states), NEG)
    alpha[:, 0] = logp[0, blank]
    if states > 1:
        alpha[:, 1] = logp[0, labels[:, 1]]
    alpha[~valid] = NEG
    for t in range(1, frames):
        stay = alpha
        step = np.concatenate([np.full((n, 1), NEG), alpha[:, :-1]], axis=1)
        jump = np.concatenate([np.full((n, 2), NEG), alpha[:, :-2]], axis=1) if states > 2 else np.full_like(alpha, NEG)
        jump = np.where(skip, jump, NEG)
        alpha = np.logaddexp(np.logaddexp(stay, step), jump) + logp[t][labels]
        alpha[~valid] = NEG
    ends = np.array([2 * len(s) for s in sequences])
    rows = np.arange(n)
    return np.logaddexp(alpha[rows, ends], np.where(ends > 0, alpha[rows, ends - 1], NEG))


def ctc_align(logp: np.ndarray, labels: Sequence[int], blank: int) -> list[tuple[int, int]] | None:
    """Viterbi forced alignment: first and last frame of each label, or None if it cannot fit."""
    states = 2 * len(labels) + 1
    lab = np.full(states, blank)
    lab[1::2] = labels
    skip = np.zeros(states, bool)
    skip[3::2] = lab[3::2] != lab[1:-2:2]
    score = np.full(states, -np.inf)
    score[:2] = logp[0, lab[:2]]
    back = np.zeros((len(logp), states), np.int8)
    for t in range(1, len(logp)):
        moves = np.stack([score, np.r_[-np.inf, score[:-1]], np.where(skip, np.r_[-np.inf, -np.inf, score[:-2]], -np.inf)])
        back[t] = moves.argmax(axis=0)
        score = moves.max(axis=0) + logp[t, lab]
    s = states - 1 if score[-1] >= score[-2] else states - 2
    if not np.isfinite(score[s]):
        return None
    frames: dict[int, list[int]] = {}
    for t in range(len(logp) - 1, -1, -1):
        if s % 2:
            frames.setdefault(s // 2, []).append(t)
        s -= int(back[t, s])
    return [(min(frames[i]), max(frames[i])) for i in range(len(labels))] if len(frames) == len(labels) else None


def ctc_spot(logp: np.ndarray, phrases: Sequence[Sequence[int]], blank: int, worst: float) -> list[tuple[int, int, int, float]]:
    """Where could each phrase have been spoken? Returns (phrase, first frame, last frame, cost).

    Cost is the likelihood given up, per label, by reading the phrase there instead of the
    recogniser's own best path: 0 means it is exactly what was decoded. Viterbi with a free
    start and end, so no transcript is needed. Only places costing at most `worst` are kept.
    """
    if not phrases or not len(logp):
        return []
    regret = logp - logp.max(axis=1, keepdims=True)
    n, size = len(phrases), np.array([len(p) for p in phrases])
    states = 2 * int(size.max()) - 1
    labels = np.full((n, states), blank)
    for i, p in enumerate(phrases):
        labels[i, 0 : 2 * len(p) : 2] = p
    skip = np.zeros((n, states), bool)
    skip[:, 2::2] = labels[:, 2::2] != labels[:, :-2:2]
    rows, last = np.arange(n), 2 * size - 2
    score, began = np.full((n, states), -np.inf), np.zeros((n, states), int)
    ends: list[tuple[int, int, int, float]] = []
    for t, frame in enumerate(regret):
        fresh = np.full((n, 1), -np.inf)
        step = np.concatenate([np.zeros((n, 1)), score[:, :-1]], axis=1)  # state 0 may begin anywhere
        jump = np.concatenate([fresh, fresh, score[:, :-2]], axis=1) if states > 2 else np.full_like(score, -np.inf)
        moves = np.stack([score, step, np.where(skip, jump, -np.inf)])
        pick = moves.argmax(axis=0)
        from_step = np.concatenate([np.full((n, 1), t), began[:, :-1]], axis=1)
        from_jump = np.concatenate([np.full((n, 1), t)] * 2 + [began[:, :-2]], axis=1) if states > 2 else began
        began = np.choose(pick, [began, from_step, from_jump])
        score = moves.max(axis=0) + frame[labels]
        done = -score[rows, last] / size
        ends += [(int(i), int(began[i, last[i]]), t, float(done[i])) for i in np.flatnonzero(done <= worst)]
    out: list[tuple[int, int, int, float]] = []
    for hit in sorted(ends, key=lambda h: (h[3], h[2])):  # best of each run of overlapping ends
        if not any(h[0] == hit[0] and h[1] <= hit[2] and hit[1] <= h[2] for h in out):
            out.append(hit)
    return out


def ctc_digits(logp: np.ndarray, forms: Sequence[tuple[str, Sequence[int]]], count: int, blank: int) -> tuple[str, float, int] | None:
    """Best string of exactly `count` digits spoken from the first frame on.

    `forms` pairs a digit with one way of saying it. Returns (digits, cost per sound, last
    frame). Speech after the last digit costs nothing, so the caller need not know where the
    number ends. Same cost scale as `ctc_spot`.
    """
    if not len(logp) or not forms:
        return None
    regret = logp - logp.max(axis=1, keepdims=True)
    size = np.array([len(f) for _, f in forms])
    m, states = len(forms), 2 * int(size.max()) - 1
    labels = np.full((m, states), blank)
    for i, (_, f) in enumerate(forms):
        labels[i, 0 : 2 * len(f) : 2] = f
    skip = np.zeros((m, states), bool)
    skip[:, 2::2] = labels[:, 2::2] != labels[:, :-2:2]
    rows, last = np.arange(m), 2 * size - 2
    inside = np.full((count, m, states), -np.inf)  # score while speaking digit number d
    between = np.full(count + 1, -np.inf)  # score after d digits, in the pause that follows
    between[0] = 0.0
    said: list[tuple[str, int]] = [("", 0)] * (count + 1)
    came = [[[("", 0)] * states for _ in range(m)] for _ in range(count)]
    best: tuple[str, float, int] | None = None
    for t, frame in enumerate(regret):
        enter = between[:count, None, None]
        step = np.concatenate([np.broadcast_to(enter, (count, m, 1)), inside[:, :, :-1]], axis=2)
        jump = np.concatenate([np.full((count, m, 2), -np.inf), inside[:, :, :-2]], axis=2) if states > 2 else np.full_like(inside, -np.inf)
        moves = np.stack([inside, step, np.where(skip[None], jump, -np.inf)])
        pick = moves.argmax(axis=0)
        new = moves.max(axis=0) + frame[labels][None]
        live = np.argwhere(new > -60)  # prune hopeless paths; backtraces are Python objects
        fresh = [[[("", 0)] * states for _ in range(m)] for _ in range(count)]
        for d, i, s in live.tolist():
            how = pick[d, i, s]
            fresh[d][i][s] = came[d][i][s] if how == 0 else (said[d] if s == 0 else came[d][i][s - 1]) if how == 1 else came[d][i][s - 2]
        inside, came = np.where(new > -60, new, -np.inf), fresh
        between = between + frame[blank]
        for d in range(count):
            ends = inside[d][rows, last]
            i = int(ends.argmax())
            if ends[i] > between[d + 1]:
                before = came[d][i][last[i]]
                between[d + 1] = ends[i]
                said[d + 1] = (before[0] + forms[i][0], before[1] + int(size[i]))
        if np.isfinite(between[count]):
            cost = -float(between[count]) / max(1, said[count][1])
            if best is None or cost < best[1]:
                best = (said[count][0], cost, t)
    return best


class CTCScorer:
    def __init__(self, logp: np.ndarray, words: list[Word], tokenizer: Tokenizer) -> None:
        self.logp, self.words, self.tok = logp, words, tokenizer

    def with_words(self, words: list[Word]) -> CTCScorer:
        return CTCScorer(self.logp, words, self.tok)

    def spot(self, phrases: Sequence[str], worst: float) -> list[tuple[int, float, float, float]]:
        """(phrase index, start, end, cost) in seconds; phrases outside the model's script are skipped."""
        ids = [self.tok.encode(p) for p in phrases]
        usable = [i for i, x in enumerate(ids) if x]
        found = ctc_spot(self.logp, [ids[i] or [] for i in usable], self.tok.blank, worst)
        return [(usable[i], a * FRAME_S, (b + 1) * FRAME_S, cost) for i, a, b, cost in found]

    def digits(self, start: int, end: int, count: int, forms: Sequence[tuple[str, str]]) -> tuple[str, float, float] | None:
        """Read exactly `count` digits from words[start:end]: (digits, cost, end time)."""
        t0 = int(self.words[start].start / FRAME_S)
        t1 = len(self.logp) if end >= len(self.words) else int(self.words[end].start / FRAME_S)
        known = [(d, ids) for d, form in forms if (ids := self.tok.encode(form))]
        found = ctc_digits(self.logp[t0:t1], known, count, self.tok.blank)
        return (found[0], found[1], (t0 + found[2] + 1) * FRAME_S) if found else None

    def score_replacements(self, start: int, end: int, options: Sequence[str]) -> np.ndarray:
        # Two words of context each side keep the window small without cutting co-articulation.
        lo, hi = max(0, start - 2), min(len(self.words), end + 2)
        left = " ".join(w.text for w in self.words[lo:start])
        right = " ".join(w.text for w in self.words[end:hi])
        t0 = 0 if lo == 0 else int(self.words[lo].start / FRAME_S)
        t1 = len(self.logp) if hi == len(self.words) else int(self.words[hi].start / FRAME_S)
        encoded = [self.tok.encode(f"{left} {o} {right}") for o in options]
        usable = [i for i, e in enumerate(encoded) if e]
        out = np.full(len(options), -np.inf)
        if usable and t1 > t0:
            out[usable] = ctc_log_likelihood(
                self.logp[t0:t1], [encoded[i] or [] for i in usable], self.tok.blank
            )
        return out
