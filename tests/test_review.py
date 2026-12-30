"""Reviewing: what a person's answers may and may not change. Each worked case is a fault that was found and fixed."""

from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from ai_engine.pipeline import Correction, EngineConfig, analyse_segments, corrected, evaluate_events, overall
from ai_engine.schema import HEARD_AS_SHOWN, HUMAN_TRANSCRIPT, Act, Analysis, AudioQuality, Finding, RecordingInfo, Segment
from datasets.scenarios import KINDS, Scenario, build
from datasets.to_segments import EPOCH, to_segments, word_times
from tests.test_engine import packs

CFG = EngineConfig()


def after(a: Analysis, until: float, *fixes: Correction) -> tuple[str, list[Finding]]:
    found, loose = evaluate_events(a.events, a.segments, a.recordings, packs(), CFG, until, fixes)
    return overall(found, loose).value, [f for t in found for f in t.findings]


def machine(s: Scenario, rate: float = 0.0, seed: int = 0) -> tuple[Analysis, float]:
    segments, infos, until = to_segments(s, error_rate=rate, seed=seed)
    return analyse_segments(segments, infos, packs(), CFG, word_times(segments), covered_until=until), until


@given(seed=st.integers(0, 10**6), kind=st.sampled_from(sorted(k for k, v in KINDS.items() if v[1] == "COMPLIANT")), language=st.sampled_from(["te", "hi", "en"]), rate=st.floats(0.02, 0.5))
@settings(max_examples=100, deadline=None)
def test_truthful_answers_never_turn_a_correct_call_into_an_accusation(seed: int, kind: str, language: str, rate: float) -> None:
    """Whatever the machine misheard and in whatever order it asks, typing what is really said never ends in an accusation."""
    s = build(kind, seed, language, "dev", "X")
    said = {x.id: x.text for x in to_segments(s)[0]}
    a, until = machine(s, rate, seed)
    fixes: list[Correction] = []
    for _ in said:
        verdict, findings = after(a, until, *fixes)
        assert verdict != "POTENTIAL_DEVIATION", [f.explanation for f in findings if f.result not in ("PASS", "NOT_APPLICABLE")]
        asked = [q.event_id.rpartition(".e")[0] for f in findings if (q := f.question) and q.event_id and f.result != "PASS"]
        left = [i for i in asked if i not in {c.target_id for c in fixes}]
        if not left:
            break
        fixes.append(Correction(target_id=left[0], field="text", value=said[left[0]] or "-"))


@pytest.mark.parametrize("kind", ["normal", "two_trains", "two_gates", "reclosure", "late_pn"])
def test_judging_one_recording_gives_the_same_as_judging_all(kind: str) -> None:
    """The backend judges only the movements of the recording it is asked about, with the others as context."""
    a, until = machine(build(kind, 11, "te", "dev", "X"), 0.1, 1)
    whole, loose = evaluate_events(a.events, a.segments, a.recordings, packs(), CFG, until)
    for r in a.recordings:
        part, still_loose = evaluate_events(a.events, a.segments, a.recordings, packs(), CFG, until, about=r.id)
        here = {e.id for e in a.events if e.recording_id == r.id}
        assert [t.model_dump() for t in part] == [t.model_dump() for t in whole if here & set(t.event_ids)]
        assert still_loose == loose


def test_removing_one_message_does_not_make_the_unchecked_rest_evidence() -> None:
    """The private number was cut off into a passage of its own; dropping that passage must lead to a question."""
    a, until = machine(build("normal", 3, "en", "dev", "X"))
    first = next(e for e in a.events if e.act is Act.INSTRUCT_CLOSE)
    kept = first.text.split("private")[0].strip()
    segments = [s.model_copy(update={"text": kept}) if s.id == first.segment_id else s for s in a.segments]
    split = Segment(id=first.segment_id + "x", recording_id=first.recording_id, start=first.end, end=first.end + 1, speaker="S1", text="private number 28", asr_provider=HUMAN_TRANSCRIPT)
    b = analyse_segments([*segments, split], a.recordings, packs(), CFG, word_times([*segments, split]), covered_until=until)
    verdict, findings = after(b, until, Correction(target_id=split.id, field="text", value="-"))
    assert verdict == "REVIEW_REQUIRED"
    assert any(f.question and "right and complete" in f.question.prompt for f in findings)


def test_an_incomplete_message_is_not_counted_as_missing_until_someone_checked_it() -> None:
    """The permission was heard without its private number, and only its neighbours were checked."""
    a, until = machine(build("permission", 3, "hi", "dev", "X"))
    permit = next(e for e in a.events if e.act is Act.PERMIT_OPEN)
    del permit.slots["pn"]
    others = [Correction(target_id=e.id, field="confirm", value=HEARD_AS_SHOWN) for e in a.events if e is not permit]
    assert after(a, until, *others)[0] == "REVIEW_REQUIRED"
    assert after(a, until, *others, Correction(target_id=permit.id, field="confirm", value=HEARD_AS_SHOWN))[0] == "POTENTIAL_DEVIATION"


