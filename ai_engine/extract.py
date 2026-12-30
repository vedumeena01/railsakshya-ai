"""Turn one transcribed segment into railway events, keeping every plausible reading.

Nothing here fills a gap. A number that does not fit is kept as heard and marked badly
formed; a field nobody mentioned stays absent.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

import numpy as np

from . import lexicon, remarks
from .asr.base import PhraseScorer, Word
from .numbers import NumberSpan, bare, digit_forms, find_numbers, is_number, letter, spoken_forms
from .phonetic import key, tokens
from .schema import ACT_ROLE, HUMAN_TRANSCRIPT, UNHEARD, Act, Event, Reading, Role, Segment, Slot

ESTIMATE_TOLERANCE = 0.10  # share of the segment length
BESIDE_DIRECTION = {key(w) for w in ("train", "line", "direction", "side", "express", "mail", "passenger", "goods", "special")}
BEFORE_DIRECTION = {key(w) for w in ("sorry", "correction", "in", "or")} | lexicon.TAKE_BACK
DIRECTION_WORDS = {"te": {"UP": "అప్", "DN": "డౌన్"}, "hi": {"UP": "अप", "DN": "डाउन"}}


@dataclass
class Formats:
    """Expected shape of each number. PN length is a configurable assumption."""

    train: tuple[int, ...] = (5,)
    gate: tuple[int, ...] = (1, 2, 3)
    pn: tuple[int, ...] = (2,)
    known_gates: frozenset[str] = frozenset()

    def fits(self, kind: str, value: str) -> bool:
        if len(bare(value) if kind == "gate" else value) not in getattr(self, kind):
            return False
        return kind != "gate" or not self.known_gates or value in self.known_gates


@dataclass
class ExtractConfig:
    formats: Formats = field(default_factory=Formats)
    acoustic_margin: float = 4.0  # keep readings within this many nats of the best (chosen on the tuning audio)
    recover_margin: float = 4.0  # accept a number the recogniser did not write out within this many nats of its text
    max_readings: int = 4
    spot_sure: float = 1.0  # cost per sound below which a phrase found in the audio counts as heard
    digits_cost: float = 1.0  # same scale, for a train number read digit by digit
    spot_warning: float = 0.7  # the same, for a warning word that the transcript does not show (chosen on the tuning audio)
    spot_weak: float = 2.0  # below this it is used, but marked uncertain (chosen on the tuning audio)
    word_confidence: float = 0.9  # recogniser word confidence that counts as a check
    classifier: Callable[[str], tuple[Act, float]] | None = None
    classifier_min_p: float = 0.6


@dataclass
class _Mention:
    kind: str
    slot: Slot
    pos: int
    end: int = 0  # word after the value


def normalise(text: str) -> str:
    return " ".join(tokens(text))


def _pool(kind: str, seen: list[str], partial: bool, fm: Formats) -> set[str]:
    """Values worth testing against the audio."""
    if kind == "train":  # vary one digit at a time: 5-digit space is too large to enumerate
        return {v[:i] + d + v[i + 1 :] for v in seen[:1] for i in range(len(v)) for d in "0123456789"}
    if kind == "gate":
        if fm.known_gates:
            return set(fm.known_gates)
        sizes = [n for n in fm.gate if n <= 2] if partial or not seen else [len(seen[0])]
        return {str(n) for size in sizes for n in range(10 ** (size - 1), 10**size)}
    return {f"{n:0{size}d}" for size in fm.pn for n in range(10**size)}


def _acoustic(kind: str, seen: list[str], area: tuple[int, int], exact: tuple[int, int] | None, words: list[str],
              language: str, scorer: PhraseScorer, cfg: ExtractConfig, garbled: bool = False) -> list[Reading]:  # fmt: skip
    """Score every other value of the same shape against the audio itself.

    `area` may hold unknown words beside the number at `exact`: they can be a misheard part of
    it, so values are tried with and without the word that follows. A garbled number may also
    have swallowed a digit ("eight zero" written as one word like "eight"), so other lengths count too.
    """
    lo, hi = area
    pool = _pool(kind, seen, garbled or exact is None or lo < exact[0], cfg.formats)
    after = " ".join(words[exact[1] : hi]) if exact else ""
    options = [(v, f"{form} {tail}".strip()) for v in sorted(pool | set(seen)) for form in spoken_forms(v, language) for tail in {"", after}]
    if not options:
        return []
    scores = scorer.score_replacements(lo, hi, [" ".join(words[lo:hi]), *(text for _, text in options)])
    best: dict[str, float] = {}
    for (v, _), s in zip(options, scores[1:], strict=True):
        best[v] = max(best.get(v, -np.inf), float(s))
    ranked = sorted(best.items(), key=lambda kv: -kv[1])
    top = ranked[0][1]
    if not np.isfinite(top) or ((not seen or (exact and lo < exact[0])) and top < scores[0] - cfg.recover_margin):
        return []  # nothing of the right shape explains the sound
    kept = [(v, s) for v, s in ranked if s >= top - cfg.acoustic_margin][: cfg.max_readings]
    weights = np.exp([s - top for _, s in kept])
    return [Reading(value=v, weight=float(w / weights.sum()), origin="acoustic") for (v, _), w in zip(kept, weights, strict=True)]


def _when(first: int, last: int, words: list[str], times: list[Word] | None, seg: Segment) -> tuple[float, float, str, float]:
    """Start, end, precision and tolerance (seconds) of words[first:last]."""
    if times:
        return seg.start + times[first].start, seg.start + times[last - 1].end, "word", 0.3
    # BHASHINI returns text without times. Place the words by their share of the characters; the
    # tolerance was measured against CTC alignments on the tuning audio.
    length = [len(w) + 1 for w in words]
    total, span = sum(length), seg.end - seg.start
    a, b = sum(length[:first]) / total, sum(length[:last]) / total
    return seg.start + a * span, seg.start + b * span, "estimated", 0.5 + ESTIMATE_TOLERANCE * span


def _number_slot(kind: str, span: NumberSpan, first: int, words: list[str], times: list[Word] | None, seg: Segment, method: str,
                 scorer: PhraseScorer | None, cfg: ExtractConfig, suffix: str = "") -> Slot:  # fmt: skip
    """`first` is before the number when unknown words stand between it and its cue. `suffix` is the letter of a gate number."""
    fits = [v + suffix for v in span.fitting(lambda r: cfg.formats.fits(kind, r + suffix))]
    partial = first < span.start
    end = span.end + bool(suffix)
    follows = end < len(words) and not lexicon.known(words[end]) and not is_number(words[end])
    readings = _acoustic(kind, fits, (first, end + follows), (span.start, end), words, seg.language, scorer, cfg, not span.exact) if scorer and fits else []
    if kind == "train" and not fits:
        slot = _read_digits(first, words, times, seg, scorer, cfg)
        if slot:
            return slot
    if readings and fits and readings[0].value not in fits:
        readings = _keep_written(readings, fits[0])
    if fits and follows and not suffix and (longer := _run_on(kind, span, words, cfg)) and longer != fits[0]:
        readings = _keep_written(readings or [Reading(value=fits[0], weight=1.0, origin="asr")], longer)
    # Sound before the number that no longer reading explains means part of it was lost.
    well_formed = bool(fits) and (not partial or (bool(readings) and (len(readings[0].value) > len(fits[0]) or bool(cfg.formats.known_gates))))
    checked = (bool(readings) or _trusted(span.start, end, times, seg, cfg)) and not (end == len(words) and _cut_short(words[end - 1], seg))
    if not readings:
        chosen = (fits or list(span.readings[:1]))[: cfg.max_readings]
        readings = [Reading(value=v, weight=1 / len(chosen), origin="asr" if span.exact else "lexical") for v in chosen]
    t0, t1, precision, tolerance = _when(first, end, words, times, seg)
    return Slot(field=kind, readings=readings, raw_text=" ".join(words[first:end]), start=t0, end=t1,
                time_precision=precision, tolerance_s=tolerance, method=method, well_formed=well_formed, checked=checked)  # fmt: skip


def _is_direction(words: list[str], keys: list[str], s: int, e: int) -> bool:
    """English "up" and "down" are everyday words too: "noted down", "the gate is down". They are a direction
    beside a number, a train or a line, or when a direction is being corrected."""
    if e - s > 1 or not words[s].isascii():
        return True
    return (s > 0 and (is_number(words[s - 1]) or keys[s - 1] in BESIDE_DIRECTION | BEFORE_DIRECTION)) or (e < len(keys) and keys[e] in BESIDE_DIRECTION)


def _gate_letter(words: list[str], at: int, span: NumberSpan, fm: Formats) -> str:
    """The letter in "gate 12 A". In "gate 12, a passenger train is coming" the same sound is the English article."""
    found = letter(words[at]) if at < len(words) else ""
    if not found or (fm.known_gates and not any(r + found in fm.known_gates for r in span.readings)):
        return ""
    after = [key(w) for w in words[at + 1 : at + 3]]
    if words[at].lower() == "a" and after and (not (lexicon.known(words[at + 1]) or is_number(words[at + 1])) or (after[0] == "train" and after[-1] not in lexicon.NUMBER_WORDS)) and after[0] not in ("is", "it", "sir", "has"):
        return ""
    return found


def _corrections(out: list[_Mention], words: list[str], keys: list[str]) -> tuple[set[int], list[str]]:
    """People correct themselves: "train 12718 up, sorry, train 12728 up". What is said again replaces what was said
    first, in the same order, and nothing else is touched. Returns the words that announce it, and a note for each."""
    strong = lexicon.find("CORRECTION", keys)
    weak = [(i, i + 1) for i, k in enumerate(keys) if k in lexicon.TAKE_BACK and not any(s <= i < e for s, e in strong)]
    weak += [(i, i + 2) for i in range(len(keys) - 1) if keys[i : i + 2] == ["i", "mean"]]
    used, notes = set[int](), list[str]()
    for s, e in sorted([*strong, *weak]):
        before, after = [m for m in out if m.pos < s], [m for m in out if m.pos >= e]
        if not before or not after or ((s, e) in weak and s - before[-1].end > 0):
            continue
        lead = words[e : after[0].pos]
        if len(lead) > 4 or not all(lexicon.known(w) for w in lead):
            continue  # "sorry for the delay, train ..." announces something new
        at = max((i for i, m in enumerate(before) if m.kind == after[0].kind), default=None)
        while at is not None and after:
            m = after.pop(0)
            if m.slot.best != UNHEARD:
                if m.slot.best != before[at].slot.best:
                    notes.append(f"the speaker corrected the {m.kind} from {before[at].slot.best} to {m.slot.best}")
                m.slot.method = "correction"
                used |= set(range(s, e))
            at = next((i for i in range(at + 1, len(before)) if after and before[i].kind == after[0].kind), None)
    return used, notes


def _keep_written(readings: list[Reading], written: str, share: float = 0.2) -> list[Reading]:
    """The sound was scored higher for another value than the one the recogniser wrote.

    That is a disagreement, so the written value keeps enough weight to turn a rule into a question.
    """
    old = next((r.weight for r in readings if r.value == written), 0.0)
    if old >= share:
        return readings
    rest = [r.model_copy(update={"weight": r.weight * (1 - share) / (1 - old)}) for r in readings if r.value != written]
    return sorted([*rest, Reading(value=written, weight=share, origin="asr")], key=lambda r: -r.weight)


def _run_on(kind: str, span: NumberSpan, words: list[str], cfg: ExtractConfig) -> str | None:
    """The number with one more number word that the recogniser glued to the next word: "thirty" + "fourclosed" may be 34."""
    after = words[span.end]
    for n in range(3, len(after)):
        if is_number(after[:n]):
            for s in find_numbers([*words[span.start : span.end], after[:n]]):
                if s.start == 0 and s.end == span.end - span.start + 1 and (longer := s.fitting(lambda r: cfg.formats.fits(kind, r))):
                    return longer[0]
    return None


def _cut_short(last: str, seg: Segment) -> bool:
    """A passage that ends in "twenty" may have lost the "one" of twenty-one, and sound that is not there cannot be checked."""
    if seg.asr_provider == HUMAN_TRANSCRIPT:
        return False
    return any(len(r) == 2 and r[1] == "0" and r[0] > "1" for s in find_numbers([last]) for r in s.readings)


def _trusted(first: int, last: int, times: list[Word] | None, seg: Segment, cfg: ExtractConfig) -> bool:
    """Typed by a person, or every word carries a high confidence from the recogniser itself."""
    if seg.asr_provider == HUMAN_TRANSCRIPT:
        return True
    sure = [w.confidence for w in times[first:last]] if times else []
    return bool(sure) and all(c is not None and c >= cfg.word_confidence for c in sure)


def _direction_slot(value: str, s: int, e: int, words: list[str], times: list[Word] | None, seg: Segment,
                    scorer: PhraseScorer | None, cfg: ExtractConfig) -> Slot:  # fmt: skip
    t0, t1, precision, tolerance = _when(s, e, words, times, seg)
    readings, checked = [Reading(value=value, weight=1.0, origin="asr")], _trusted(s, e, times, seg, cfg)
    said = DIRECTION_WORDS.get(seg.language)
    if scorer and said:
        scores = np.asarray(scorer.score_replacements(s, e, [" ".join(words[s:e]), said["UP"], said["DN"]]))
        here = {"UP": scores[1], "DN": scores[2]}
        here[value] = max(here[value], scores[0])
        top = max(here.values())
        kept = {v: float(np.exp(x - top)) for v, x in here.items() if x >= top - cfg.acoustic_margin}
        if np.isfinite(top):
            readings = [Reading(value=v, weight=w / sum(kept.values()), origin="acoustic") for v, w in sorted(kept.items(), key=lambda kv: -kv[1])]
            checked = True
    return Slot(field="direction", readings=readings, raw_text=" ".join(words[s:e]), start=t0, end=t1, time_precision=precision,
                tolerance_s=tolerance, method="cue", checked=checked)  # fmt: skip


def _read_digits(first: int, words: list[str], times: list[Word] | None, seg: Segment, scorer: PhraseScorer | None, cfg: ExtractConfig) -> Slot | None:
    """Decode a train number from the audio when the written digits do not form one."""
    if scorer is None or times is None or first >= len(words):
        return None
    stop = first
    while stop < len(words) and stop - first < 8 and not lexicon.known(words[stop]):
        stop += 1
    forms = digit_forms(seg.language)
    tries = [(got, n) for n in cfg.formats.train if (got := scorer.digits(first, max(stop, first + 1), n, forms))]
    if not tries:
        return None
    (value, cost, end), _ = min(tries, key=lambda t: t[0][1])
    if cost > cfg.digits_cost:
        return None
    last = max(first + 1, next((i for i, w in enumerate(times) if w.start >= end - 0.05), len(words)))
    exact = (first, last)
    readings = _acoustic("train", [value], exact, exact, words, seg.language, scorer, cfg)
    if not readings:
        return None
    # The transcript and the sound disagree about how many digits there are, so this value proves nothing against anyone.
    return Slot(field="train", readings=readings, raw_text=" ".join(words[first:last]), start=seg.start + times[first].start, end=seg.start + end, method="recovered", checked=False)


def _listen(words: list[Word], scorer: PhraseScorer, cfg: ExtractConfig) -> tuple[list[Word], set[str]]:
    """Repair misspelt protocol phrases by asking the audio, not the spelling.

    The recogniser writes its best guess for each sound. The protocol uses a known set of
    phrases, so each is also searched for in the recogniser's raw output. Returns the words
    with the phrases that were found put in place, and the concepts found only weakly.
    The displayed transcript is never changed.
    """
    vocabulary = lexicon.spotting_list()
    hits = [(*vocabulary[i], a, b, cost) for i, a, b, cost in scorer.spot([p for _, p in vocabulary], cfg.spot_weak)]
    # Longer phrases explain more sound: "close it (please)" beats its own beginning "closed".
    size = {p: len(key(p.replace(" ", ""))) for _, p in vocabulary}
    hits.sort(key=lambda h: -(cfg.spot_weak + 0.5 - h[4]) * size[h[1]])
    chosen: list[tuple[str, str, float, float, float]] = []
    for h in hits:
        if not any(h[2] < c[3] - 0.08 and c[2] < h[3] - 0.08 for c in chosen):
            chosen.append(h)
    weak: set[str] = set()
    out = list(words)
    for concept, phrase, a, b, cost in chosen:
        inside = [i for i, w in enumerate(out) if a - 0.04 <= (w.start + w.end) / 2 <= b + 0.04]
        old = [key(out[i].text) for i in inside]
        if any(lexicon.find(c, old) for c in lexicon.CONCEPTS) or any(is_number(out[i].text) for i in inside):
            continue  # already readable as written
        rivals = [h for h in hits if (concept, h[0]) in lexicon.OPPOSITES or (h[0], concept) in lexicon.OPPOSITES]
        close = any(abs(h[2] - a) < 0.3 and abs(h[3] - b) < 0.3 and abs(h[4] * size[h[1]] - cost * size[phrase]) < cfg.acoustic_margin for h in rivals)
        if cost > cfg.spot_sure or close:
            weak.add(concept)
        parts = phrase.split()
        step = (b - a) / len(parts)
        new = [Word(p, a + n * step, a + (n + 1) * step, None) for n, p in enumerate(parts)]
        # A word glued to the phrase may hold part of a number, so its remainder is kept.
        if inside and (w := out[inside[-1]]).end > b + 0.15:
            new.append(Word(w.text[-max(1, round(len(w.text) * (w.end - b) / (w.end - w.start))) :], b, w.end, w.confidence))
        if inside and (w := out[inside[0]]).start < a - 0.15:
            new.insert(0, Word(w.text[: max(1, round(len(w.text) * (a - w.start) / (w.end - w.start)))], w.start, a, w.confidence))
        at = inside[0] if inside else next((i for i, w in enumerate(out) if w.start > a), len(out))
        out[at : at + len(inside)] = new
    return out, weak


def _unheard_slot(kind: str, cue: tuple[int, int], words: list[str], times: list[Word] | None, seg: Segment,
                  scorer: PhraseScorer | None, cfg: ExtractConfig) -> Slot | None:  # fmt: skip
    """A number was announced ("private number ...") but not written out. Never the same as absent."""
    lo = hi = cue[1]
    while hi < len(words) and hi - lo < 3 and not lexicon.known(words[hi]) and not is_number(words[hi]):
        hi += 1
    if kind == "train":
        while hi < len(words) and is_number(words[hi]):
            hi += 1
    if hi == lo and hi < len(words) and kind != "pn":
        return None  # another known phrase follows at once, e.g. "గేట్ నంబర్ ... గేట్"
    readings: list[Reading] = []
    if kind == "train" and hi > lo:
        slot = _read_digits(lo, words, times, seg, scorer, cfg)
        if slot:
            return slot
    if scorer and hi > lo and kind != "train":
        readings = _acoustic(kind, [], (lo, hi), None, words, seg.language, scorer, cfg)
    start, end, precision, tolerance = _when(lo if hi > lo else cue[0], max(hi, cue[1]), words, times, seg)
    return Slot(field=kind, readings=readings or [Reading(value=UNHEARD, weight=1.0, origin="asr")], raw_text=" ".join(words[cue[0] : hi]), start=start, end=end,
                time_precision=precision, tolerance_s=tolerance, method="recovered" if readings else "unheard", well_formed=bool(readings))  # fmt: skip


def _spoken_directions(found: list[_Mention], words: list[str], seg: Segment, scorer: PhraseScorer, cfg: ExtractConfig) -> list[_Mention]:
    """"Up" is two sounds and is often swallowed. It is said right after the train number, so
    only that spot is searched, and both directions compete for it."""
    said = DIRECTION_WORDS[seg.language]
    out = []
    trains = [m for m in found if m.kind == "train" and m.slot.best != UNHEARD]
    for n, train in enumerate(trains):
        until = trains[n + 1].pos if n + 1 < len(trains) else len(words)
        if any(m.kind == "direction" and train.pos <= m.pos < until for m in found):
            continue
        after = train.slot.end - seg.start
        hits = [h for h in scorer.spot([said["UP"], said["DN"]], cfg.spot_weak) if after - 0.12 <= h[1] <= after + 0.6]
        if not hits:
            continue
        best: dict[str, tuple[float, float, float]] = {}
        for i, a, b, cost in hits:
            value = ("UP", "DN")[i]
            if value not in best or cost < best[value][0]:
                best[value] = (cost, a, b)
        size = {v: len(key(said[v])) for v in best}
        nats = {v: best[v][0] * size[v] for v in best}
        top = min(nats.values())
        kept = {v: float(np.exp(top - x)) for v, x in nats.items() if x <= top + cfg.acoustic_margin / 2}
        ranked = sorted(kept, key=lambda v: -kept[v])
        _, a, b = best[ranked[0]]
        slot = Slot(field="direction", readings=[Reading(value=v, weight=kept[v] / sum(kept.values()), origin="acoustic") for v in ranked], raw_text="", start=seg.start + a,
                    end=seg.start + b, method="recovered", checked=best[ranked[0]][0] <= cfg.spot_sure)  # fmt: skip
        out.append(_Mention("direction", slot, train.pos, train.end))
    return out


def _mentions(seg: Segment, words: list[str], times: list[Word] | None, scorer: PhraseScorer | None,
              cfg: ExtractConfig, stray: list[str] | None = None, taken: set[int] | None = None, fixed: tuple[set[int], list[str]] | None = None) -> list[_Mention]:  # fmt: skip
    keys = [key(w) for w in words]
    fixes = [e for _, e in lexicon.find("CORRECTION", keys)] + [i + 1 for i, k in enumerate(keys) if k in lexicon.TAKE_BACK or keys[max(0, i - 1) : i + 1] == ["i", "mean"]]
    cues: list[tuple[int, int, str]] = []
    for kind, concept in (("pn", "PN"), ("train", "TRAIN"), ("gate", "GATE")):
        cues += [(s, e, kind) for s, e in lexicon.find(concept, keys)]
    # A longer cue wins over a shorter one that overlaps it.
    cues.sort(key=lambda c: (-(c[1] - c[0]), c[0]))
    kept: list[tuple[int, int, str]] = []
    for c in cues:
        if not any(c[0] < k[1] and k[0] < c[1] for k in kept):
            kept.append(c)
    out: list[_Mention] = []
    answered: set[tuple[int, int, str]] = set()
    used = {i for s, e, _ in kept for i in range(s, e)}
    # "बंद कर दो" is "please close it", not the number two.
    used |= {i for c in SPOKEN_ACTS for s, e in lexicon.find(c, keys) for i in range(s, e)}
    taken = set() if taken is None else taken  # positions accounted for by a number, for the check of what is left over
    for span in find_numbers(["" if i in used else w for i, w in enumerate(words)]):
        taken |= set(range(span.start, span.end))
        before = [c for c in kept if c[1] <= span.start and span.start - c[1] <= 2]
        between_ok = before and not any(lexicon.known(w) or is_number(w) for w in words[max(before)[1] : span.start])
        if before and between_ok:
            kind, method = max(before)[2], "cue"
            answered.add(max(before))
        elif out and any(out[-1].pos < f <= span.start and span.start - f <= 2 for f in fixes):
            kind, method = out[-1].kind, "correction"  # "forty two, sorry, forty three"
        elif any(len(r) in cfg.formats.train for r in span.readings):
            kind, method = "train", "length"
        else:
            if stray is not None:  # reported to the reviewer, never guessed at
                stray.append(" ".join(words[span.start : span.end]))
            continue
        first = span.start
        if method == "cue":  # unknown words between the cue and the number may be part of it
            first = max(before)[1]
        suffix = _gate_letter(words, span.end, span, cfg.formats) if kind == "gate" else ""
        slot = _number_slot(kind, span, first, words, times, seg, method, scorer, cfg, suffix)
        if slot.well_formed:
            taken |= set(range(first, span.end + bool(suffix)))
        out.append(_Mention(kind, slot, span.start, span.end + bool(suffix)))
    for cue in kept:
        if cue not in answered and (cue[2] == "pn" or keys[cue[1] - 1] in lexicon.NUMBER_WORDS):
            unheard = _unheard_slot(cue[2], cue[:2], words, times, seg, scorer, cfg)
            if unheard:
                stop = cue[0] + len(unheard.raw_text.split())
                taken |= set(range(cue[0], stop))
                out.append(_Mention(cue[2], unheard, cue[1], stop))
    for value, concept in (("UP", "UP"), ("DN", "DN")):
        for s, e in lexicon.find(concept, keys):
            if not _is_direction(words, keys, s, e):
                continue
            out.append(_Mention("direction", _direction_slot(value, s, e, words, times, seg, scorer, cfg), s, e))
    if scorer and times and seg.language in DIRECTION_WORDS:
        out += _spoken_directions(sorted(out, key=lambda m: m.pos), words, seg, scorer, cfg)
    out.sort(key=lambda m: (m.pos, m.kind == "direction"))
    announced, notes = _corrections(out, words, keys)
    if fixed is not None:
        fixed[0].update(announced)
        fixed[1].extend(notes)
    return out


def _group(mentions: Iterable[_Mention]) -> list[dict[str, Slot]]:
    """Split "train A up PN x, train B down PN y" into one item per movement."""
    items: list[dict[str, Slot]] = [{}]
    for m in mentions:
        current = items[-1]
        if m.kind in current:
            old = current[m.kind]
            if old.values == m.slot.values or m.slot.best == UNHEARD:
                continue  # simple repetition, or nothing new
            if old.best == UNHEARD:
                current[m.kind] = m.slot
                continue
            if m.slot.method == "correction":
                current[m.kind] = m.slot
                continue
            items.append({})
        items[-1][m.kind] = m.slot
    for kind in ("gate", "train", "direction"):
        found = [i[kind] for i in items if kind in i and i[kind].best != UNHEARD]
        if len({s.best for s in found}) == 1:
            for item in items:
                if kind not in item:
                    item[kind] = found[0].model_copy(update={"method": "inherited"})
    return items


def classify_act(keys: list[str], has: set[str], cfg: ExtractConfig, text: str, weak: set[str] = frozenset()) -> tuple[Act, str, bool]:  # type: ignore[assignment]
    """Phrase rules first. The trained classifier is only a fallback and is marked as such."""
    hit = {c: bool(lexicon.find(c, keys)) for c in lexicon.CONCEPTS}
    act = _phrase_act(hit, has)
    if act is not Act.OTHER:
        return act, "phrase", not lexicon.torn(keys) and not weak & ACT_CONCEPTS[act]
    if cfg.classifier:
        act, p = cfg.classifier(text)
        if act is not Act.OTHER and p >= cfg.classifier_min_p:
            return act, "classifier", False
    return Act.OTHER, "none", False


SPOKEN_ACTS = ("CLOSE_DO", "CLOSED_DONE", "CLOSED_ASK", "OPEN_ASK", "OPEN_PERMIT", "NOT_PASSED", "PASSED", "DEPARTED", "CANCELLED", "NOTED")
ACT_CONCEPTS: dict[Act, set[str]] = {
    Act.REQUEST_OPEN: {"OPEN_ASK"}, Act.PREV_NOT_PASSED: {"NOT_PASSED"}, Act.CANCELLED: {"CANCELLED"}, Act.ASK_CLOSED: {"CLOSED_ASK"},
    Act.GATE_CLOSED: {"CLOSED_DONE"}, Act.READBACK: {"NOTED"}, Act.INSTRUCT_CLOSE: {"CLOSE_DO"}, Act.PERMIT_OPEN: {"OPEN_PERMIT"},
    Act.DEPARTED: {"DEPARTED"}, Act.TRAIN_PASSED: {"PASSED"},
}  # fmt: skip


def _phrase_act(hit: dict[str, bool], has: set[str]) -> Act:
    order = [
        (hit["OPEN_ASK"], Act.REQUEST_OPEN),
        (hit["NOT_PASSED"], Act.PREV_NOT_PASSED),
        (hit["CANCELLED"], Act.CANCELLED),
        (hit["CLOSED_ASK"], Act.ASK_CLOSED),
        (hit["CLOSED_DONE"] and not hit["CLOSE_DO"], Act.GATE_CLOSED),
        (hit["NOTED"] or (hit["YOURS"] and "pn" in has), Act.READBACK),
        (hit["CLOSE_DO"], Act.INSTRUCT_CLOSE),
        (hit["OPEN_PERMIT"], Act.PERMIT_OPEN),
        (hit["DEPARTED"], Act.DEPARTED),
        (hit["PASSED"], Act.TRAIN_PASSED),
    ]
    return next((act for found, act in order if found), Act.OTHER)


def _merge_second(slots: dict[str, Slot], second: dict[str, Slot]) -> list[str]:
    """Second recogniser disagrees: keep both values. This is our uncertainty signal for BHASHINI."""
    notes = []
    for kind, slot in slots.items():
        other = second.get(kind)
        if other is None or not other.well_formed or slot.method in ("inherited", "unheard"):
            continue
        extra = [v for v in other.values[:1] if v not in slot.values]
        # Agreement confirms the value. Disagreement does not: both recognisers may be wrong.
        slot.checked = not extra
        if extra and slot.well_formed:
            slot.readings = [r.model_copy(update={"weight": r.weight * 0.5}) for r in slot.readings]
            slot.readings += [Reading(value=v, weight=0.5 / len(extra), origin="second_asr") for v in extra]
            notes.append(f"recognisers disagree on {kind}: {slot.best} or {extra[0]}")
    return notes


def extract_events(seg: Segment, words: list[Word] | None = None, scorer: PhraseScorer | None = None,
                   cfg: ExtractConfig | None = None) -> list[Event]:  # fmt: skip
    cfg = cfg or ExtractConfig()
    if words is not None:
        clean = [(re.sub(r"[^\w\u0900-\u0D7F]", "", w.text), w) for w in words]
        clean = [(t, w) for t, w in clean if t]
        parted: list[tuple[str, Word]] = []
        for t, w in clean:
            halves = lexicon.unglue(t, is_number)
            if halves:
                cut = w.start + (w.end - w.start) * len(halves[0]) / len(t)
                parted += [(halves[0], Word(halves[0], w.start, cut, w.confidence)), (halves[1], Word(halves[1], cut, w.end, w.confidence))]
            else:
                parted.append((t, w))
        if len(clean) == len(words) and len(parted) > len(clean):
            clean, words = parted, [w for _, w in parted]
            scorer = scorer.with_words(words) if scorer else None
        toks, times = [t for t, _ in clean], [w for _, w in clean] if len(clean) == len(words) else None
        scorer = scorer if times else None
    else:
        toks = [p for t in tokens(seg.text) for p in (lexicon.unglue(t, is_number) or (t,))]
        times, scorer = None, None
    if not toks:
        return []
    weak: set[str] = set()
    written, alarms = toks, list[tuple[str, str]]()
    if times and scorer:
        listed = remarks.spotting_list()
        alarms = [listed[i] for i, _, _, cost in scorer.spot([p for _, p in listed], cfg.spot_warning) if cost <= cfg.spot_warning]
        heard, weak = _listen(times, scorer, cfg)
        if heard != times:
            times, scorer = heard, scorer.with_words(heard)
            toks = [re.sub(r"[^\w\u0900-\u0D7F]", "", w.text) or w.text for w in heard]
    keys = [key(t) for t in toks]
    stray: list[str] = []
    taken: set[int] = set()
    fixed = set[int](), list[str]()
    items = _group(_mentions(seg, toks, times, scorer, cfg, stray, taken, fixed))
    rest = remarks.left_over(toks, written, taken, dict.fromkeys(alarms), fixed[0])
    has = {k for i in items for k in i}
    act, method, certain = classify_act(keys, has, cfg, seg.text, weak)
    # A message we could not interpret is still returned: silence and "not understood" differ.
    second_items: list[dict[str, Slot]] = []
    if seg.second_text:
        alt = seg.model_copy(update={"text": seg.second_text, "second_text": None})
        second_items = _group(_mentions(alt, tokens(seg.second_text), None, None, cfg))
    yours, mine = bool(lexicon.find("YOURS", keys)), bool(lexicon.find("MINE", keys))
    events = []
    for n, slots in enumerate(items):
        notes = _merge_second(slots, second_items[n]) if len(second_items) == len(items) else []
        notes += [f"{k} number is incomplete: heard '{s.raw_text}'" for k, s in slots.items() if not s.well_formed]
        notes += [f"{k} number recovered from the audio, not from the transcript" for k, s in slots.items() if s.method == "recovered"]
        notes += [f"number with no clear meaning: '{s}'" for s in stray] + fixed[1]
        kind = None
        if "pn" in slots:
            if act is Act.READBACK or (yours and not mine):
                kind = "readback"
            else:
                by_role = {Role.SM: "master", Role.GK: "gate"}
                kind = by_role.get(ACT_ROLE.get(act, seg.role), "unknown")
        events.append(Event(
            id=f"{seg.id}.e{n + 1}", recording_id=seg.recording_id, segment_id=seg.id, act=act, act_method=method,
            act_certain=certain, role=seg.role, slots=slots, pn_kind=kind, start=seg.start, end=seg.end, text=seg.text, notes=notes,
            unexplained=rest.words, warning=rest.warning,
        ))  # fmt: skip
    if act is Act.REQUEST_OPEN and lexicon.find("PASSED", keys) and not lexicon.find("NOT_PASSED", keys):
        # "The train has passed. May I open the gate?" said in one breath is two messages.
        train = next((e.slots.pop("train") for e in events if "train" in e.slots), None)
        events.insert(0, events[0].model_copy(update={"id": f"{seg.id}.e{len(events) + 1}", "act": Act.TRAIN_PASSED, "slots": {"train": train} if train else {}, "pn_kind": None}, deep=True))
    return events
