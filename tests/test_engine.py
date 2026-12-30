"""The judgement engine: worked cases, past mistakes that must not return, and general safety rules."""

from __future__ import annotations

import datetime as dt
from functools import lru_cache

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from ai_engine.asr.base import Word
from ai_engine.extract import ExtractConfig, _number_slot, _read_digits, normalise
from ai_engine.numbers import find_numbers, spoken_forms
from ai_engine.pipeline import Correction, EngineConfig, analyse_segments, evaluate_events, overall
from ai_engine.rules import RulePack, load_packs, pack_for
from ai_engine.schema import HUMAN_TRANSCRIPT, NO_DANGER, Analysis, CheckResult, Outcome, RecordingInfo, Segment, Slot
from backend.config import ROOT
from datasets.scenarios import KINDS, Scenario, build
from datasets.to_segments import EPOCH, to_segments, word_times

ACCUSING = (CheckResult.POTENTIAL_EXCEPTION, CheckResult.MISSING_INFORMATION)


@lru_cache
def packs() -> tuple[RulePack, ...]:
    return tuple(load_packs(ROOT / "config" / "rulepacks"))


def judge(s: Scenario, **kw) -> Analysis:  # type: ignore[no-untyped-def]
    segments, infos, until = to_segments(s, **kw)
    return analyse_segments(segments, infos, packs(), EngineConfig(), word_times(segments), covered_until=until)


def outcome(a: Analysis) -> str:
    seen = {t.outcome for t in a.transactions}
    order = (Outcome.POTENTIAL_DEVIATION, Outcome.REVIEW_REQUIRED, Outcome.COMPLIANT)
    return next((str(o) for o in order if o in seen), "REVIEW_REQUIRED")


def say(*lines: tuple[str, float, str], language: str = "en", provider: str = HUMAN_TRANSCRIPT) -> Analysis:
    """Lines of (speaker, start, text) in one recording, each three seconds long."""
    segs = [Segment(id=f"r.s{i}", recording_id="r", start=at, end=at + 3, speaker=who, text=text, language=language, asr_provider=provider) for i, (who, at, text) in enumerate(lines)]
    return analyse_segments(segs, [RecordingInfo(id="r", sha256="", filename="r.wav", started_at=EPOCH)], packs(), EngineConfig(), word_times(segs), covered_until=EPOCH + 3600)


@pytest.mark.parametrize("language", ["te", "hi", "en"])
@pytest.mark.parametrize("kind", KINDS)
def test_every_scenario_kind_in_every_language(kind: str, language: str) -> None:
    for seed in (11, 12, 13):
        s = build(kind, seed, language, "dev", "X")
        a = judge(s)
        assert outcome(a) == s.expected_outcome, (kind, language, seed, [(f.rule_id, f.result, f.explanation) for t in a.transactions for f in t.findings if f.result is not CheckResult.PASS])
        if s.expected_outcome == "POTENTIAL_DEVIATION":
            assert KINDS[kind][2] in {f.rule_id for t in a.transactions for f in t.findings if f.result in ACCUSING}


@given(seed=st.integers(0, 10**6), kind=st.sampled_from(sorted(KINDS)), language=st.sampled_from(["te", "hi", "en"]), rate=st.floats(0.02, 0.5))
@settings(max_examples=150, deadline=None)
def test_misheard_digits_never_accuse_a_clean_call(seed: int, kind: str, language: str, rate: float) -> None:
    """One unchecked transcript, any amount of digit errors: at worst it asks for review."""
    s = build(kind, seed, language, "dev", "X")
    if s.expected_outcome == "COMPLIANT":
        assert outcome(judge(s, error_rate=rate, seed=seed)) != "POTENTIAL_DEVIATION"


@given(seed=st.integers(0, 10**6), kind=st.sampled_from(sorted(KINDS)), lost=st.integers(0, 7), language=st.sampled_from(["te", "hi", "en"]))
@settings(max_examples=150, deadline=None)
def test_unintelligible_message_is_never_treated_as_silence(seed: int, kind: str, lost: int, language: str) -> None:
    s = build(kind, seed, language, "dev", "X")
    segments, infos, until = to_segments(s)
    x = segments[lost % len(segments)]
    x.text, x.intelligible = "", False
    a = analyse_segments(segments, infos, packs(), EngineConfig(), word_times(segments), covered_until=until)
    for t in a.transactions:
        assert not [f for f in t.findings if f.result is CheckResult.MISSING_INFORMATION and f.rule_id not in ("R19", "R23") and s.expected_outcome == "COMPLIANT"]  # these two only inform


