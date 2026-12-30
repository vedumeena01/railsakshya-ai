"""Deterministic, versioned rule evaluation over every plausible reading of the evidence.

Recognisers mishear. So a rule is not run on one transcript but on every plausible
combination of the values it uses:

* all combinations fail   -> potential exception
* enough evidence passes  -> pass (threshold `clear_share` in the rule pack)
* otherwise               -> human review, with the one question that settles it

A missing event is reported only if the recordings really covered the time it was due.
No language model takes part in any decision here.
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from itertools import product
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, model_validator

from .correlate import OPENERS, Draft, letter_left_out
from .schema import DANGER, HEARD_AS_SHOWN, NO_DANGER, UNHEARD, UNRELATED, Act, CheckResult, Event, Evidence, Finding, Outcome, Question, Role, Segment, Slot, Transaction

R = CheckResult
# The message in which the other party is expected to say each particular again.
REPEATS = {"train": (Act.READBACK, Act.CANCELLED), "direction": (Act.READBACK,), "gate": (Act.GATE_CLOSED,)}
DOUBT_BELOW = 0.8  # recogniser confidence under which a message cannot support an accusation
FIELD_NAMES = {"train": "train number", "gate": "gate number", "direction": "direction", "pn": "private number"}


class Rule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str
    source: str
    check: Literal["required", "order", "agree", "pn_readback", "pn_distinct", "interval", "association", "trains_passed", "pn_fresh"]
    severity: Literal["deviation", "review", "info"] = "deviation"
    event: Act | None = None
    slot: str | None = None
    due_after: Act | None = None
    due_s: float | None = None
    later: bool = False  # only a message after `due_after` counts
    first: Act | None = None
    then: Act | None = None
    min_s: float | None = None
    max_s: float | None = None

    @model_validator(mode="after")
    def _complete(self) -> Rule:
        needs = {"required": ["event"], "order": ["first", "then"], "agree": ["slot"], "interval": ["min_s", "max_s"]}
        missing = [n for n in needs.get(self.check, []) if getattr(self, n) is None]
        if missing:
            raise ValueError(f"check '{self.check}' needs {missing}")
        if self.min_s is not None and self.max_s is not None and self.min_s > self.max_s:
            raise ValueError("min_s is greater than max_s")
        return self


class Scenario(BaseModel):
    title: str
    rules: list[str]


class RulePack(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    version: str
    status: Literal["DEMONSTRATION", "APPROVED"]
    title: str
    effective_from: date
    effective_to: date | None = None
    approved_by: str | None = None
    clear_share: float = 0.9
    sources: dict[str, str]
    rules: dict[str, Rule]
    scenarios: dict[str, Scenario]

    @model_validator(mode="after")
    def _consistent(self) -> RulePack:
        for name, s in self.scenarios.items():
            unknown = [r for r in s.rules if r not in self.rules]
            if unknown:
                raise ValueError(f"scenario {name} uses undefined rules {unknown}")
        for rid, r in self.rules.items():
            if r.source not in self.sources:
                raise ValueError(f"rule {rid} cites undefined source {r.source}")
        if self.status == "APPROVED" and not self.approved_by:
            raise ValueError("an APPROVED pack must name who approved it")
        if not 0.5 < self.clear_share <= 1:
            raise ValueError("clear_share must be above 0.5 and at most 1")
        return self


def load_pack(path: Path) -> RulePack:
    return RulePack.model_validate(yaml.safe_load(path.read_text("utf-8")))


def load_packs(folder: Path) -> list[RulePack]:
    return [load_pack(p) for p in sorted(folder.glob("*.yaml"))]


SPOKEN_OF = {Act.DEPARTED: "departure notice", Act.INSTRUCT_CLOSE: "instruction to close", Act.ASK_CLOSED: "request to confirm closure", Act.READBACK: "read-back", Act.GATE_CLOSED: "confirmation of closure",
             Act.PREV_NOT_PASSED: "report that the earlier train has not passed", Act.CANCELLED: "cancellation", Act.REQUEST_OPEN: "request to open", Act.PERMIT_OPEN: "permission to open",
             Act.TRAIN_PASSED: "report that the train has passed"}  # fmt: skip
IST = timezone(timedelta(hours=5, minutes=30))


def pack_for(packs: Sequence[RulePack], when: float | None) -> RulePack:
    """The pack in force on the day of the recording, in Indian time (today if the time is unknown)."""
    day = (datetime.fromtimestamp(when, IST) if when is not None else datetime.now(IST)).date()
    ok = [p for p in packs if p.effective_from <= day and (p.effective_to is None or day <= p.effective_to)]
    if not ok:
        raise LookupError(f"no rule pack is in force on {day}")
    return max(ok, key=lambda p: (p.effective_from, tuple(int(n) for n in p.version.split("."))))


@dataclass
class Coverage:
    """What the recordings can and cannot prove about silence."""

    until: float | None = None  # absolute time up to which every call was supplied
    segments: dict[str, Segment] = field(default_factory=dict)
    clock: dict[str, float] = field(default_factory=dict)  # recording id -> clock uncertainty
    base: dict[str, float | None] = field(default_factory=dict)  # recording id -> absolute start
    poor_audio: dict[str, list[str]] = field(default_factory=dict)  # recording id -> problems
    touched: frozenset[str] = frozenset()  # recordings in which a reviewer has already changed or confirmed something
    no_speech: dict[str, float] = field(default_factory=dict)  # recording id -> length, when nothing was heard in it
    loose: list[Event] = field(default_factory=list)  # understood, but tied to no opening message
    not_understood: list[Event] = field(default_factory=list)  # heard, transcribed, meaning unknown
    riddles: list[Event] = field(default_factory=list)  # checked by a person, meaning still unknown
    remarks: set[str] = field(default_factory=set)  # events with words that may report a danger, not yet judged by a person

    def absolute(self, seg: Segment) -> float:
        return (self.base.get(seg.recording_id) or 0.0) + seg.start


@dataclass
class _Ctx:
    draft: Draft
    pack: RulePack
    cover: Coverage
    earlier: Sequence[Draft] = ()
    everyone: Sequence[Draft] = ()

    def events(self, *acts: Act) -> list[Event]:
        return [e for e in self.draft.events if e.act in acts]

    def first(self, *acts: Act) -> Event | None:
        return next(iter(self.events(*acts)), None)

    def opener(self) -> Event | None:
        return self.first(*OPENERS)

    def evidence(self, *events: Event | None) -> list[Evidence]:
        return [
            Evidence(recording_id=e.recording_id, segment_id=e.segment_id, start=e.start, end=e.end, text=e.text, speaker_role=e.role)
            for e in events
            if e is not None
        ]


def _time(e: Event) -> float:
    return e.at if e.at is not None else e.start


def _answer(target: str, field_name: str, value: str) -> dict[str, str]:
    return {"target_id": target, "field": field_name, "value": value}


SAME_PERIOD_S = 600.0
OWN_NUMBER = "the number is the Gate Keeper's own"
ON_SHEET = "the number is on the sheet for this train"


def _question(e: Event, slot: Slot, who: str) -> Question:
    name, opts = FIELD_NAMES[slot.field], [v for v in slot.values if v != UNHEARD]
    prompt = f"Was the {name} said by the {who} {' or '.join(opts)}?" if opts and slot.well_formed else f"What {name} does the {who} say? It was recognised as '{slot.raw_text}'."
    return Question(field=slot.field, event_id=e.id, prompt=prompt, options=opts,
                    recording_id=e.recording_id, start=max(0.0, slot.start - 1.0), end=slot.end + 1.0,
                    answers={v: _answer(e.id, slot.field, v) for v in opts})  # fmt: skip


def _which(e: Event, name: str, prompt: str) -> Question:
    """Ask for a value nobody could make out. The reviewer types it, or says it was not said."""
    return Question(field=name, event_id=e.id, prompt=prompt, options=["not said"], recording_id=e.recording_id, start=e.start, end=e.end,
                    answers={"not said": _answer(e.id, "confirm", f"{name} not said")})  # fmt: skip


def _gives_no(e: Event, name: str) -> bool:
    """A person has settled that this message does not give this value."""
    if f"reviewer: {name} not said" in e.notes:
        return True
    # Checked words settle it only if the system understood all of them: "my number one two" may well be the private number.
    return e.reviewed and not any(n.startswith("number with no clear meaning") for n in e.notes)


def _tied(d: Draft, e: Event) -> bool:
    """The message names the gate, train or direction of the instruction it was filed under."""
    first = next((x for x in d.events if x.act in OPENERS), None)
    pairs = [(first.slots[n], e.slots[n]) for n in ("gate", "train", "direction") if first and n in first.slots and n in e.slots]
    return e is first or any(a.best == b.best != UNHEARD for a, b in pairs)


def _surplus(d: Draft, act: str | None) -> list[Event]:
    """Messages of one kind in one movement that give different private numbers: a misheard gate may have brought one here."""
    same = [e for e in d.events if e.act == act and "pn" in e.slots]
    return [e for e in same if not e.reviewed] if len({e.slots["pn"].best for e in same}) > 1 else []


def _shown(e: Event) -> Question:
    """Before anyone is accused on the strength of a doubtful message, a person checks all of it."""
    parts = [f"{FIELD_NAMES[n]} {e.slots[n].best if e.slots[n].best != UNHEARD else 'not made out'}" for n in ("gate", "train", "direction", "pn") if n in e.slots]
    prompt = f"Is this right and complete? The {_who(e)} gives the {SPOKEN_OF.get(e.act, 'message')}: {', '.join(parts) or 'no numbers'}. If not, type what is said."
    return Question(field="confirm", event_id=e.id, prompt=prompt, options=["yes"], recording_id=e.recording_id, start=e.start, end=e.end,
                    answers={"yes": _answer(e.id, "confirm", HEARD_AS_SHOWN)})  # fmt: skip


def _whose(ctx: _Ctx, e: Event) -> Question:
    """Which movement does a message answer that names no train?"""
    choices = {}
    for movement in ctx.everyone:
        first = next((x for x in movement.events if x.act in OPENERS), None)
        if first and first.recording_id and _time(first) <= _time(e):
            label = "train " + ("/".join(sorted(movement.values("train"))) or "?") + ", gate " + ("/".join(sorted(movement.values("gate"))) or "?")
            choices[label] = _answer(e.id, "association", first.id)
    return Question(field="association", event_id=e.id, prompt="Which movement does this message answer?", options=list(choices), recording_id=e.recording_id, start=e.start, end=e.end, answers=choices)


def _who(e: Event) -> str:
    return {Role.SM: "Station Master", Role.GK: "Gate Keeper"}.get(e.role, "speaker (role not established)")


def _doubts(ctx: _Ctx, events: Sequence[Event], about: str | None = None) -> list[tuple[str, str]]:
    """Reasons this evidence cannot support an accusation: (error source, explanation). A value typed by a person is not doubted."""
    out = []
    for e in events:
        if e.id in ctx.draft.ambiguous or (ctx.draft.contested and e.act is Act.GATE_CLOSED):
            out.append(("correlation", "the message could belong to more than one movement"))
        if e.id in ctx.cover.remarks:  # also when a person typed the words: nobody has said yet what the unknown ones mean
            out.append(("extraction", "the message has words that a person must hear first"))
        if not e.act_certain:  # typed words do not settle what kind of message they are
            out.append(("extraction", "the meaning of the message was inferred, not matched to a known phrase"))
        if e.reviewed:
            continue  # a person has settled what was said
        if e.role_basis == "conflict":
            out.append(("speaker", "the voice and the wording point to different people"))
        if about in e.slots and e.slots[about].method == "human":
            continue
        seg = ctx.cover.segments.get(e.segment_id)
        if ctx.cover.poor_audio.get(e.recording_id):
            out.append(("audio", "the recording quality is poor: " + "; ".join(ctx.cover.poor_audio[e.recording_id])))
        if seg and seg.overlap:
            out.append(("audio", "both parties are speaking at once"))
        if seg and seg.asr_confidence is not None and seg.asr_confidence < DOUBT_BELOW:
            out.append(("transcription", "speech recognition was unsure of this message"))
        if any(not s.well_formed for s in e.slots.values()):
            out.append(("transcription", "a number in the message is incomplete or badly formed"))
    return list(dict.fromkeys(out))


def _compare(ctx: _Ctx, rid: str, rule: Rule, pairs: list[tuple[Event, Slot, Event, Slot]], ok: Callable[[str, str], bool],
             good: str, bad: str) -> Finding:  # fmt: skip
    """Test a two-value rule on every plausible pair of readings."""
    involved = [e for a, _, b, _ in pairs for e in (a, b)]
    base: dict[str, Any] = {"rule_id": rid, "rule_title": rule.title, "rule_source": ctx.pack.sources[rule.source],
                            "evidence": ctx.evidence(*_unique(involved))}  # fmt: skip
    worst: Finding | None = None
    rank = {R.PASS: 0, R.HUMAN_REVIEW_REQUIRED: 1, R.CONFLICTING_EVIDENCE: 2, R.POTENTIAL_EXCEPTION: 3}
    for ea, sa, eb, sb in pairs:
        worlds = [(x, y, x.weight * y.weight) for x, y in product(sa.readings, sb.readings)]
        failing = [(x, y, w) for x, y, w in worlds if not ok(x.value, y.value)]
        total = sum(w for *_, w in worlds)
        share_ok = 1 - sum(w for *_, w in failing) / total
        counts = {"readings_tested": len(worlds), "readings_failing": len(failing)}
        malformed = not (sa.well_formed and sb.well_formed)
        if not failing or (share_ok >= ctx.pack.clear_share and ok(sa.best, sb.best)):
            f = Finding(**base, **counts, result=R.PASS, explanation=good.format(a=sa.best, b=sb.best))
        elif len(failing) == len(worlds) and not malformed and not (sa.checked and sb.checked):
            e, s = (eb, sb) if not sb.checked else (ea, sa)
            f = Finding(**base, **counts, result=R.HUMAN_REVIEW_REQUIRED, pivot_fields=[s.field], question=_question(e, s, _who(e)), error_source="transcription",
                        explanation=f"The transcript says: {bad.format(a=sa.best, b=sb.best)}. Not reported as a deviation because one transcript, with nothing to check it against, is not enough.")  # fmt: skip
        elif len(failing) == len(worlds) and not malformed:
            f = Finding(**base, **counts, result=R.POTENTIAL_EXCEPTION, explanation=bad.format(a=" or ".join(sa.values), b=" or ".join(sb.values)), error_source="protocol")
        else:
            # Ask about the side whose value is less settled; that is the pivot.
            e, s = (eb, sb) if (not sb.well_formed or len(sb.readings) >= len(sa.readings)) and (sa.well_formed or not sb.well_formed) else (ea, sa)
            f = Finding(**base, **counts, result=R.HUMAN_REVIEW_REQUIRED, pivot_fields=[s.field], question=_question(e, s, _who(e)), error_source="transcription",
                        explanation=f"The result depends on what was said: {bad.format(a=' or '.join(sa.values), b=' or '.join(sb.values))} fits some readings but not all.")  # fmt: skip
        if worst is None or rank[f.result] > rank[worst.result]:
            worst = f
    assert worst is not None
    return worst


def _unique(events: Sequence[Event]) -> list[Event]:
    return list({e.id: e for e in events}.values())


def _finding(ctx: _Ctx, rid: str, rule: Rule, result: CheckResult, why: str, events: Sequence[Event | None] = (), **kw: Any) -> Finding:
    return Finding(rule_id=rid, rule_title=rule.title, rule_source=ctx.pack.sources[rule.source], result=result, explanation=why,
                   evidence=ctx.evidence(*events), **kw)  # fmt: skip


def _missing(ctx: _Ctx, rid: str, rule: Rule, what: str, partial: Sequence[Event] = ()) -> Finding:
    """Decide whether silence is evidence of omission or just a gap in what we heard."""
    if rule.slot:
        # The message was there. Unless the system understood it by itself and without doubt, ask for the value.
        weak = [(e, d) for e in partial if not _gives_no(e, rule.slot) and ((d := _doubts(ctx, [e])) or e.act_method == "human")]
        if weak:
            e, why = weak[0]
            source, reason = why[0] if why else ("extraction", "its wording is not known to the system")
            q = _which(e, rule.slot, f"Which {FIELD_NAMES[rule.slot]} does the {_who(e)} give here, if any?")
            return _finding(ctx, rid, rule, R.HUMAN_REVIEW_REQUIRED, f"No {what} was recognised, but {reason}.", [e], question=q, pivot_fields=[rule.slot], error_source=source)
    if rule.event in OPENERS and ctx.opener() is None:
        return _finding(ctx, rid, rule, R.INSUFFICIENT_EVIDENCE, "The instruction that began this movement was not found or not understood.", ctx.draft.events[:1], error_source="correlation")
    anchor = (ctx.first(rule.due_after) if rule.due_after else ctx.opener()) or (ctx.draft.events[0] if ctx.draft.events else None)
    t0 = _time(anchor) if anchor else None
    due = None if t0 is None else t0 + (rule.due_s or 0) + 30.0
    if due is not None and (ctx.cover.until is None or ctx.cover.until < due) and rule.due_s:
        return _finding(ctx, rid, rule, R.INSUFFICIENT_EVIDENCE, f"No {what} was heard, but the recordings supplied do not cover the time it was due.", [anchor], error_source="audio")
    if t0 is not None:
        horizon = max(due or t0, ctx.draft.last)
        blank = [r for r, at in ctx.cover.base.items() if at is not None and r in ctx.cover.no_speech and t0 - 30 <= at <= horizon + 60]
        if blank:  # someone rang, but nothing could be made out: that is not proof of silence
            q = Question(field="speech", event_id=None, prompt=f"Can you hear the {what} in this call?", options=["yes", "no"], recording_id=blank[0], start=0.0, end=ctx.cover.no_speech[blank[0]],
                         answers={"no": _answer(blank[0], "speech", "no")})  # fmt: skip
            return _finding(ctx, rid, rule, R.HUMAN_REVIEW_REQUIRED, f"No {what} was recognised, but a call was recorded in which no speech could be made out.", [anchor], question=q, error_source="audio")
        mine = {e.id for e in ctx.draft.events}
        start = ctx.opener()
        if start is not None and not ctx.draft.values("gate"):  # nobody can be said to have failed to answer for an unknown gate
            if _gives_no(start, "gate"):
                return _finding(ctx, rid, rule, R.INSUFFICIENT_EVIDENCE, f"No {what} was recognised, but the instruction does not say which gate it is for.", [start], error_source="correlation")
            q = _which(start, "gate", "Which gate number does the instruction give, if any?")
            return _finding(ctx, rid, rule, R.HUMAN_REVIEW_REQUIRED, f"No {what} was recognised, but the gate in the instruction was not made out.", [start], question=q, pivot_fields=["gate"], error_source="transcription")
        # A doubtful message filed under another movement may be the very one that seems to be missing.
        others = [(m, e) for m in ctx.everyone if m is not ctx.draft for e in m.events if t0 - 30 <= _time(e) <= horizon + 60 and f"reviewer: {UNRELATED}" not in e.notes]
        unsure = [e for m, e in others if not e.reviewed and (_doubts(ctx, [e]) or (e.act is rule.event and not _tied(m, e)))]
        if unsure:
            return _finding(ctx, rid, rule, R.HUMAN_REVIEW_REQUIRED, f"No {what} was recognised for this movement, but a doubtful message was heard in the same period.", [anchor, unsure[0]],
                            question=_shown(unsure[0]), error_source="transcription")  # fmt: skip
        extra = [e for m in ctx.everyone if m is not ctx.draft for e in _surplus(m, rule.event) if t0 - 30 <= _time(e) <= horizon + 60]
        if extra:
            return _finding(ctx, rid, rule, R.HUMAN_REVIEW_REQUIRED, f"No {what} was recognised for this movement, but another movement has two with different private numbers.", [anchor, *extra],
                            question=_shown(extra[0]), error_source="correlation")  # fmt: skip
        claimed = [e for m, e in others if e.act is rule.event and (e.id in m.ambiguous or not _tied(m, e))]
        if claimed:
            return _finding(ctx, rid, rule, R.HUMAN_REVIEW_REQUIRED, f"No {what} is tied to this movement, but one was heard that does not say which movement it answers.", [anchor, claimed[0]],
                            question=_whose(ctx, claimed[0]), error_source="correlation")  # fmt: skip
        stray = [e for e in ctx.cover.loose if f"reviewer: {UNRELATED}" not in e.notes and e.act in (rule.event, Act.CANCELLED, Act.PREV_NOT_PASSED) and e.id not in mine and t0 - 30 <= _time(e) <= horizon + 60]
        if stray:  # probably this very message, with a number misheard on one side
            e = stray[0]
            q = Question(field="association", event_id=e.id, prompt="Does this message belong to this movement? Its numbers do not match any instruction.", options=["yes", "no"], recording_id=e.recording_id, start=e.start, end=e.end,
                         answers={"yes": _answer(e.id, "association", ctx.draft.events[0].id), "no": _answer(e.id, "confirm", UNRELATED)})  # fmt: skip
            return _finding(ctx, rid, rule, R.HUMAN_REVIEW_REQUIRED, f"No {what} matches this movement, but one was heard whose numbers fit no instruction.", [anchor, e], question=q, error_source="correlation")
        unclear = [s for s in ctx.cover.segments.values() if not s.intelligible and t0 - 30 <= ctx.cover.absolute(s) <= horizon + 60]
        if not unclear:
            # So may a message of this movement whose meaning was only guessed, or that has unknown words.
            guessed = [e for e in ctx.draft.events if e is not anchor and e.act is not rule.event and e.act not in OPENERS and not e.reviewed and (not e.act_certain or e.id in ctx.cover.remarks)]
            puzzling = [e for e in [*ctx.cover.not_understood, *guessed] if f"reviewer: not {rule.event}" not in e.notes and t0 - 30 <= _time(e) <= horizon + 60]
            if puzzling:
                e = puzzling[0]
                q = Question(field="act", event_id=e.id, prompt=f"Is this message the {what}?", options=["yes", "no"], recording_id=e.recording_id, start=e.start, end=e.end,
                             answers={"yes": _answer(e.id, "act", str(rule.event)), "no": _answer(e.id, "confirm", f"not {rule.event}")})  # fmt: skip
                return _finding(ctx, rid, rule, R.HUMAN_REVIEW_REQUIRED, f"No {what} was recognised, but {len(puzzling)} message(s) used wording the system does not know.", [anchor, e], question=q, error_source="extraction")
        if unclear:
            s = unclear[0]
            q = Question(field="speech", event_id=None, prompt=f"Is a {what} spoken in this unclear passage?", options=["yes", "no"], recording_id=s.recording_id, start=s.start, end=s.end,
                         answers={"no": _answer(s.id, "speech", "no")})  # fmt: skip
            return _finding(ctx, rid, rule, R.HUMAN_REVIEW_REQUIRED, f"No {what} was recognised, but {len(unclear)} passage(s) of speech could not be made out.", [anchor], question=q, error_source="audio")
    return _finding(ctx, rid, rule, R.MISSING_INFORMATION, f"No {what} was found in the recordings.", [anchor], error_source="protocol")


def _check(ctx: _Ctx, rid: str, rule: Rule) -> Finding:
    instr, d = ctx.opener(), ctx.draft
    if rule.check == "required":
        assert rule.event
        label = SPOKEN_OF.get(rule.event, rule.event.value.replace("_", " ").lower()) + (" with a private number" if rule.slot == "pn" else "")
        found = ctx.events(rule.event)
        if rule.later and rule.due_after and (start := ctx.first(rule.due_after)):
            found = [e for e in found if _time(e) > _time(start)]
        if not found:
            return _missing(ctx, rid, rule, label)
        if rule.slot:
            having = [e for e in found if rule.slot in e.slots and e.pn_kind != "readback"]
            if not having:
                return _missing(ctx, rid, rule, label, found)
            slot = having[0].slots[rule.slot]
            if not slot.well_formed:
                return _finding(ctx, rid, rule, R.HUMAN_REVIEW_REQUIRED, f"The {FIELD_NAMES[rule.slot]} is incomplete: heard '{slot.raw_text}'.", having[:1],
                                question=_question(having[0], slot, _who(having[0])), pivot_fields=[rule.slot], error_source="transcription")  # fmt: skip
            return _finding(ctx, rid, rule, R.PASS, f"Heard: {slot.best}.", having[:1])
        return _finding(ctx, rid, rule, R.PASS, "Heard.", found[:1])
    if rule.check == "order":
        assert rule.first and rule.then
        a, b = ctx.first(rule.first), ctx.first(rule.then)
        if not a or not b:
            return _finding(ctx, rid, rule, R.NOT_APPLICABLE, "One of the two messages is absent, so their order cannot be judged.")
        ok = _time(a) <= _time(b)
        return _finding(ctx, rid, rule, R.PASS if ok else R.POTENTIAL_EXCEPTION, "In order." if ok else f"{rule.then.value} was said before {rule.first.value}.", [a, b],
                        error_source=None if ok else "protocol")  # fmt: skip
    if rule.check == "agree":
        assert rule.slot
        name = FIELD_NAMES[rule.slot]
        if instr is None:
            return _finding(ctx, rid, rule, R.NOT_APPLICABLE, f"There is no instruction whose {name} could be compared.")
        if rule.slot not in instr.slots:  # not heard is not the same as in order
            if _gives_no(instr, rule.slot):
                return _finding(ctx, rid, rule, R.NOT_APPLICABLE, f"A reviewer confirmed that the instruction gives no {name}.", [instr])
            q = _which(instr, rule.slot, f"Which {name} does the instruction give, if any?")
            return _finding(ctx, rid, rule, R.HUMAN_REVIEW_REQUIRED, f"No {name} was made out in the instruction, so it cannot be compared.", [instr], question=q, pivot_fields=[rule.slot], error_source="transcription")
        pairs = [
            (instr, instr.slots[rule.slot], e, e.slots[rule.slot])
            for e in ctx.events(Act.READBACK, Act.GATE_CLOSED, Act.CANCELLED)
            if rule.slot in e.slots and e.slots[rule.slot].method != "inherited"
        ]
        if not pairs:
            due = ctx.first(*REPEATS.get(rule.slot, ()))
            if due is None or _gives_no(due, rule.slot):
                return _finding(ctx, rid, rule, R.NOT_APPLICABLE, f"No message in which the other party would repeat the {name} was found.", [instr])
            q = _which(due, rule.slot, f"Which {name} does this message give, if any?")
            return _finding(ctx, rid, rule, R.HUMAN_REVIEW_REQUIRED, f"The reply was heard, but no {name} was made out in it, so agreement is not shown.", [instr, due], question=q, pivot_fields=[rule.slot], error_source="transcription")
        for a, sa, b, sb in pairs:
            if rule.slot == "gate" and letter_left_out(sa.best, sb.best):
                e, s = (a, sa) if sa.best < sb.best else (b, sb)  # the one without the letter
                ask = Question(field="gate", event_id=e.id, prompt=f"Is a letter spoken after gate number {s.best}?", options=sorted({sa.best, sb.best}), recording_id=e.recording_id, start=max(0.0, s.start - 1.0), end=s.end + 1.0,
                             answers={v: _answer(e.id, "gate", v) for v in sorted({sa.best, sb.best})}) if s.method != "human" else None  # fmt: skip
                return _finding(ctx, rid, rule, R.HUMAN_REVIEW_REQUIRED, f"One party said gate {sa.best}, the other {sb.best}. These can be two different gates.", [a, b], question=ask, pivot_fields=["gate"], error_source="transcription")
        return _compare(ctx, rid, rule, pairs, lambda x, y: x == y, "Both parties said {a}.", "instructed {a}, repeated as {b}")
    if rule.check in ("pn_readback", "pn_distinct"):
        giver = next((e for e in d.events if e.pn_kind == "master" and "pn" in e.slots), None)
        kind = "readback" if rule.check == "pn_readback" else "gate"
        other = next((e for e in d.events if e.pn_kind == kind and "pn" in e.slots), None)
        if not giver or not other:
            reply = ctx.first(Act.READBACK)
            if kind == "readback" and giver and reply and "pn" not in reply.slots and not _gives_no(reply, "pn"):
                q = _which(reply, "pn", "Which private number does this reply repeat, if any?")
                return _finding(ctx, rid, rule, R.HUMAN_REVIEW_REQUIRED, "The reply was heard, but no private number was made out in it.", [giver, reply], question=q, pivot_fields=["pn"], error_source="transcription")
            return _finding(ctx, rid, rule, R.NOT_APPLICABLE, "Both private numbers are needed for this check." if kind == "gate" else "The Master PN was not repeated back.")
        pair = [(giver, giver.slots["pn"], other, other.slots["pn"])]
        if kind == "readback":
            return _compare(ctx, rid, rule, pair, lambda x, y: x == y, "Master PN {a} repeated correctly.", "Master PN {a} repeated as {b}")
        if f"reviewer: {OWN_NUMBER}" in other.notes:
            return _finding(ctx, rid, rule, R.PASS, "A reviewer confirmed that this number is the Gate Keeper's own.", [giver, other])
        f = _compare(ctx, rid, rule, pair, lambda x, y: x != y, "Separate numbers: Master PN {a}, Gate PN {b}.", "the same number {a} was given as both Master PN and Gate PN")
        if f.result is R.POTENTIAL_EXCEPTION:
            f.question = Question(field="confirm", event_id=other.id, prompt="Both private numbers are the same. Is this number really on the Gate Keeper's own sheet? If not, escalate it.", options=["yes"],
                                  recording_id=other.recording_id, start=other.start, end=other.end, answers={"yes": _answer(other.id, "confirm", OWN_NUMBER)})  # fmt: skip
        return f
    if rule.check == "interval":
        return _interval(ctx, rid, rule)
    if rule.check == "trains_passed":
        return _trains_passed(ctx, rid, rule)
    if rule.check == "pn_fresh":
        return _pn_fresh(ctx, rid, rule)
    if d.ambiguous:
        amb = [e for e in d.events if e.id in d.ambiguous]
        return _finding(ctx, rid, rule, R.CONFLICTING_EVIDENCE, " ".join(d.notes), amb, question=_whose(ctx, amb[0]), error_source="correlation")
    if instr is None and not ctx.events(Act.REQUEST_OPEN, Act.PERMIT_OPEN):
        return _finding(ctx, rid, rule, R.INSUFFICIENT_EVIDENCE, " ".join(d.notes) or "No opening instruction was found.", d.events, error_source="correlation")
    if any("may belong here" in n for n in d.notes):
        return _finding(ctx, rid, rule, R.CONFLICTING_EVIDENCE, " ".join(d.notes), [instr], error_source="correlation")
    return _finding(ctx, rid, rule, R.PASS, "Every message is tied to this movement.")


def pn_times(ctx: _Ctx) -> tuple[tuple[float, float], tuple[float, float], Event, Event] | None:
    """Earliest and latest moments the Master PN ended and the Gate PN began."""
    a = next((e for e in ctx.draft.events if e.act in OPENERS), None)
    b = next((e for e in ctx.draft.events if e.act is Act.GATE_CLOSED and ("pn" in e.slots)), None)
    if a is None or b is None or (a.recording_id != b.recording_id and (a.at is None or b.at is None)):
        return None

    def window(e: Event, edge: str) -> tuple[float, float]:
        offset = (e.at - e.start) if e.at is not None else 0.0
        slot = e.slots.get("pn")
        if slot is not None and slot.time_precision != "segment":
            t = slot.end if edge == "end" else slot.start
            lo, hi = t - slot.tolerance_s, t + slot.tolerance_s
        else:
            lo, hi = e.start, e.end
        slack = ctx.cover.clock.get(e.recording_id, 0.0) if a.recording_id != b.recording_id else 0.0
        return lo + offset - slack, hi + offset + slack

    return window(a, "end"), window(b, "start"), a, b


def _interval(ctx: _Ctx, rid: str, rule: Rule) -> Finding:
    assert rule.min_s is not None and rule.max_s is not None
    found = pn_times(ctx)
    if found is None:
        both = ctx.opener() and any(e.act is Act.GATE_CLOSED and "pn" in e.slots for e in ctx.draft.events)
        if both:
            return _finding(ctx, rid, rule, R.INSUFFICIENT_EVIDENCE, "The two calls have no reliable start times, so the interval cannot be measured.", ctx.draft.events, error_source="audio")
        return _finding(ctx, rid, rule, R.NOT_APPLICABLE, "Both private numbers are needed to measure the interval.")
    (alo, ahi), (blo, bhi), a, b = found
    if extra := _surplus(ctx.draft, Act.GATE_CLOSED):
        return _finding(ctx, rid, rule, R.HUMAN_REVIEW_REQUIRED, "Two confirmations with different private numbers were heard, so it is not clear which one to measure.", [a, *extra], question=_shown(extra[0]), error_source="correlation")
    lo, hi = blo - ahi, bhi - alo
    mid, pm = (lo + hi) / 2, (hi - lo) / 2
    text = f"{mid:.0f} s (±{pm:.1f} s); expected {rule.min_s:.0f} to {rule.max_s:.0f} s"
    if "reviewer: interval inside" in b.notes or "reviewer: interval outside" in b.notes:
        inside = "reviewer: interval inside" in b.notes
        return _finding(ctx, rid, rule, R.PASS if inside else R.POTENTIAL_EXCEPTION, f"{text}. Reviewer: {'inside' if inside else 'outside'} the window.", [a, b], error_source=None if inside else "protocol")
    if rule.min_s <= lo and hi <= rule.max_s:
        return _finding(ctx, rid, rule, R.PASS, text + ".", [a, b])
    if hi < rule.min_s or lo > rule.max_s:
        # Measuring to the wrong confirmation looks exactly like bad timing, so none may be left unplaced.
        homeless = [e for m in ctx.everyone for e in m.events
                    if e.act is Act.GATE_CLOSED and not e.reviewed and abs(_time(e) - _time(b)) <= rule.max_s and (not m.has(*OPENERS) or ("gate" in e.slots and not m.values("gate") & set(e.slots["gate"].values)))]  # fmt: skip
        if homeless:
            return _finding(ctx, rid, rule, R.HUMAN_REVIEW_REQUIRED, text + ". A confirmation from the same period names a gate that fits no instruction, so it is not clear which one to measure.", [a, b, homeless[0]],
                            question=_shown(homeless[0]), error_source="correlation")  # fmt: skip
    if hi < rule.min_s:
        return _finding(ctx, rid, rule, R.POTENTIAL_EXCEPTION, text + ". Early: the assurance may have been given before the gate was closed.", [a, b], error_source="protocol")
    if lo > rule.max_s:
        return _finding(ctx, rid, rule, R.POTENTIAL_EXCEPTION, text + ". Late.", [a, b], error_source="protocol")
    q = Question(field="interval", event_id=b.id, prompt="Is the interval inside the window? It is too close to the limit to measure automatically.", options=["inside", "outside"],
                 recording_id=b.recording_id, start=b.start, end=b.end, answers={v: _answer(b.id, "interval", v) for v in ("inside", "outside")})  # fmt: skip
    return _finding(ctx, rid, rule, R.HUMAN_REVIEW_REQUIRED, text + ". The measurement is too close to the limit to call.", [a, b], question=q, pivot_fields=["interval"], error_source="audio")


def _pn_fresh(ctx: _Ctx, rid: str, rule: Rule) -> Finding:
    """Did either party give the number of the movement before this one again?"""
    before = next((d for d in reversed(ctx.earlier) if d.has(*OPENERS) and d.values("gate") & ctx.draft.values("gate")), None)
    if before is None:
        return _finding(ctx, rid, rule, R.NOT_APPLICABLE, "No earlier movement at this gate is in the recordings supplied.")
    seen = False
    for acts in ((Act.GATE_CLOSED,), tuple(OPENERS)):
        old, new = (next((e for e in d.events if e.act in acts and "pn" in e.slots and e.slots["pn"].well_formed), None) for d in (before, ctx.draft))
        if old is None or new is None:
            continue
        seen = True
        if old.slots["pn"].best != new.slots["pn"].best or old.slots["pn"].best == UNHEARD or f"reviewer: {ON_SHEET}" in new.notes:
            continue
        v = new.slots["pn"].best
        q = Question(field="confirm", event_id=new.id, prompt=f"The {_who(new)} gives {v}, the same number as for the train before. Is it really the number on the sheet for this train? If not, escalate it.", options=["yes"],
                     recording_id=new.recording_id, start=new.start, end=new.end, answers={"yes": _answer(new.id, "confirm", ON_SHEET)})  # fmt: skip
        return _finding(ctx, rid, rule, R.HUMAN_REVIEW_REQUIRED, f"The {_who(new)} gave {v} for the previous movement at this gate too. By chance this happens about once in {10 ** len(v)} calls.", [old, new], question=q, error_source="protocol")
    if not seen:
        return _finding(ctx, rid, rule, R.NOT_APPLICABLE, "The two movements have no private numbers to compare.")
    return _finding(ctx, rid, rule, R.PASS, "The numbers differ from those of the movement before.")


def _trains_passed(ctx: _Ctx, rid: str, rule: Rule) -> Finding:
    """Before opening: was every train that closed this gate reported to have passed?"""
    permit = ctx.first(Act.PERMIT_OPEN)
    gate = ctx.draft.values("gate")
    if permit is None or not gate:
        return _finding(ctx, rid, rule, R.NOT_APPLICABLE, "No permission to open was given, or the gate is not known.")
    closed = [d for d in ctx.earlier if d.values("gate") & gate and d.has(Act.GATE_CLOSED) and not d.has(Act.CANCELLED)]
    last_open = max((d.last for d in ctx.earlier if d.values("gate") & gate and d.has(Act.PERMIT_OPEN)), default=float("-inf"))
    due = [d for d in closed if d.last > last_open and d.values("train")]
    if not due:
        return _finding(ctx, rid, rule, R.NOT_APPLICABLE, "No closure for this gate appears in the recordings supplied.")
    reports = [e for d in (*ctx.earlier, ctx.draft) for e in d.events if e.act is Act.TRAIN_PASSED and _time(e) <= _time(permit) and "train" in e.slots]
    open_ = [d for d in due if not any(d.values("train") & set(e.slots["train"].values) for e in reports)]
    if not open_:
        return _finding(ctx, rid, rule, R.PASS, "Every train that closed this gate was reported to have passed.", [permit])
    names = ", ".join("/".join(sorted(d.values("train"))) for d in open_)
    return _finding(ctx, rid, rule, R.MISSING_INFORMATION, f"Opening was permitted, but no report that train {names} had passed was heard.", [*(d.events[0] for d in open_), permit], error_source="protocol")


def identify_scenario(d: Draft, earlier: Sequence[Draft], reopen_window_s: float = 7200.0) -> str:
    if d.has(Act.REQUEST_OPEN, Act.PERMIT_OPEN):
        return "PERMISSION_TO_OPEN"
    if d.has(Act.CANCELLED):
        return "MOVEMENT_CANCELLED"
    if d.has(Act.PREV_NOT_PASSED):
        return "PREVIOUS_TRAIN_NOT_PASSED"
    if d.has(Act.ASK_CLOSED):
        return "CLOSURE_CONFIRMATION"
    if d.has(Act.INSTRUCT_CLOSE):
        start = _time(d.events[0])
        for p in reversed(earlier):
            same_gate = d.values("gate") & p.values("gate")
            if same_gate and p.has(Act.INSTRUCT_CLOSE):
                break  # already closed again since any earlier opening
            if same_gate and p.has(Act.PERMIT_OPEN) and 0 <= start - p.last <= reopen_window_s:
                return "RECLOSURE_AFTER_OPENING"
        return "NORMAL_CLOSURE"
    return "UNIDENTIFIED"


DECIDED_BY = {  # the messages that made identify_scenario choose this scenario
    "PERMISSION_TO_OPEN": {Act.REQUEST_OPEN, Act.PERMIT_OPEN}, "MOVEMENT_CANCELLED": {Act.CANCELLED}, "PREVIOUS_TRAIN_NOT_PASSED": {Act.PREV_NOT_PASSED},
    "CLOSURE_CONFIRMATION": {Act.ASK_CLOSED}, "NORMAL_CLOSURE": {Act.INSTRUCT_CLOSE}, "RECLOSURE_AFTER_OPENING": {Act.INSTRUCT_CLOSE},
}  # fmt: skip


def remark(ctx: _Ctx, e: Event) -> Finding:
    """Numbers and times say nothing about a lorry on the track. Built in, so that no rule pack can switch it off."""
    words = " … ".join(dict.fromkeys(e.unexplained))
    base: dict[str, Any] = {"rule_id": "S04", "rule_title": "Everything said is accounted for", "rule_source": "Engine", "result": R.HUMAN_REVIEW_REQUIRED, "evidence": ctx.evidence(e), "error_source": "extraction"}
    if f"reviewer: {DANGER}" in e.notes:
        return Finding(**base, explanation="A reviewer heard a sign of danger in this message. Escalate it; the figures of the call do not settle this.")
    why = f"The message may report {e.warning}: \"{words}\"." if e.warning else f"The message has words the system does not know: \"{words}\"."
    q = Question(field="remark", event_id=e.id, prompt=f"Listen to the whole message. Does it report anything unsafe or unusual? It was recognised as \"{e.text}\".", options=[NO_DANGER, DANGER],
                 recording_id=e.recording_id, start=e.start, end=e.end, answers={v: _answer(e.id, "confirm", v) for v in (NO_DANGER, DANGER)})  # fmt: skip
    return Finding(**base, explanation=why + " The rules cover only numbers, order and times, so a person must hear it.", question=q)


def evaluate(d: Draft, scenario: str, pack: RulePack, cover: Coverage, tid: str, earlier: Sequence[Draft] = (), everyone: Sequence[Draft] = ()) -> Transaction:
    ctx = _Ctx(d, pack, cover, earlier, everyone)
    findings: list[Finding] = []
    severity: dict[str, str] = {}
    chosen_by = [e for e in d.events if e.act in DECIDED_BY.get(scenario, set())]
    supposed = "the message that shows what kind of call this is was not heard clearly" if chosen_by and all(_doubts(ctx, [e]) for e in chosen_by) else ""
    if any(_time(d.events[0]) - SAME_PERIOD_S <= _time(e) <= d.last + SAME_PERIOD_S for e in cover.riddles):  # it may be a cancellation, or the instruction another reply answers
        supposed = "nobody has said yet what kind of message another one from the same period is"
    for rid in pack.scenarios[scenario].rules if scenario in pack.scenarios else []:
        rule = pack.rules[rid]
        severity[rid] = rule.severity
        f = _check(ctx, rid, rule)
        if f.result in (R.POTENTIAL_EXCEPTION, R.MISSING_INFORMATION):
            used = {(e.recording_id, e.segment_id) for e in f.evidence}
            about = rule.slot if rule.check == "agree" else "pn" if rule.check in ("pn_readback", "pn_distinct") else None
            # An incomplete message of the kind that seems to be missing is evidence too.
            basis = [e for e in d.events if (e.recording_id, e.segment_id) in used or (f.result is R.MISSING_INFORMATION and e.act is rule.event)]
            shaky = [e for e in basis if _doubts(ctx, [e], about)]
            doubts = _doubts(ctx, shaky, about)
            if not doubts and any(e.recording_id in cover.touched for e in d.events):
                # Once a person is involved, only messages that person has checked whole can support a deviation.
                shaky = [e for e in basis if not e.reviewed]
                doubts = [("transcription", "nobody has checked this message yet")] if shaky else []
                if not doubts:  # what was checked is right, but a misheard neighbour may be the message that belongs here
                    first, last = min(map(_time, basis), default=0.0), max(map(_time, basis), default=0.0)
                    near = [e for m in ctx.everyone if m is not d for e in m.events] + cover.not_understood
                    shaky = [e for e in near if not e.reviewed and first - 60 <= _time(e) <= last + (rule.due_s or 0) + 60]
                    doubts = [("correlation", "another message from the same period, which may belong to this movement, has not been checked")] if shaky else []
            if supposed and not doubts:
                doubts = [("extraction", supposed)]
            if doubts:
                f.question = f.question or next((_whose(ctx, e) if e.id in d.ambiguous else _shown(e) for e in shaky if e.id in d.ambiguous or not e.reviewed), None)
                f.result = R.HUMAN_REVIEW_REQUIRED
                f.error_source = doubts[0][0]
                f.explanation += " Not reported as a deviation because " + "; ".join(t for _, t in doubts) + "."
        findings.append(f)
    if scenario not in pack.scenarios:
        unchecked = next((e for e in d.events if not e.reviewed), None)
        findings.append(Finding(rule_id="S00", rule_title="Operating scenario is identified", rule_source="Engine", result=R.HUMAN_REVIEW_REQUIRED, evidence=ctx.evidence(*d.events), question=_shown(unchecked) if unchecked else None,
                                explanation="The messages do not match any configured scenario. " + " ".join(d.notes), error_source="extraction"))  # fmt: skip
        severity["S00"] = "deviation"
    bad = {R.POTENTIAL_EXCEPTION, R.MISSING_INFORMATION}
    fine = {R.PASS, R.NOT_APPLICABLE}
    # A departure notice is assurance only: nothing is decided by it, so a guessed one is harmless.
    guessed = [e for e in d.events if not e.act_certain and e.act is not Act.DEPARTED]
    if guessed:
        findings.append(Finding(rule_id="S01", rule_title="Wording is recognised", rule_source="Engine", result=R.HUMAN_REVIEW_REQUIRED, evidence=ctx.evidence(*guessed), error_source="extraction",
                                explanation="The meaning of some messages was inferred from similar wording and needs confirmation.",
                                question=Question(field="act", event_id=guessed[0].id, prompt=f"Is this message the {SPOKEN_OF[guessed[0].act]}?", options=["yes", "no"],
                                                  recording_id=guessed[0].recording_id, start=guessed[0].start, end=guessed[0].end,
                                                  answers={"yes": _answer(guessed[0].id, "act", guessed[0].act.value), "no": _answer(guessed[0].id, "act", Act.OTHER.value)})))  # fmt: skip
        severity["S01"] = "review"
    if said := [e for e in d.events if e.id in cover.remarks]:
        findings.append(remark(ctx, min(said, key=lambda e: e.warning is None)))
        severity["S04"] = "review"
    hard = [f for f in findings if f.result in bad and severity[f.rule_id] == "deviation"]
    soft = [f for f in findings if f.result not in fine and severity[f.rule_id] != "info" and f not in hard]
    outcome = Outcome.POTENTIAL_DEVIATION if hard else Outcome.REVIEW_REQUIRED if soft else Outcome.COMPLIANT

    def one(name: str) -> str | None:
        v = d.values(name)
        slots = [e.slots[name] for e in d.events if name in e.slots and e.slots[name].best != UNHEARD]
        whole = next((s.best for s in slots if s.well_formed), None)
        return whole if whole or slots else next(iter(v), None)  # a five-digit "gate" is a misheard train number, not a gate

    def pn(kind: str) -> str | None:
        return next((e.slots["pn"].best for e in d.events if e.pn_kind == kind and "pn" in e.slots and e.slots["pn"].best != UNHEARD), None)

    times = pn_times(ctx)
    return Transaction(
        id=tid, gate=one("gate"), train=one("train"), direction=one("direction"), scenario=scenario,
        scenario_title=pack.scenarios[scenario].title if scenario in pack.scenarios else "Not identified",
        event_ids=[e.id for e in d.events], association="ambiguous" if d.ambiguous else "clear" if ctx.opener() or d.has(Act.REQUEST_OPEN, Act.PERMIT_OPEN) else "incomplete",
        association_notes=d.notes, master_pn=pn("master"), gate_pn=pn("gate"),
        instruction_at=sum(times[0]) / 2 if times else None, confirmation_at=sum(times[1]) / 2 if times else None,
        interval_s=round((sum(times[1]) - sum(times[0])) / 2, 1) if times else None,
        interval_uncertainty_s=round((times[1][1] - times[0][0] - times[1][0] + times[0][1]) / 2, 1) if times else None,
        outcome=outcome, findings=findings, rulepack=pack.id, rulepack_version=pack.version,
    )  # fmt: skip
