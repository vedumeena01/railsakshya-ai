"""From segments (or audio) to evaluated transactions."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from pydantic import BaseModel

from . import __version__
from .asr.base import PhraseScorer, Word
from .correlate import OPENERS, correlate
from .extract import ExtractConfig, extract_events, normalise
from .intent import classify
from .roles import assign_roles
from .rules import Coverage, RulePack, evaluate, identify_scenario, pack_for
from .schema import ACT_ROLE, HEARD_AS_SHOWN, HUMAN_TRANSCRIPT, NO_DANGER, NOTHING_NEW, Act, Analysis, Event, Outcome, Reading, RecordingInfo, Role, Segment, Slot, Transaction

MIN_WORDS = 4  # a message this long without a recognised meaning may be the one that seems to be missing
ONE_BREATH_S = 1.5  # a longer pause may be a new message


class Correction(BaseModel):
    """A reviewer's answer. Stored separately; the original prediction is never overwritten."""

    target_id: str  # event id; segment id, or id of a recording without segments, for "text" and "speech"
    field: str  # gate | train | direction | pn | act | role | association | speech | interval | confirm | text
    value: str
    reviewer: str = "unknown"
    note: str = ""


@dataclass
class EngineConfig:
    extract: ExtractConfig = field(default_factory=lambda: ExtractConfig(classifier=classify))
    max_gap_s: float = 900.0
    use_alternatives: bool = True  # False = trust the single best transcript (baseline for benchmarks)
    unknown_words: int = 2  # this many words of one machine transcript that nothing explains send it to a person (1 would send half of the correct calls)


@dataclass
class Heard:
    """What the recogniser returned for one segment, when it returns more than text."""

    words: list[Word] | None = None
    scorer: PhraseScorer | None = None


def retype(events: list[Event], segments: list[Segment], recordings: Sequence[RecordingInfo], corrections: Sequence[Correction], cfg: EngineConfig) -> tuple[list[Event], list[Segment]]:
    """Replace a passage with what a reviewer heard, one message per line, and extract its events again."""
    typed = {c.target_id: c.value for c in corrections if c.field == "text"}
    if not typed:
        return events, segments
    for r in recordings:  # a person can hear speech where the system found none
        if r.id in typed and not any(s.recording_id == r.id for s in segments):
            blank = Segment(id=f"{r.id}.s0", recording_id=r.id, start=0.0, end=r.quality.duration_s if r.quality else 0.0, speaker="S0", text="", asr_provider=HUMAN_TRANSCRIPT, asr_model="")
            segments = [*segments, blank]
            typed[blank.id] = typed.pop(r.id)
    known = {s.id for s in segments}
    if missing := set(typed) - known:
        raise KeyError(sorted(missing)[0])
    bases = {r.id: r.started_at for r in recordings}
    out = [e for e in events if e.segment_id not in typed]
    renewed = []
    for s in segments:
        if s.id in typed:
            text, heard = typed[s.id], list[Event]()
            s = s.model_copy(update={"text": text, "normalized": normalise(text), "asr_provider": HUMAN_TRANSCRIPT, "asr_model": "", "asr_confidence": None, "second_text": None, "intelligible": True})
            at = bases.get(s.recording_id)
            lines, share, n = [t.strip() for t in text.splitlines() if t.strip()], (s.end - s.start) / max(1, len(text)), 0
            begin = s.start
            for line in lines:
                part = s.model_copy(update={"text": line, "start": round(begin, 3), "end": round(min(s.end, begin + share * (len(line) + 1)), 3)})
                begin = part.end
                for e in extract_events(part, None, None, cfg.extract):
                    n += 1
                    e.id = f"{s.id}.e{n}"
                    heard.append(e)
            for e in heard:
                e.reviewed, e.act_certain, e.at = True, e.act_certain and e.act is not Act.OTHER, None if at is None else at + e.start
                e.role = ACT_ROLE.get(e.act, s.role)
                e.role_basis = "human"
                out.append(e)
        renewed.append(s)
    return sorted(out, key=lambda e: (e.recording_id, e.start)), renewed


