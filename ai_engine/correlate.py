"""Rebuild Gate-Train-Direction transactions from events, across trains, gates and calls.

An event joins a transaction only when its stated particulars are compatible. When several
transactions fit equally well the link is marked ambiguous and every candidate is named;
nothing is attached by convenience.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .numbers import bare
from .schema import UNHEARD, Act, Event

OPENERS = {Act.INSTRUCT_CLOSE, Act.ASK_CLOSED}
KEYS = ("gate", "train", "direction")
OPENING_LEAD_S = 180.0  # a "train has passed" report this recent belongs to the request to open


@dataclass
class Draft:
    """A transaction under construction."""

    events: list[Event] = field(default_factory=list)
    ambiguous: list[str] = field(default_factory=list)  # event ids whose link is not unique
    contested: bool = False  # another movement competes for the same unlabelled reply
    notes: list[str] = field(default_factory=list)
    line_gate: str | None = None

    def values(self, name: str) -> set[str]:
        """Plausible values: what the opening event said, or the first event that said it."""
        for e in self.events:
            if name in e.slots and e.slots[name].best != UNHEARD and e.id not in self.ambiguous:
                return set(e.slots[name].values)
        return {self.line_gate} if name == "gate" and self.line_gate else set()

    def has(self, *acts: Act) -> bool:
        return any(e.act in acts for e in self.events)

    @property
    def last(self) -> float:
        return max(_time(e) for e in self.events)


def _time(e: Event) -> float:
    return e.at if e.at is not None else e.start


def letter_left_out(a: str, b: str) -> bool:
    """12 and 12A may be the same gate said in short, or two gates."""
    return a != b and bare(a) == bare(b) and bare(a) in (a, b)


def _fit(d: Draft, e: Event) -> tuple[int, list[str]]:
    """(number of particulars that agree, particulars that contradict)."""
    agree, clash = 0, []
    for name in KEYS:
        slot, known = e.slots.get(name), d.values(name)
        if slot is None or slot.best == UNHEARD or not known:
            continue
        if known & set(slot.values) or (not slot.well_formed and any(v.endswith(slot.best) for v in known)):
            agree += 1  # equal, or a shortened number: "seven two zero" for 12720
        elif name == "gate" and any(letter_left_out(a, b) for a in known for b in slot.values):
            agree += 1  # "gate 12" for 12A: the rules ask about it
        else:
            clash.append(name)
    return agree, clash


def _unheard(d: Draft, e: Event) -> int:
    """How many particulars of this message the movement neither confirms nor contradicts, because it has no value for them."""
    return sum(name in e.slots and e.slots[name].best != UNHEARD and not d.values(name) for name in KEYS)


def _continues(d: Draft, e: Event) -> bool:
    """The rest of an instruction that was cut in two: same speaker's number, nothing else new."""
    first = d.events[-1]
    near = first.recording_id == e.recording_id and first.act is e.act and e.start - first.end < 5.0
    return near and "pn" in e.slots and "pn" in first.slots and bool(set(e.slots["pn"].values) & set(first.slots["pn"].values) - {UNHEARD})


Scored = tuple[Draft, int, list[str]]


