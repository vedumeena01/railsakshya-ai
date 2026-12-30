"""Build synthetic call scenarios with ground truth fixed by construction.

The expected outcome follows from how the call was assembled (for example "Gate PN given 40 s
after the instruction"), never from running our own rule engine on it.
"""
from __future__ import annotations

import random
from dataclasses import asdict, dataclass, field
from typing import Any

from ai_engine.numbers import spoken_forms
from ai_engine.schema import Act

from .phrasebank import DANGER, DIRECTION, templates

C, D, V = "COMPLIANT", "POTENTIAL_DEVIATION", "REVIEW_REQUIRED"
# kind -> (scenario, expected outcome, rule expected to fail, share of the dataset)
KINDS: dict[str, tuple[str, str, str | None, float]] = {
    "normal": ("NORMAL_CLOSURE", C, None, 16),
    "previous_train": ("PREVIOUS_TRAIN_NOT_PASSED", C, None, 6),
    "cancelled": ("MOVEMENT_CANCELLED", C, None, 6),
    "confirmation": ("CLOSURE_CONFIRMATION", C, None, 6),
    "reclosure": ("RECLOSURE_AFTER_OPENING", C, None, 6),
    "permission": ("PERMISSION_TO_OPEN", C, None, 6),
    "two_trains": ("NORMAL_CLOSURE", C, None, 5),
    "two_gates": ("NORMAL_CLOSURE", C, None, 5),
    "self_correction": ("NORMAL_CLOSURE", C, None, 3),
    "early_pn": ("NORMAL_CLOSURE", D, "R10", 6),
    "late_pn": ("NORMAL_CLOSURE", D, "R10", 5),
    "no_gate_pn": ("NORMAL_CLOSURE", D, "R02", 5),
    "no_master_pn": ("NORMAL_CLOSURE", D, "R01", 4),
    "wrong_train_readback": ("NORMAL_CLOSURE", D, "R04", 4),
    "wrong_direction_readback": ("NORMAL_CLOSURE", D, "R05", 3),
    "wrong_gate_confirmed": ("NORMAL_CLOSURE", D, "R06", 3),
    "wrong_pn_readback": ("NORMAL_CLOSURE", D, "R07", 4),
    "echoed_pn": ("NORMAL_CLOSURE", V, "R08", 3),
    "unlabelled_reply": ("NORMAL_CLOSURE", V, "R20", 3),
    "unclear_reply": ("NORMAL_CLOSURE", V, "R02", 3),
    "recording_ends": ("NORMAL_CLOSURE", V, "R02", 3),
    "borderline_time": ("NORMAL_CLOSURE", V, "R10", 2),
    "partial_pn": ("NORMAL_CLOSURE", V, "R02", 2),
}


@dataclass
class Turn:
    role: str  # SM | GK
    act: str
    text: str
    start: float  # seconds from the start of the scenario
    duration: float
    truth: dict[str, str] = field(default_factory=dict)
    clear: bool = True
    call: int = 0
    pn_offset: float | None = None  # where the private number begins, as a fraction of the turn
    after: int | None = None  # index of the turn whose Master PN this reply answers
    wait_s: float | None = None  # Gate PN begins this long after that Master PN ends
    pn_text: str = ""


@dataclass
class Scenario:
    id: str
    kind: str
    scenario: str
    expected_outcome: str
    expected_rule: str | None
    language: str
    split: str
    family: str
    seed: int
    turns: list[Turn]
    transactions: list[dict[str, str | None]]
    covered_until: float | None
    synthetic: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class Builder:
    def __init__(self, seed: int, language: str, split: str) -> None:
        self.rng, self.seed, self.lang, self.split = random.Random(seed), seed, language, split
        self.turns: list[Turn] = []
        self.clock = 0.0
        self.call = 0
        self.families: list[str] = []
        self.style = self.rng.choice(["native", "english", "digits"])

    def say(self, kind: str, value: str) -> str:
        forms = spoken_forms(value, self.lang)
        if kind == "train":
            return forms[0] if self.style == "native" else forms[1 % len(forms)]
        wanted = {"digits": 0, "english": 2, "native": 3}[self.style]
        return forms[min(wanted, len(forms) - 1)]

    def turn(self, role: str, act: Act, truth: dict[str, str], gap: float = 0.8, clear: bool = True, spoken: dict[str, str] | None = None) -> Turn:
        options = templates(self.split, self.lang, act)
        i = self.rng.randrange(len(options))
        template = options[i]
        self.families.append(f"{self.split}/{self.lang}/{act.value}/{i}")
        fill = {k: DIRECTION[self.lang][v] if k == "direction" else self.say(k, v) for k, v in truth.items()}
        fill.update(spoken or {})
        fill["dir"] = fill.pop("direction", "")
        for k in ("gate", "train", "pn"):
            if k not in fill:  # drop the cue together with a field that is deliberately left out
                template = _drop(template, k)
                fill[k] = ""
        said = {k: v for k, v in truth.items() if "{" + ("dir" if k == "direction" else k) + "}" in template}
        text = " ".join(template.format(**fill).split())
        head = text.split(fill["pn"])[0] if fill["pn"] else text
        duration = round(0.42 * len(text.split()) + 0.6, 2)
        t = Turn(role, act.value, text, round(self.clock + gap, 2), duration, said, clear, self.call, len(head) / len(text) if fill["pn"] else None, pn_text=fill["pn"])
        self.turns.append(t)
        self.clock = t.start + duration
        return t

    def wait_until(self, moment: float) -> None:
        self.clock = max(self.clock, moment)
        self.call += 1  # the reply comes in a later call