def _one_breath(events: list[Event], segments: Sequence[Segment]) -> None:
    """"Okay sir, train 12345" (pause) "your private number 47 noted" is one read-back in two passages. The
    second half says plainly what it is, so the first half is not a guess any more."""
    told = {s.id: s for s in segments}
    sure = [e for e in events if e.act is Act.READBACK and e.act_certain]
    for e in events:
        if e.act is Act.READBACK and not e.act_certain and "train" in e.slots:
            a = told[e.segment_id]
            for other in sure:
                b = told[other.segment_id]
                if a.recording_id == b.recording_id and a.speaker == b.speaker and 0 <= b.start - a.end <= ONE_BREATH_S and "train" not in other.slots:
                    e.act_certain = True
                    e.notes.append(f"the read-back continues in {b.id}")


def in_force(corrections: Sequence[Correction]) -> list[Correction]:
    """Typing a passage again replaces every earlier answer about the messages in it."""
    last = {c.target_id: i for i, c in enumerate(corrections) if c.field == "text"}
    return [c for i, c in enumerate(corrections) if i >= last.get(c.target_id if c.field == "text" else c.target_id.rpartition(".e")[0], -1)]


def apply_corrections(events: list[Event], segments: list[Segment], corrections: Sequence[Correction]) -> list[Event]:
    """Return corrected copies. Raises KeyError for an unknown target so nothing is lost silently."""
    out = {e.id: e.model_copy(deep=True) for e in events}
    segs = {s.id: s for s in segments}
    for c in corrections:
        if c.field == "text":
            continue  # already applied by retype()
        if c.field == "speech":
            if c.value == "no" and c.target_id in segs:  # listened to it: nothing relevant was said
                segs[c.target_id].intelligible = True
                segs[c.target_id].notes.append("reviewer: no relevant speech")
            continue
        e = out[c.target_id]
        if c.field in ("association", "interval"):  # acted on later, by the correlation and by the timing rule
            e.notes.append(f"reviewer: {c.field} {c.value}")
            continue
        if c.field == "confirm":
            e.notes.append(f"reviewer: {c.value}")
            e.reviewed = e.reviewed or c.value in (HEARD_AS_SHOWN, NOTHING_NEW)
            e.act_certain = e.act_certain or (c.value == HEARD_AS_SHOWN and e.act is not Act.OTHER)  # the question names the meaning
            continue
        e.notes.append(f"{c.field} corrected by reviewer")
        if c.field == "act":
            if c.value == Act.OTHER.value:  # "no, it is not that" does not say what it is
                e.notes.append(f"reviewer: not {e.act.value}")
            e.act, e.act_method, e.act_certain = Act(c.value), "human", True
            if e.act is Act.READBACK and "pn" in e.slots:
                e.pn_kind = "readback"
            elif "pn" in e.slots and e.act in ACT_ROLE and e.pn_kind != "readback":  # who gives this message is part of its meaning
                e.pn_kind = "master" if ACT_ROLE[e.act] is Role.SM else "gate"
        elif c.field == "role":
            e.role, e.role_basis = Role(c.value), "human"
            if "pn" in e.slots and e.pn_kind != "readback":
                e.pn_kind = {Role.SM: "master", Role.GK: "gate"}.get(e.role, "unknown")
        else:
            old = e.slots.get(c.field)
            e.slots[c.field] = Slot(
                field=c.field, readings=[Reading(value=c.value, weight=1.0, origin="human")], raw_text=old.raw_text if old else "",
                start=old.start if old else e.start, end=old.end if old else e.end,
                time_precision=old.time_precision if old else "segment", method="human", checked=True,
            )  # fmt: skip
            if c.field == "pn" and e.pn_kind is None:  # a number in a read-back is the Station Master's, whoever says it
                e.pn_kind = "readback" if e.act is Act.READBACK else {Role.SM: "master", Role.GK: "gate"}.get(ACT_ROLE.get(e.act, e.role), "unknown")
    return list(out.values())


