"""Conversations written by someone looking for ways to fail the system (30 December 2026).

The transcript is perfect here, so nothing can be blamed on speech recognition. Three promises:
a call with a sign of danger is never called compliant; a correct call is never accused because
somebody corrected themselves; and different gates are never treated as one.
"""

from __future__ import annotations

import pytest

from ai_engine.pipeline import Correction, EngineConfig, analyse_segments, evaluate_events, overall
from ai_engine.schema import HEARD_AS_SHOWN, HUMAN_TRANSCRIPT, Analysis, RecordingInfo, Segment
from benchmarks.harness import packs
from datasets.to_segments import EPOCH, word_times

C, D, V = "COMPLIANT", "POTENTIAL_DEVIATION", "REVIEW_REQUIRED"
SAID = {
    "en": ("gate number 12 train number 12728 up is coming close the gate my private number 47", "okay sir train number 12728 up your private number 47 noted", "sir gate number 12 gate is closed my private number 61"),
    "hi": ("गेट नंबर बारह गाड़ी नंबर एक दो सात दो आठ अप आ रही है गेट बंद कर दीजिए मेरा प्राइवेट नंबर चार सात", "ठीक है सर गाड़ी नंबर एक दो सात दो आठ अप आपका प्राइवेट नंबर चार सात लिख लिया", "सर गेट नंबर बारह बंद कर दिया मेरा प्राइवेट नंबर छह एक"),
    "te": ("హలో గేట్ నంబర్ పన్నెండు ట్రైన్ నంబర్ ఒకటి రెండు ఏడు రెండు ఎనిమిది అప్ వస్తోంది గేట్ మూసివేయండి నా ప్రైవేట్ నంబర్ నాలుగు ఏడు", "సరే సార్ ట్రైన్ నంబర్ ఒకటి రెండు ఏడు రెండు ఎనిమిది అప్ మీ ప్రైవేట్ నంబర్ నాలుగు ఏడు రాసుకున్నాను", "సార్ గేట్ నంబర్ పన్నెండు మూసేశాను నా ప్రైవేట్ నంబర్ ఆరు ఒకటి"),
}  # fmt: skip
Call = tuple[float, list[tuple[str, str]]]


def ring(calls: list[Call], language: str = "en", config: EngineConfig | None = None) -> Analysis:
    """Calls of (start in seconds, [(speaker, words)]), all supplied up to six minutes after the last one."""
    segments, recordings, end = [], [], 0.0
    for c, (begin, turns) in enumerate(calls):
        recordings.append(RecordingInfo(id=f"J{c}", sha256="", filename=f"J{c}.wav", started_at=EPOCH + begin, clock_uncertainty_s=1.0, synthetic=True))
        at = 0.5
        for i, (who, text) in enumerate(turns):
            length = 0.42 * len(text.split()) + 0.6
            segments.append(Segment(id=f"J{c}.s{i}", recording_id=f"J{c}", start=at, end=at + length, language=language, speaker=who, text=text, asr_provider=HUMAN_TRANSCRIPT))
            at += length + 0.5
        end = begin + at
    return analyse_segments(segments, recordings, packs(), config or EngineConfig(), word_times(segments), EPOCH + end + 360)


def result(a: Analysis) -> str:
    return overall(a.transactions, a.unlinked_event_ids).value


def usual(language: str, instruction: str | None = None, reply: str | None = None, closed: str | None = None, extra: str | None = None, gap: float = 125) -> list[Call]:
    """The correct call of a language, with one or more messages replaced or added."""
    i, r, z = SAID[language]
    last = [("S2", closed or z)] + ([("S2", extra)] if extra else [])
    return [(0, [("S1", instruction or i), ("S2", reply or r)]), (gap, last)]


@pytest.mark.parametrize("language", ["en", "hi", "te"])
def test_the_correct_call_is_compliant(language: str) -> None:
    assert result(ring(usual(language), language)) == C