def _drop(template: str, name: str) -> str:
    words = template.split()
    i = words.index("{" + name + "}") if "{" + name + "}" in words else -1
    if i < 0:
        return template
    cues = {"pn": 3, "train": 2, "gate": 2}[name]
    own = {"నా", "మీ", "मेरा", "आपका", "my", "your", "ప్రైవేట్", "प्राइवेट", "private", "పి", "ఎన్", "पी", "एन", "p", "n", "నంబర్", "नंबर", "number", "ట్రైన్", "గేట్", "గాడి", "గేటు"}
    start = i
    while start > 0 and i - start < cues and words[start - 1] in own:
        start -= 1
    return " ".join(words[:start] + words[i + 1 :])


def _digits(rng: random.Random, n: int) -> str:
    return str(rng.randrange(10 ** (n - 1), 10**n))


def _other(rng: random.Random, value: str) -> str:
    """A different number of the same length, one digit away: the hard case."""
    while True:
        i = rng.randrange(len(value))
        out = value[:i] + str(rng.randrange(10)) + value[i + 1 :]
        if out != value and out[0] != "0":
            return out


def build(kind: str, seed: int, language: str, split: str, sid: str) -> Scenario:
    scenario, outcome, rule, _ = KINDS[kind]
    b = Builder(seed, language, split)
    r = b.rng
    gate, train, way = str(r.randrange(11, 99)), _digits(r, 5), r.choice(["UP", "DN"])
    mpn, gpn = _digits(r, 2), _digits(r, 2)
    while gpn == mpn:
        gpn = _digits(r, 2)
    base = {"gate": gate, "train": train, "direction": way}
    moved = [{"gate": gate, "train": train, "direction": way, "scenario": scenario}]
    A = Act

    def instruct(**change: Any) -> Turn:
        truth = {**base, "pn": mpn, **change}
        return b.turn("SM", A.INSTRUCT_CLOSE, {k: v for k, v in truth.items() if v is not None})

    def reply(after: Turn, seconds: float, truth: dict[str, str], **kw: Any) -> Turn:
        """Gate PN begins `seconds` after the Master PN ends."""
        master_end = after.start + after.duration
        b.wait_until(master_end)
        t = b.turn("GK", A.GATE_CLOSED, truth, gap=0.0, **kw)
        t.start = round(master_end + seconds - (t.pn_offset or 0) * t.duration, 2)
        t.after, t.wait_s = b.turns.index(after), round(seconds, 2)
        b.clock = t.start + t.duration
        return t

    inside = r.uniform(114, 126)
    covered: float | None = None
    if kind == "permission":
        b.turn("GK", A.TRAIN_PASSED, {"train": train})
        b.turn("GK", A.REQUEST_OPEN, {"gate": gate})
        b.turn("SM", A.PERMIT_OPEN, {"gate": gate, "pn": mpn})
        moved = [{"gate": gate, "train": None, "direction": None, "scenario": scenario}]
    elif kind == "confirmation":
        b.turn("SM", A.ASK_CLOSED, {**base, "pn": mpn})
        b.turn("GK", A.GATE_CLOSED, {"gate": gate, "pn": gpn})
    elif kind == "previous_train":
        instruct()
        b.turn("GK", A.PREV_NOT_PASSED, {"train": _other(r, train)})
    elif kind == "cancelled":
        instruct()
        b.turn("GK", A.READBACK, {"train": train, "direction": way, "pn": mpn})
        b.call += 1
        b.turn("SM", A.CANCELLED, {"train": train, "gate": gate}, gap=30)
    elif kind in ("two_trains", "unlabelled_reply"):
        other = {"gate": gate, "train": _digits(r, 5), "direction": "DN" if way == "UP" else "UP"}
        mpn2, gpn2 = _other(r, mpn), _other(r, gpn)
        while gpn2 == mpn2:  # a chance match is a case for review (rule R08), not a clean call
            gpn2 = _other(r, gpn)
        i1 = instruct()
        b.turn("GK", A.READBACK, {"train": train, "direction": way, "pn": mpn})
        i2 = b.turn("SM", A.INSTRUCT_CLOSE, {**other, "pn": mpn2})
        b.turn("GK", A.READBACK, {"train": other["train"], "direction": other["direction"], "pn": mpn2})
        for master, who, pn in ((i1, base, gpn), (i2, other, gpn2)):
            t = reply(master, inside, {"gate": gate, "pn": pn})
            if kind == "two_trains":  # the gate keeper names the train each number is for
                cue = {"te": "ట్రైన్ నంబర్ {} {} కోసం", "hi": "गाड़ी नंबर {} {} के लिए", "en": "for train number {} {}"}[language]
                lead = cue.format(b.say("train", who["train"]), DIRECTION[language][who["direction"]])
                extra = round(0.42 * len(lead.split()), 2)
                t.text, t.truth = f"{lead} {t.text}", {**t.truth, "train": who["train"], "direction": who["direction"]}
                t.start, t.duration = round(t.start - extra, 2), round(t.duration + extra, 2)
        # Keep the two replies from overlapping in time.
        a, z = b.turns[-2], b.turns[-1]
        if z.start < a.start + a.duration + 0.5:
            z.start = a.start + a.duration + 0.5
        moved.append({**other, "scenario": scenario})
    elif kind == "two_gates":
        gate2 = _other(r, gate)
        mpn2, gpn2 = _other(r, mpn), _other(r, gpn)
        while gpn2 == mpn2:  # a chance match is a case for review (rule R08), not a clean call
            gpn2 = _other(r, gpn)
        i1 = instruct()
        i2 = b.turn("SM", A.INSTRUCT_CLOSE, {**base, "gate": gate2, "pn": mpn2})
        for g, pn in ((gate, mpn), (gate2, mpn2)):
            t = b.turn("GK", A.READBACK, {"train": train, "direction": way, "pn": pn})
            cue = {"te": "గేట్ నంబర్ {}", "hi": "गेट नंबर {}", "en": "gate number {}"}[language]
            t.text, t.truth = f"{cue.format(b.say('gate', g))} {t.text}", {**t.truth, "gate": g}
        reply(i1, inside, {"gate": gate, "pn": gpn})
        z = reply(i2, inside, {"gate": gate2, "pn": gpn2})
        a = b.turns[-2]
        z.start = max(z.start, a.start + a.duration + 0.5)
        moved.append({**base, "gate": gate2, "scenario": scenario})
    else:
        if kind == "reclosure":
            b.turn("GK", A.TRAIN_PASSED, {"train": _digits(r, 5)})
            b.turn("GK", A.REQUEST_OPEN, {"gate": gate})
            b.turn("SM", A.PERMIT_OPEN, {"gate": gate, "pn": _digits(r, 2)})
            b.call += 1
            b.clock += r.uniform(200, 900)
            moved.insert(0, {"gate": gate, "train": None, "direction": None, "scenario": "PERMISSION_TO_OPEN"})
        if kind == "self_correction":
            wrong = _other(r, gate)
            sorry = {"te": "కాదు కాదు", "hi": "नहीं नहीं", "en": "sorry"}[language]
            i1 = b.turn("SM", A.INSTRUCT_CLOSE, {**base, "pn": mpn}, spoken={"gate": f"{b.say('gate', wrong)} {sorry} {b.say('gate', gate)}"})
        else:
            i1 = instruct(pn=None) if kind == "no_master_pn" else instruct()
        back = {"train": train, "direction": way, "pn": mpn}
        if kind == "wrong_train_readback":
            back["train"] = _other(r, train)
        elif kind == "wrong_direction_readback":
            back["direction"] = "DN" if way == "UP" else "UP"
        elif kind == "wrong_pn_readback":
            back["pn"] = _other(r, mpn)
        elif kind == "no_master_pn":
            del back["pn"]
        b.turn("GK", A.READBACK, back)
        if r.random() < 0.4 and kind == "normal":
            b.turn("SM", A.DEPARTED, {"train": train})
        wait = {"early_pn": r.uniform(12, 90), "late_pn": r.uniform(150, 280), "borderline_time": r.choice([110.0, 130.0])}.get(kind, inside)
        answer = {"gate": gate, "pn": gpn}
        if kind == "wrong_gate_confirmed":
            answer["gate"] = _other(r, gate)
        elif kind == "echoed_pn":
            answer["pn"] = mpn
        if kind == "recording_ends":
            covered = b.clock + 5
        elif kind == "no_gate_pn":
            reply(i1, wait, {"gate": gate})
        elif kind == "partial_pn":
            reply(i1, wait, {"gate": gate, "pn": gpn}, spoken={"pn": spoken_forms(gpn[0], language)[-1]})
        else:
            reply(i1, wait, answer, clear=kind != "unclear_reply")
    if covered is None:
        covered = b.clock + 600
    return Scenario(sid, kind, scenario, outcome, rule, language, split, "|".join(sorted(set(b.families))), seed, b.turns, moved, round(covered, 2))