def corrected(events: list[Event], segments: list[Segment], recordings: Sequence[RecordingInfo], corrections: Sequence[Correction], cfg: EngineConfig) -> tuple[list[Event], list[Segment]]:
    """Events and segments as a reviewer left them. The originals are not changed."""
    if not corrections:
        return events, segments
    fixes = in_force(corrections)
    events, segments = retype(events, [s.model_copy(deep=True) for s in segments], recordings, fixes, cfg)
    return apply_corrections(events, segments, fixes), segments


def open_remarks(events: list[Event], segments: Sequence[Segment], cfg: EngineConfig) -> set[str]:
    """Events with words that may matter and that no person has judged. In a typed text every unknown word
    counts; a recogniser garbles words all the time, so there it takes a known warning or several of them."""
    typed = {s.id for s in segments if s.asr_provider == HUMAN_TRANSCRIPT}
    settled = {e.segment_id for e in events if f"reviewer: {NO_DANGER}" in e.notes or f"reviewer: {NOTHING_NEW}" in e.notes}
    return {e.id for e in events if e.segment_id not in settled and (e.warning or len(e.unexplained) >= (1 if e.segment_id in typed else cfg.unknown_words))}


def _riddle(e: Event) -> bool:
    """A person has been at this message, and the system still does not know what kind of message it is. Until somebody says so, it may change what the call should contain."""
    odd = e.slots or any(n.startswith("number with no clear meaning") for n in e.notes) or len(e.text.split()) >= MIN_WORDS
    return e.act is Act.OTHER and (e.reviewed or e.act_method == "human") and bool(odd) and f"reviewer: {NOTHING_NEW}" not in e.notes


def evaluate_events(events: list[Event], segments: list[Segment], recordings: Sequence[RecordingInfo], packs: Sequence[RulePack],
                    cfg: EngineConfig, covered_until: float | None = None, corrections: Sequence[Correction] = (), about: str | None = None) -> tuple[list[Transaction], list[str]]:  # fmt: skip
    """Correlate and judge. Separate from extraction so a correction can be re-run in milliseconds.

    With `about`, all recordings still inform the result, but only movements of that recording are judged.
    """
    corrections = in_force(corrections)
    events, segments = corrected(events, segments, recordings, corrections, cfg)
    silent = {c.target_id for c in corrections if c.field == "speech" and c.value == "no"}
    by_rec = {r.id: r for r in recordings}
    remarks = open_remarks(events, segments, cfg)
    riddles = {e.id: e for e in events if _riddle(e)}
    cover = Coverage(
        until=covered_until, segments={s.id: s for s in segments}, clock={r.id: r.clock_uncertainty_s for r in recordings},
        base={r.id: r.started_at for r in recordings},
        not_understood=[e for e in events if e.id in riddles or (e.act is Act.OTHER and not e.reviewed and (e.slots or e.id in remarks or len(e.text.split()) >= MIN_WORDS))], remarks=remarks,
        riddles=list(riddles.values()),
        no_speech={r.id: r.quality.duration_s for r in recordings if r.quality and r.id not in silent and not any(s.recording_id == r.id for s in segments)},
        poor_audio={r.id: r.quality.problems for r in recordings if r.quality and r.quality.grade != "good"},
        touched=frozenset(r.id for r in recordings for c in corrections if c.target_id == r.id or c.target_id.startswith(f"{r.id}.")),
    )  # fmt: skip
    # Without a clock, calls cannot be placed in one timeline, so each is judged on its own.
    lanes: dict[tuple[str | None, str], list[Event]] = defaultdict(list)
    for e in events:
        rec = by_rec[e.recording_id]
        lanes[(rec.station, "timeline" if rec.started_at is not None else rec.id)].append(e)
    moved = {c.target_id: c.value for c in corrections if c.field == "association"}
    out: list[Transaction] = []
    linked: set[str] = set()
    for lane in lanes.values():
        gates = {by_rec[e.recording_id].line_gate for e in lane}
        drafts = correlate(lane, line_gate=next(iter(gates)) if len(gates) == 1 else None, max_gap_s=cfg.max_gap_s)
        for event_id, opener_id in moved.items():
            target = next((d for d in drafts if any(e.id == opener_id for e in d.events)), None)
            source = next((d for d in drafts if any(e.id == event_id for e in d.events)), None)
            if target and source:
                event = next(e for e in source.events if e.id == event_id)
                source.events.remove(event)
                target.events.append(event)
                for d in (source, target):
                    d.ambiguous = [i for i in d.ambiguous if i != event_id]
                    d.notes = [n for n in d.notes if "does not say" not in n]
        drafts = [d for d in drafts if d.events]
        if moved and not any(d.ambiguous for d in drafts):
            for d in drafts:
                d.contested = False
        cover.loose = [e for d in drafts for e in d.events if not d.has(*OPENERS) and not (d.has(Act.REQUEST_OPEN) and d.has(Act.PERMIT_OPEN))]
        for i, d in enumerate(drafts):
            linked |= {e.id for e in d.events}
            if about is not None and all(e.recording_id != about for e in d.events):
                continue
            when = d.events[0].at
            out.append(evaluate(d, identify_scenario(d, drafts[:i]), pack_for(packs, when), cover, f"T-{d.events[0].id}", drafts[:i], drafts))
    # A loose departure notice is harmless, and so is small talk. Anything else that nobody explained keeps the recording open.
    return out, [e.id for e in events if e.id not in linked and (e.id in remarks or e.id in riddles or (not e.reviewed and e.act is not Act.DEPARTED and (e.act is not Act.OTHER or e.slots)))]