def _attach(e: Event, pool: list[Scored]) -> bool:
    """Put an event into the best-fitting transaction, or say why it cannot be placed."""
    clean = [(d, n) for d, n, clash in pool if not clash]
    if clean:
        top = max(n for _, n in clean)
        best = [d for d, n in clean if n == top]
        if e.act is Act.READBACK:
            best = best[-1:]  # an acknowledgement answers what was just said
        target = best[-1]
        names_train = "train" in e.slots and bool(target.values("train") & set(e.slots["train"].values))
        target.events.append(e)
        if len(best) > 1:
            names = ", ".join("/".join(sorted(d.values("train"))) or "?" for d in best)
            target.notes.append(f"the {e.act.value} message does not say which movement it answers (could be: {names})")
            for d in best:
                d.contested = True
        elif e.act is Act.GATE_CLOSED and not names_train and (rivals := [d for d, n in clean if d is not target and n + _unheard(d, e) >= top]):
            # "Gate 83 closed" fits the movement that names gate 83, but also one whose gate number was not made out.
            names = ", ".join("/".join(sorted(d.values("train"))) or "?" for d in [target, *rivals])
            target.notes.append(f"the {e.act.value} message may answer another movement whose particulars were not made out (could be: {names})")
            for d in [target, *rivals]:
                d.contested = True
        if len(best) > 1 or (target.contested and not names_train):
            target.ambiguous.append(e.id)
        return True
    # A movement that already has this message is not contradicted by one for another gate or train.
    near = [s for s in pool if len(s[2]) == 1 and (s[1] >= 1 or len(pool) == 1) and not s[0].has(e.act)]
    if near and e.act in (Act.READBACK, Act.GATE_CLOSED, Act.CANCELLED):
        # One particular disagrees: keep it here so the rules can report the contradiction.
        d, _, clash = max(near, key=lambda s: s[1])
        d.events.append(e)
        d.notes.append(f"{e.act.value} gives a different {clash[0]}")
        return True
    return False


def correlate(events: list[Event], line_gate: str | None = None, max_gap_s: float = 900.0) -> list[Draft]:
    """Group time-ordered events. `max_gap_s` closes a transaction nobody has mentioned for a while."""
    drafts: list[Draft] = []
    passed: list[Event] = []

    def opened_by(e: Event) -> Draft:
        recent = [p for p in passed if 0 <= _time(e) - _time(p) <= OPENING_LEAD_S]
        passed.clear()
        return Draft([*recent, e], line_gate=line_gate)

    for e in sorted((e for e in events if e.act is not Act.OTHER), key=_time):
        live = [d for d in drafts if _time(e) - d.last <= max_gap_s]
        scored: list[Scored] = [(d, *_fit(d, e)) for d in live]
        closing = [s for s in scored if s[0].has(*OPENERS)]
        if e.act in OPENERS:
            # The same movement repeated is one transaction; anything else opens a new one.
            same = [d for d, n, clash in closing if not clash and (n >= 2 or _continues(d, e)) and not d.has(Act.GATE_CLOSED, Act.CANCELLED)]
            if same:
                same[-1].events.append(e)
            else:
                drafts.append(Draft([e], line_gate=line_gate))
        elif e.act is Act.TRAIN_PASSED:
            passed.append(e)
            mine = [d for d, _, clash in scored if not clash and "train" in e.slots and d.values("train") & set(e.slots["train"].values)]
            if mine:
                mine[-1].events.append(e)
        elif e.act is Act.REQUEST_OPEN:
            drafts.append(opened_by(e))
        elif e.act is Act.PERMIT_OPEN:
            asked = [s for s in scored if s[0].has(Act.REQUEST_OPEN) and not s[0].has(Act.PERMIT_OPEN)]
            if not asked or not _attach(e, asked):
                drafts.append(opened_by(e))
        elif e.act is Act.DEPARTED:
            _attach(e, closing)  # informative only: stays unlinked if nothing fits
        elif e.act is Act.PREV_NOT_PASSED:
            # The train named is the earlier one, so only the gate has to agree.
            pool = [(d, 0, [c for c in clash if c == "gate"]) for d, _, clash in closing if not d.has(Act.GATE_CLOSED, Act.CANCELLED)]
            if not _attach(e, pool[-1:]):
                drafts.append(Draft([e], notes=["no matching instruction was found in the recordings supplied"], line_gate=line_gate))
        else:
            waiting = [s for s in closing if not s[0].has(Act.GATE_CLOSED)] if e.act is Act.GATE_CLOSED else closing
            fits = [s for s in closing if s[1] and not s[2]]
            if fits and not any(not s[2] for s in waiting):
                waiting = fits  # a repeated confirmation belongs to its own movement, not to a neighbour still waiting
            if not _attach(e, waiting or closing):
                drafts.append(Draft([e], notes=["no matching instruction was found in the recordings supplied"], line_gate=line_gate))
    return drafts