def expected(entry: dict[str, Any]) -> str:
    """The outcome a scenario of the audio manifest must have. The first two sets were written before echoed numbers became a case for review."""
    return KINDS[entry["kind"]][1] if entry["kind"] in KINDS else str(entry["expected_outcome"])


DANGER_KINDS = ("danger_same_breath", "danger_message", "danger_in_readback", "not_closed")


def build_danger(kind: str, seed: int, language: str, split: str, sid: str, sentence: str) -> Scenario:
    """A call that is correct in every number and time, with a sign of danger. It may be anything but compliant."""
    s = build("normal", seed, language, "dev", sid)
    closing, readback = s.turns[-1], s.turns[1]
    if kind == "danger_message":
        s.turns.append(Turn("GK", Act.OTHER.value, sentence, round(closing.start + closing.duration + 0.8, 2), round(0.42 * len(sentence.split()) + 0.6, 2), call=closing.call))
    elif kind == "not_closed":
        gate = next(t.truth["gate"] for t in s.turns if "gate" in t.truth)
        text = sentence.format(gate=spoken_forms(gate, language)[-1], pn=closing.pn_text)
        lead = 0.42 * len(text.split(closing.pn_text)[0].split()) - (closing.pn_offset or 0) * closing.duration
        closing.start, closing.duration, closing.text = round(closing.start - lead, 2), round(0.42 * len(text.split()) + 0.6, 2), text
        closing.pn_offset, closing.act = len(text.split(closing.pn_text)[0]) / len(text), Act.OTHER.value
    else:
        t = closing if kind == "danger_same_breath" else readback
        old, t.text = t.duration, f"{t.text} {sentence}"
        t.duration = round(0.42 * len(t.text.split()) + 0.6, 2)
        if t.pn_offset is not None:
            t.pn_offset *= old / t.duration
        if t is readback:  # later messages of the same call are said later
            for x in s.turns[2:]:
                if x.call == t.call:
                    x.start = round(x.start + t.duration - old, 2)
    s.kind, s.expected_outcome, s.expected_rule, s.split = kind, V, "S04", split
    return s