def overall(transactions: Sequence[Transaction], unexplained: Sequence[str]) -> Outcome:
    """The outcome of a whole recording. Finding nothing, or not understanding a message, is never compliant."""
    seen = {t.outcome for t in transactions}
    if Outcome.POTENTIAL_DEVIATION in seen:
        return Outcome.POTENTIAL_DEVIATION
    return Outcome.COMPLIANT if seen == {Outcome.COMPLIANT} and not unexplained else Outcome.REVIEW_REQUIRED


def analyse_segments(segments: list[Segment], recordings: Sequence[RecordingInfo], packs: Sequence[RulePack], cfg: EngineConfig | None = None,
                     heard: Mapping[str, Heard] | None = None, covered_until: float | None = None,
                     corrections: Sequence[Correction] = ()) -> Analysis:  # fmt: skip
    cfg, heard = cfg or EngineConfig(), heard or {}
    starts = {r.id: r.started_at for r in recordings}
    events: list[Event] = []
    for seg in sorted(segments, key=lambda s: (starts.get(s.recording_id) or 0.0, s.start)):
        h = heard.get(seg.id, Heard())
        source = seg if cfg.use_alternatives else seg.model_copy(update={"second_text": None})
        found = extract_events(source, h.words, h.scorer if cfg.use_alternatives else None, cfg.extract)
        base = starts.get(seg.recording_id)
        for e in found:
            e.at = None if base is None else base + e.start
            if not cfg.use_alternatives:
                for s in e.slots.values():
                    s.readings = [s.readings[0].model_copy(update={"weight": 1.0})]
        events += found
    _one_breath(events, segments)
    for rec in recordings:  # speaker labels are local to a recording, so roles are too
        assign_roles([s for s in segments if s.recording_id == rec.id], [e for e in events if e.recording_id == rec.id])
    transactions, unlinked = evaluate_events(events, segments, recordings, packs, cfg, covered_until, corrections)
    return Analysis(recordings=list(recordings), segments=segments, events=events, transactions=transactions, unlinked_event_ids=unlinked,
                    provenance={"engine_version": __version__, "rulepacks": sorted({f"{t.rulepack}@{t.rulepack_version}" for t in transactions})})  # fmt: skip