@given(text=st.text(max_size=120), language=st.sampled_from(["te", "hi", "en", ""]))
@settings(max_examples=200, deadline=None)
def test_any_text_is_handled(text: str, language: str) -> None:
    normalise(text)
    assert outcome(say(("S1", 1, text), language=language)) in ("REVIEW_REQUIRED", "COMPLIANT", "POTENTIAL_DEVIATION")


@given(value=st.text("0123456789", min_size=1, max_size=5), language=st.sampled_from(["te", "hi", "en"]))
@settings(max_examples=200, deadline=None)
def test_spoken_numbers_come_back_unchanged(value: str, language: str) -> None:
    from ai_engine.numbers import find_numbers

    for form in spoken_forms(value, language):
        spans = find_numbers(form.split())
        assert len(spans) == 1 and value in spans[0].readings, (value, form, spans)


def test_result_does_not_depend_on_the_order_of_segments() -> None:
    s = build("two_trains", 5, "te", "dev", "X")
    segments, infos, until = to_segments(s)
    a = analyse_segments(segments, infos, packs(), EngineConfig(), word_times(segments), covered_until=until)
    b = analyse_segments(segments[::-1], infos[::-1], packs(), EngineConfig(), word_times(segments), covered_until=until)
    assert sorted((t.gate, t.train, t.outcome, t.interval_s) for t in a.transactions) == sorted((t.gate, t.train, t.outcome, t.interval_s) for t in b.transactions)


def test_two_trains_keep_their_own_numbers() -> None:
    s = build("two_trains", 3, "hi", "dev", "X")
    a = judge(s)
    assert {(t.train, t.master_pn) for t in a.transactions} == {(t.truth["train"], t.truth["pn"]) for t in s.turns if t.act == "INSTRUCT_CLOSE"}


def test_departure_message_is_never_a_violation() -> None:
    for seed in range(8):
        a = judge(build("normal", seed, "te", "dev", "X"))
        assert outcome(a) == "COMPLIANT"
        assert all(f.result is not CheckResult.POTENTIAL_EXCEPTION for t in a.transactions for f in t.findings if f.rule_id == "R19")


def test_equal_private_numbers_are_a_question_not_an_accusation() -> None:
    """Two independent two-digit numbers match by chance in 1 call of 100."""
    for language in ("te", "hi", "en"):
        a = judge(build("echoed_pn", 4, language, "dev", "X"))
        t = a.transactions[0]
        f = next(f for f in t.findings if f.rule_id == "R08")
        assert t.master_pn == t.gate_pn and t.outcome is Outcome.REVIEW_REQUIRED and f.question


def test_a_train_number_repaired_from_the_sound_proves_nothing() -> None:
    """The recogniser lost one of five digits and the decoder filled in a wrong one: a correct call was accused."""

    class Scorer:
        def digits(self, first: int, last: int, n: int, forms: object) -> tuple[str, float, float]:
            return "50117", 0.0, 9.0

        def score_replacements(self, lo: int, hi: int, texts: list[str]) -> list[float]:
            return [0.0 if "five zero one one seven" in t else -99.0 for t in texts]

        def spot(self, *_: object) -> list[object]:
            return []

    text = "gate forty train number five zero one seven up please close the gate private number four seven"
    seg = Segment(id="r.s0", recording_id="r", start=0, end=9, text=text, language="en", asr_provider="local")
    words = [Word(w, i * 0.5, i * 0.5 + 0.4) for i, w in enumerate(text.split())]
    slot = _read_digits(4, text.split(), words, seg, Scorer(), ExtractConfig())  # type: ignore[arg-type]
    assert slot is not None and slot.best == "50117" and not slot.checked