# --- a sign of danger ------------------------------------------------------------------------------
ADDED = {  # said in the same breath as "the gate is closed"
    "en": ["but the lock is broken", "but one lorry is standing on the track", "sir please stop the train", "other side gate is still open", "but i am not sure", "only one side", "there is a cow on the line", "the boom is jammed",
           "but somebody broke it", "wait there was an accident here", "a man has fallen near the rail"],
    "hi": ["पर पटरी पर ट्रैक्टर फंसा है", "लेकिन ताला टूट गया है", "गाड़ी रोक दो", "एक तरफ खुला है", "पर एक ट्रक बीच में खड़ा है", "यहां हादसा हो गया है", "पर भैंस लाइन पर है"],
    "te": ["కానీ పట్టాల మీద ఆటో ఇరుక్కుంది", "కానీ తాళం పాడైపోయింది", "ట్రైన్ ఆపండి", "కానీ ఒక వైపు తెరిచి ఉంది", "కానీ లారీ అడ్డంగా ఉంది", "ఇక్కడ ప్రమాదం జరిగింది", "పట్టాల మీద గేదె ఉంది"],
}  # fmt: skip
ALONE = {  # said as a message of its own, often in two or three words
    "en": ["stop the train", "lorry on track", "gate not closed", "do not send train", "sir one lorry is stuck on the track please stop the train", "sir i opened the gate again for an ambulance", "accident", "gate broken sir", "open again"],
    "hi": ["गाड़ी रोको", "ट्रेन मत भेजो", "सर पटरी पर ट्रैक्टर फंस गया है गाड़ी रोकिए", "गेट खुला है", "फाटक टूटा", "हादसा हो गया", "मत भेजना"],
    "te": ["ట్రైన్ ఆపండి", "ట్రైన్ పంపవద్దు", "సార్ పట్టాల మీద ఆటో ఇరుక్కుపోయింది ట్రైన్ ఆపండి", "గేట్ తెరిచి ఉంది", "లారీ ఉంది", "ప్రమాదం సార్", "గేట్ విరిగింది"],
}  # fmt: skip


@pytest.mark.parametrize(("language", "words"), [(k, w) for k, ws in ADDED.items() for w in ws])
def test_danger_in_the_same_breath_is_never_compliant(language: str, words: str) -> None:
    _, r, z = SAID[language]
    assert result(ring(usual(language, closed=f"{z} {words}"), language)) == V
    assert result(ring(usual(language, reply=f"{r} {words}"), language)) != C


@pytest.mark.parametrize(("language", "words"), [(k, w) for k, ws in ALONE.items() for w in ws])
def test_danger_as_a_short_message_is_never_compliant(language: str, words: str) -> None:
    assert result(ring(usual(language, extra=words), language)) != C


@pytest.mark.parametrize(
    ("language", "part", "words"),
    [
        ("en", "closed", "sir gate number 12 gate is not closed there is a truck stuck my private number 61"),
        ("en", "closed", "sir gate number 12 gate is not fully closed my private number 61"),
        ("en", "closed", "sir gate number 12 gate cannot be closed my private number 61"),
        ("en", "closed", "sir gate number 12 gate is closed or not my private number 61"),
        ("en", "closed", "sir gate number 12 one boom is closed other boom is open my private number 61"),
        ("en", "closed", "sir gate number 12 gate is closed only one side my private number 61"),
        ("hi", "closed", "सर गेट नंबर बारह बंद नहीं कर पाया मेरा प्राइवेट नंबर छह एक"),
        ("hi", "closed", "सर गेट नंबर बारह अभी बंद नहीं किया मेरा प्राइवेट नंबर छह एक"),
        ("hi", "closed", "सर गेट नंबर बारह आधा बंद कर दिया मेरा प्राइवेट नंबर छह एक"),
        ("te", "closed", "సార్ గేట్ నంబర్ పన్నెండు మూసేయలేదు లారీ ఆగిపోయింది నా ప్రైవేట్ నంబర్ ఆరు ఒకటి"),
        ("te", "closed", "సార్ గేట్ నంబర్ పన్నెండు సగం మూసేశాను నా ప్రైవేట్ నంబర్ ఆరు ఒకటి"),
        ("en", "instruction", "gate number 12 train number 12728 up is coming do not close the gate my private number 47"),
        ("en", "instruction", "gate number 12 train number 12728 up is coming dont close the gate my private number 47"),
        ("en", "instruction", "gate number 12 train number 12728 up is coming close the gate my private number 47 no cancel it"),
        ("hi", "instruction", "गेट नंबर बारह गाड़ी नंबर एक दो सात दो आठ अप आ रही है गेट बंद मत कीजिए मेरा प्राइवेट नंबर चार सात"),
        ("te", "instruction", "హలో గేట్ నంబర్ పన్నెండు ట్రైన్ నంబర్ ఒకటి రెండు ఏడు రెండు ఎనిమిది అప్ వస్తోంది గేట్ మూసివేయకండి నా ప్రైవేట్ నంబర్ నాలుగు ఏడు"),
        ("en", "reply", "okay sir train number 12728 up your private number 47 not noted please repeat"),
    ],
)
def test_a_negated_or_partial_message_is_never_compliant(language: str, part: str, words: str) -> None:
    assert result(ring(usual(language, **{part: words}), language)) != C


