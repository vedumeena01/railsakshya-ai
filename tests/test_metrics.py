"""The metrics behind every reported figure, against values worked out by hand."""

import pytest

from ai_engine.metrics import diarization_error, edit_distance, error_rate, wilson


def test_edit_distance_and_word_error_rate() -> None:
    assert edit_distance("kitten", "sitting") == 3
    # "gate four one closed" heard as "gate for closed": one word changed, one lost, four spoken
    assert error_rate([["gate", "four", "one", "closed"]], [["gate", "for", "closed"]]) == 0.5
    # Errors are added over all sentences, so a long sentence counts for more than a short one.
    assert error_rate([["a"], ["b", "c", "d"]], [["x"], ["b", "c", "d"]]) == 0.25
    assert error_rate([["a"]], [["x", "y", "z"]]) == 3.0, "extra words can push the rate above 100%"
    assert error_rate([], []) == 0.0


def test_diarization_error() -> None:
    ref = [(0.0, 10.0, "SM"), (10.0, 20.0, "GK")]
    assert diarization_error(ref, [(0.0, 10.0, "S2"), (10.0, 20.0, "S1")]) == pytest.approx(0.0), "names do not matter, only who is who"
    assert diarization_error(ref, [(0.0, 20.0, "S1")]) == pytest.approx(0.5, abs=0.01), "one voice for two people: half is wrong"
    assert diarization_error(ref, []) == pytest.approx(1.0)
    # 0.25 s beside every edge of a real turn is not scored: 4.75 s of false speech over 9.5 s of real speech.
    assert diarization_error([(0.0, 10.0, "SM")], [(0.0, 15.0, "S1")]) == pytest.approx(4.75 / 9.5, abs=0.01)


def test_wilson_interval() -> None:
    assert wilson(5, 10) == pytest.approx((0.2366, 0.7634), abs=1e-3)
    low, high = wilson(0, 10)
    assert low == 0.0 and high == pytest.approx(3.8416 / 13.8416, abs=1e-6), "no errors in ten cases does not mean no errors"
    assert wilson(0, 0) == (0.0, 1.0)