def test_a_reply_may_answer_a_movement_whose_gate_was_not_made_out() -> None:
    """Fresh batch 4: two trains for gate 83, the gate lost in the first instruction. Both replies were tied to the wrong train and the times called late and early."""
    calls = [
        ("a", 0.0, [("A", 0.5, "gate listen train number nine four eight nine nine up line close the gate private number five five"), ("B", 10.0, "okay sir train number nine four eight nine nine up your private number five five noted"),
                    ("A", 17.0, "hello gate number eight three train number one one one zero two down is coming close the gate my private number five three"), ("B", 29.0, "train number one one one zero two down understood your private number five three")]),
        ("b", 130.0, [("B", 0.5, "gate eight three closed private number four three")]),
        ("c", 149.0, [("B", 0.5, "gate eight three closed private number six three")]),
    ]  # fmt: skip
    segs = [Segment(id=f"{r}.s{i}", recording_id=r, start=at, end=at + 6, speaker=who, text=text, language="en", asr_provider=HUMAN_TRANSCRIPT) for r, _, lines in calls for i, (who, at, text) in enumerate(lines)]
    infos = [RecordingInfo(id=r, sha256="", filename=f"{r}.wav", started_at=EPOCH + at) for r, at, _ in calls]
    a = analyse_segments(segs, infos, packs(), EngineConfig(), word_times(segs), covered_until=EPOCH + 3600)
    assert len(a.transactions) == 2
    assert outcome(a) == "REVIEW_REQUIRED", [(f.rule_id, f.explanation) for t in a.transactions for f in t.findings if f.result in ACCUSING]
    assert any(f.question and f.question.field == "association" for t in a.transactions for f in t.findings)


def test_nobody_is_accused_by_the_rules_of_a_scenario_that_is_itself_in_doubt() -> None:
    """Fresh batch 4: "private number seven two" was misheard as "cancelled", and a missing instruction to close was then held against the staff."""
    said = [("A", 0.5, "gate number three four train number six two five zero six down is coming is the gate closed my private number four two"), ("B", 9.0, "sir gate number three four cancelled my private number seven")]
    segs = [Segment(id=f"r.s{i}", recording_id="r", start=at, end=at + 6, speaker=who, text=text, language="en", asr_provider="test", asr_confidence=c) for i, ((who, at, text), c) in enumerate(zip(said, (0.99, 0.1), strict=True))]
    a = analyse_segments(segs, [RecordingInfo(id="r", sha256="", filename="r.wav", started_at=EPOCH)], packs(), EngineConfig(), word_times(segs), covered_until=EPOCH + 3600)
    assert [t.scenario for t in a.transactions] == ["MOVEMENT_CANCELLED"]
    assert outcome(a) == "REVIEW_REQUIRED", [(f.rule_id, f.explanation) for t in a.transactions for f in t.findings if f.result in ACCUSING]


def test_nothing_is_called_missing_while_a_checked_message_is_still_a_riddle() -> None:
    """Wording the system has never met: a person typed it, and the unknown reply was held against the staff as "no confirmation". It said that the earlier train had not passed."""
    said = [("A", 0.5, "l c nineteen attention two nine zero zero zero up leaving my station now kindly close and lock your gate private number ninety two"), ("B", 9.0, "sir two nine five zero zero which should come first has not come yet gate is kept closed")]
    segs = [Segment(id=f"r.s{i}", recording_id="r", start=at, end=at + 7, speaker=who, text=text, language="en", asr_provider="test") for i, (who, at, text) in enumerate(said)]
    infos = [RecordingInfo(id="r", sha256="", filename="r.wav", started_at=EPOCH)]
    a = analyse_segments(segs, infos, packs(), EngineConfig(), word_times(segs), covered_until=EPOCH + 3600)

    def after(*answers: tuple[str, str, str]) -> tuple[str, list[str]]:
        fixes = [Correction(target_id=t, field=f, value=v) for t, f, v in answers]  # type: ignore[arg-type]
        found, loose = evaluate_events(a.events, a.segments, infos, packs(), EngineConfig(), EPOCH + 3600, fixes)
        return str(overall(found, loose)), loose

    typed = [("r.s0", "text", said[0][2]), ("r.s1", "text", said[1][2]), ("r.s0.e1", "act", "INSTRUCT_CLOSE"), ("r.s0.e1", "confirm", NO_DANGER)]
    no = [("r.s1.e1", "confirm", f"not {k}") for k in ("GATE_CLOSED", "READBACK", "DEPARTED")]
    assert after(*typed, *no) == ("REVIEW_REQUIRED", ["r.s1.e1"])  # it stays on the list, so the person is asked what it is
    assert after(*typed, *no, ("r.s1.e1", "act", "PREV_NOT_PASSED"), ("r.s1.e1", "confirm", NO_DANGER)) == ("COMPLIANT", [])