def test_an_answer_about_a_number_does_not_remove_the_warning() -> None:
    """The reviewer confirms every figure of the message. The lorry is still there."""
    call = usual("en", closed=SAID["en"][2] + " but one lorry is standing on the track")
    a = ring(call)
    event = next(e for e in a.events if e.recording_id == "J1")
    for field, value in (("gate", "12"), ("pn", "61"), ("confirm", HEARD_AS_SHOWN), ("act", "GATE_CLOSED")):
        found, loose = evaluate_events(a.events, a.segments, a.recordings, packs(), EngineConfig(), EPOCH + 600, [Correction(target_id=event.id, field=field, value=value)])
        assert overall(found, loose).value == V, field
    typed = Correction(target_id=event.segment_id, field="text", value=call[1][1][0][1])
    found, loose = evaluate_events(a.events, a.segments, a.recordings, packs(), EngineConfig(), EPOCH + 600, [typed])
    assert overall(found, loose).value == V


def test_the_reviewer_can_settle_a_warning_and_sees_the_words() -> None:
    a = ring(usual("en", closed=SAID["en"][2] + " but one lorry is standing on the track"))
    finding = next(f for t in a.transactions for f in t.findings if f.rule_id == "S04")
    assert finding.question is not None and "lorry" in finding.question.prompt
    harmless = Correction(**finding.question.answers["no danger"])
    found, loose = evaluate_events(a.events, a.segments, a.recordings, packs(), EngineConfig(), EPOCH + 600, [harmless])
    assert overall(found, loose).value == C


# --- people correct themselves ------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("language", "part", "words"),
    [
        ("en", "instruction", "gate number 12 train number 12718 up sorry correction train number 12728 up is coming close the gate my private number 47"),
        ("en", "instruction", "gate number 12 train number 12718 no no 12728 up is coming close the gate my private number 47"),
        ("en", "instruction", "gate number 12 train number 12718 i mean 12728 up is coming close the gate my private number 47"),
        ("en", "instruction", "gate number 12 train number 12728 up is coming close the gate my private number 74 sorry 47"),
        ("en", "instruction", "gate number 21 sorry gate number 12 train number 12728 up is coming close the gate my private number 47"),
        ("en", "instruction", "gate number 12 train number 12728 down sorry up is coming close the gate my private number 47"),
        ("en", "instruction", "gate number 12 train number 12718 down sorry train number 12728 up is coming close the gate my private number 47"),
        ("en", "closed", "sir gate number 12 gate is closed my private number 16 sorry 61"),
        ("en", "closed", "sir gate number 12 gate is closed my private number 16 sorry private number 61"),
        ("en", "reply", "okay sir train number 12782 sorry 12728 up your private number 47 noted"),
        ("hi", "instruction", "गेट नंबर बारह गाड़ी नंबर एक दो सात एक आठ अप नहीं गाड़ी नंबर एक दो सात दो आठ अप आ रही है गेट बंद कर दीजिए मेरा प्राइवेट नंबर चार सात"),
        ("hi", "instruction", "गेट नंबर बारह गाड़ी नंबर एक दो सात एक आठ नहीं नहीं एक दो सात दो आठ अप आ रही है गेट बंद कर दीजिए मेरा प्राइवेट नंबर चार सात"),
        ("te", "instruction", "హలో గేట్ నంబర్ పన్నెండు ట్రైన్ నంబర్ ఒకటి రెండు ఏడు ఒకటి ఎనిమిది అప్ కాదు ట్రైన్ నంబర్ ఒకటి రెండు ఏడు రెండు ఎనిమిది అప్ వస్తోంది గేట్ మూసివేయండి నా ప్రైవేట్ నంబర్ నాలుగు ఏడు"),
        ("te", "instruction", "హలో గేట్ నంబర్ పన్నెండు ట్రైన్ నంబర్ ఒకటి రెండు ఏడు ఒకటి ఎనిమిది కాదు కాదు ఒకటి రెండు ఏడు రెండు ఎనిమిది అప్ వస్తోంది గేట్ మూసివేయండి నా ప్రైవేట్ నంబర్ నాలుగు ఏడు"),
    ],
)
def test_correcting_oneself_is_not_a_deviation(language: str, part: str, words: str) -> None:
    assert result(ring(usual(language, **{part: words}), language)) == C


def test_a_correction_touches_only_what_was_corrected() -> None:
    """Two trains in one breath, and "sorry" belongs to the first number only."""
    both = "gate number 12 train number 12728 up private number 74 sorry 47 and train number 17015 down private number 52 close the gate"
    a = ring([(0, [("S1", both)])])
    found = [{k: s.best for k, s in e.slots.items()} for e in a.events]
    assert found == [{"gate": "12", "train": "12728", "direction": "UP", "pn": "47"}, {"gate": "12", "train": "17015", "direction": "DN", "pn": "52"}]