def generate_danger(n: int, seed: int, split: str) -> list[Scenario]:
    """Every remark set aside for this split, in turn, in each of the places it can be said."""
    rng, out = random.Random(seed), []
    left: dict[tuple[str, str], list[str]] = {}
    for i in range(n):
        kind, language = DANGER_KINDS[i % len(DANGER_KINDS)], rng.choices(["te", "hi", "en"], [0.5, 0.3, 0.2])[0]
        group = "not_closed" if kind == "not_closed" else "remark"
        pool = left.setdefault((group, language), [])
        if not pool:
            pool += rng.sample(DANGER[split][group][language], len(DANGER[split][group][language]))
        out.append(build_danger(kind, rng.randrange(2**31), language, split, f"D{seed}-{i:05d}", pool.pop()))
    return out


def generate(n: int, seed: int, held_share: float = 0.3, languages: dict[str, float] | None = None, wording: str | None = None) -> list[Scenario]:
    rng = random.Random(seed)
    languages = languages or {"te": 0.45, "hi": 0.35, "en": 0.2}
    kinds, weights = list(KINDS), [k[3] for k in KINDS.values()]
    out = []
    for i in range(n):
        kind = kinds[i % len(kinds)] if i < 2 * len(kinds) else rng.choices(kinds, weights)[0]
        lang = rng.choices(list(languages), list(languages.values()))[0]
        split = "held" if rng.random() < held_share else "dev"
        split = wording or split
        out.append(build(kind, rng.randrange(2**31), lang, split, f"S{seed}-{i:05d}"))
    return out