def test_a_passage_that_ends_in_twenty_may_have_lost_the_one() -> None:
    """Danger set: "twenty one" was cut off after "twenty", and the read-back was called wrong."""
    def slot(text: str, provider: str) -> Slot:
        words = text.split()
        seg = Segment(id="r.s0", recording_id="r", start=0.0, end=4.0, speaker="S0", text=text, language="en", asr_provider=provider)
        times = [Word(w, i * 0.4, i * 0.4 + 0.3, 0.99) for i, w in enumerate(words)]
        return _number_slot("pn", find_numbers(words)[0], 3, words, times, seg, "cue", None, ExtractConfig())

    assert not slot("your private number twenty", "test").checked
    assert slot("your private number twenty noted", "test").checked
    assert slot("your private number twenty", HUMAN_TRANSCRIPT).checked


class Deaf:
    """An acoustic model that likes some wordings best, whatever was written."""

    def __init__(self, *likes: str) -> None:
        self.likes = likes

    def score_replacements(self, lo: int, hi: int, texts: list[str]) -> list[float]:
        return [0.0 if t in self.likes else -9.0 for t in texts]


def gate_slot(text: str, *likes: str, language: str = "en") -> Slot:
    words = text.split()
    span = next(s for s in find_numbers(words) if s.start == 2)
    seg = Segment(id="r.s0", recording_id="r", start=0, end=9, text=text, language=language, asr_provider="local")
    return _number_slot("gate", span, 2, words, [Word(w, i * 0.5, i * 0.5 + 0.4) for i, w in enumerate(words)], seg, "cue", Deaf(*likes), ExtractConfig())  # type: ignore[arg-type]


def test_a_digit_glued_to_the_next_word_keeps_the_longer_number_open() -> None:
    """The Gate Keeper confirmed gate 34; "thirty" was written, "four" ran into the next word, and a wrong gate looked right."""
    slot = gate_slot("gate number thirty fourclosed the gate", "thirty", "thirty fourclosed")
    assert slot.best == "30" and "34" in slot.values
    assert next(r.weight for r in slot.readings if r.value == "34") >= 0.2


def test_two_digits_melted_into_one_word_are_not_a_single_digit() -> None:
    """Fresh batch 4: "eight zero" came out as one garbled word that resembles "eight", and gate 80 was called confirmed as gate 8."""
    slot = gate_slot("గేట్ నంబర్ ఎనిమిదిన్న క్లోజ్", "ఎనిమిది సున్నా", "ఎనిమిదిన్న", language="te")
    assert slot.best == "80", slot.values


def test_sound_and_writing_that_disagree_become_a_question() -> None:
    slot = gate_slot("gate number thirty four closed", "thirty")
    assert slot.best == "30" and next(r.weight for r in slot.readings if r.value == "34") >= 0.2


def test_questions_are_readable() -> None:
    from ai_engine.schema import UNHEARD

    for kind in KINDS:
        for t in judge(build(kind, 8, "te", "dev", "X"), error_rate=0.2).transactions:
            for q in (f.question for f in t.findings if f.question):
                assert q.prompt.endswith(("?", ".")) and UNHEARD not in q.options and "_" not in q.prompt and q.end > q.start


# --- rule packs ---------------------------------------------------------------------------------------
def test_pack_follows_the_indian_calendar_day() -> None:
    ist = dt.timezone(dt.timedelta(hours=5, minutes=30))
    at = lambda *a: pack_for(packs(), dt.datetime(*a, tzinfo=ist).timestamp()).version  # noqa: E731
    assert at(2026, 11, 13, 23, 59) == "1.0.0"
    assert at(2026, 11, 14, 0, 1) == "1.2.0"  # still 13 November in UTC


def test_no_pack_in_force_is_an_error_not_a_guess() -> None:
    with pytest.raises(LookupError):
        pack_for(packs(), dt.datetime(2020, 1, 1, tzinfo=dt.UTC).timestamp())


@pytest.mark.parametrize("change", [{"status": "APPROVED"}, {"clear_share": 0.4}, {"scenarios": {"X": {"title": "x", "rules": ["R99"]}}}, {"surprise": 1}])
def test_faulty_pack_is_refused(change: dict) -> None:  # type: ignore[type-arg]
    with pytest.raises(ValueError):
        RulePack.model_validate(packs()[0].model_dump() | change)


def test_no_pack_claims_approval() -> None:
    assert all(p.status == "DEMONSTRATION" and p.approved_by is None for p in packs())