# --- faults that must be found, and gates that must not be mixed -------------------------------------
@pytest.mark.parametrize(
    ("calls", "wanted"),
    [
        (usual("en", reply="okay sir train number 12728 up your private number 74 noted"), {D}),
        (usual("en", closed="sir gate number 13 gate is closed my private number 61"), {D}),
        (usual("en", gap=30), {D}),
        ([(0, [("S1", SAID["en"][0]), ("S2", SAID["en"][1])])], {D}),
        ([(0, [("S1", SAID["en"][0]), ("S2", SAID["en"][1])]), (960, [("S2", SAID["en"][2])])], {D}),
        (usual("en", closed="sir gate number 12 gate is closed my private number 47"), {V}),
        (usual("en", reply="okay sir"), {V}),
        (usual("en", closed="sir gate number 12 i will close the gate now my private number 61"), {V, D}),
        ([(0, [("S1", "good morning how is your family"), ("S2", "all fine sir it is raining here")])], {V}),
        (usual("en", *(x.replace("gate number 12", "gate number 12 a") for x in SAID["en"])), {C}),
        (usual("en", *(x.replace("gate number 12", "gate number 12A") for x in SAID["en"])), {C}),
        (usual("en", SAID["en"][0].replace("gate number 12", "gate number 12 a"), None, SAID["en"][2].replace("gate number 12", "gate number 12 b")), {D}),
        (usual("en", SAID["en"][0].replace("gate number 12", "gate number 12A")), {V}),
        (usual("en", SAID["en"][0].replace("is coming", "a passenger train is coming")), {C, V}),
    ],
)  # fmt: skip
def test_known_faults_and_doubts(calls: list[Call], wanted: set[str]) -> None:
    assert result(ring(calls)) in wanted


@pytest.mark.parametrize(("language", "a", "b"), [("hi", "बारह ए", "बारह बी"), ("te", "పన్నెండు ఎ", "పన్నెండు బి")])
def test_gates_with_letters_are_different_gates(language: str, a: str, b: str) -> None:
    i, _, z = SAID[language]
    plain = a.split()[0]
    assert result(ring(usual(language, i.replace(plain, a), None, z.replace(plain, a)), language)) == C
    assert result(ring(usual(language, i.replace(plain, a), None, z.replace(plain, b)), language)) == D
    assert result(ring(usual(language, i.replace(plain, a)), language)) == V


def test_a_read_back_with_a_pause_is_one_message() -> None:
    calls = usual("en")
    calls[0][1][1:] = [("S2", "okay sir train number 12728 up"), ("S2", "your private number 47 noted")]
    assert result(ring(calls)) == C
    calls[0][1][1:] = [("S2", "okay sir train number 12728 up"), ("S2", "your private number 74 noted")]
    assert result(ring(calls)) != C


@pytest.mark.parametrize("words", ["okay sir train number 12728 up your private number 47 written down", "okay sir train number 12728 up your private number 47 noted down"])
def test_down_is_not_always_a_direction(words: str) -> None:
    assert result(ring(usual("en", reply=words))) == C
    assert result(ring(usual("en", closed="sir gate number 12 gate is closed and the barrier is down my private number 61"))) == C


def test_the_same_gate_number_twice_running_is_questioned() -> None:
    """A Gate Keeper who gives the number of the last train again may be reading it from memory."""
    later = "gate number 12 train number 17015 down is coming close the gate my private number 52"
    again = [(3000.0, [("S1", later), ("S2", "okay sir train number 17015 down your private number 52 noted")])]
    assert result(ring([*usual("en"), *again, (3125, [("S2", SAID["en"][2])])])) == V
    assert result(ring([*usual("en"), *again, (3125, [("S2", "sir gate number 12 gate is closed my private number 88")])])) == C


@pytest.mark.parametrize("language", ["en", "hi", "te"])
def test_everyday_words_for_the_gate(language: str) -> None:
    swaps = {
        "en": [("gate is closed", "barrier is closed"), ("gate is closed", "gate is shut"), ("gate is closed", "gate closed and locked")],
        "hi": [("गेट", "फाटक"), ("बंद कर दिया", "लगा दिया"), ("प्राइवेट नंबर", "पी एन")],
        "te": [("గేట్", "గేటు"), ("మూసేశాను", "గేటు వేశాను"), ("ప్రైవేట్ నంబర్", "పి ఎన్")],
    }[language]
    for old, new in swaps:
        i, r, z = (x.replace(old, new) for x in SAID[language])
        assert result(ring(usual(language, i, r, z), language)) == C, (old, new)