def test_two_messages_in_one_passage_are_typed_on_two_lines() -> None:
    a, _ = machine(build("normal", 3, "en", "dev", "X"))
    x = a.segments[0]
    typed = Correction(target_id=x.id, field="text", value="gate 27 train 12345 down please close the gate private number 41\nokay sir train 12345 down your private number 41 noted")
    events, segments = corrected(a.events, a.segments, a.recordings, [typed], CFG)
    mine = [e for e in events if e.segment_id == x.id]
    assert [(e.act, e.slots["pn"].best) for e in mine] == [(Act.INSTRUCT_CLOSE, "41"), (Act.READBACK, "41")]
    assert len({e.id for e in mine}) == 2 and mine[0].end <= mine[1].start and all(e.reviewed for e in mine)
    assert a.segments[0].text == x.text and segments[0].text == typed.value  # the machine's transcript is untouched


def test_retyping_a_passage_replaces_earlier_answers_about_it() -> None:
    a, until = machine(build("normal", 3, "en", "dev", "X"))
    e = next(e for e in a.events if e.act is Act.GATE_CLOSED)
    wrong = Correction(target_id=e.id, field="act", value=Act.OTHER.value)
    assert after(a, until, wrong)[0] != "COMPLIANT"
    assert after(a, until, wrong, Correction(target_id=e.segment_id, field="text", value=e.text))[0] == "COMPLIANT"


def test_an_answer_about_one_number_does_not_vouch_for_the_whole_message() -> None:
    a, until = machine(build("wrong_pn_readback", 3, "te", "dev", "X"), rate=0.0)
    back = next(e for e in a.events if e.act is Act.READBACK)
    given = Correction(target_id=back.id, field="pn", value=back.slots["pn"].best)
    assert after(a, until)[0] == "POTENTIAL_DEVIATION"  # a transcript written by people
    assert after(a, until, given)[0] == "REVIEW_REQUIRED"
    whole = [Correction(target_id=e.id, field="confirm", value=HEARD_AS_SHOWN) for e in a.events]
    assert after(a, until, given, *whole)[0] == "POTENTIAL_DEVIATION"


def test_a_confirmed_message_is_not_asked_about_again() -> None:
    """The question already says "gives the instruction to close", so "yes" also settles the meaning."""
    a, until = machine(build("normal", 3, "te", "dev", "X"))
    e = next(e for e in a.events if e.act is Act.INSTRUCT_CLOSE)
    e.act_certain = False
    assert any(f.rule_id == "S01" for f in after(a, until)[1])
    verdict, findings = after(a, until, Correction(target_id=e.id, field="confirm", value=HEARD_AS_SHOWN))
    assert verdict == "COMPLIANT" and not any(f.rule_id == "S01" for f in findings)


def test_speech_can_be_reported_in_a_call_where_none_was_found() -> None:
    a, until = machine(build("normal", 3, "hi", "dev", "X"))
    lost = a.recordings[-1].id
    said = "\n".join(s.text for s in a.segments if s.recording_id == lost)
    infos = [r.model_copy(update={"quality": AudioQuality(duration_s=9.0, sample_rate=16000, channels=1, peak_dbfs=-3, rms_dbfs=-20, clipping_ratio=0)}) if r.id == lost else r for r in a.recordings]
    b = analyse_segments([s for s in a.segments if s.recording_id != lost], infos, packs(), CFG, word_times(a.segments), covered_until=until)
    verdict, findings = after(b, until)
    assert verdict == "REVIEW_REQUIRED" and any("no speech could be made out" in f.explanation for f in findings)
    # The passage length stands in for the word times, so only the timing may stay open.
    _, findings = after(b, until, Correction(target_id=lost, field="text", value=said))
    assert not [f for f in findings if f.result in ("MISSING_INFORMATION", "POTENTIAL_EXCEPTION")]


@pytest.mark.parametrize("target", ["nothing.s9", "X-c0.s77.e1"])
def test_an_answer_about_an_unknown_message_is_refused(target: str) -> None:
    a, until = machine(build("normal", 3, "te", "dev", "X"))
    with pytest.raises(KeyError):
        after(a, until, Correction(target_id=target, field="text" if target.endswith("s9") else "pn", value="41"))


def test_a_recording_without_a_clock_is_never_joined_with_another() -> None:
    seg = [Segment(id=f"{r}.s0", recording_id=r, start=0, end=4, text=t, language="en", asr_provider=HUMAN_TRANSCRIPT) for r, t in
           (("a", "gate 27 train 12345 down please close the gate private number 41"), ("b", "sir gate 27 gate is closed my private number 58"))]  # fmt: skip
    a = analyse_segments(seg, [RecordingInfo(id=r, sha256="", filename=r, started_at=None if r == "b" else EPOCH) for r in ("a", "b")], packs(), CFG, word_times(seg))
    assert not any({"a", "b"} <= {i[0] for i in t.event_ids} for t in a.transactions)
