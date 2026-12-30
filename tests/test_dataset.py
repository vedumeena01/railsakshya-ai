from __future__ import annotations

import copy
import json

import pytest

from datasets.scenarios import KINDS, generate
from datasets.validate_dataset import check_rows, check_split


@pytest.fixture(scope="module")
def rows() -> list[dict]:  # type: ignore[type-arg]
    return [json.loads(json.dumps(s.to_dict())) for s in generate(900, 99)]


def test_generated_data_is_clean_and_covers_everything(rows: list[dict]) -> None:  # type: ignore[type-arg]
    assert check_rows(rows) == [] and check_split(rows) == []
    assert {r["kind"] for r in rows} == set(KINDS) and {r["language"] for r in rows} == {"te", "hi", "en"}


def test_same_seed_same_data() -> None:
    assert [s.to_dict() for s in generate(50, 5)] == [s.to_dict() for s in generate(50, 5)]
    assert [s.to_dict() for s in generate(50, 5)] != [s.to_dict() for s in generate(50, 6)]


def test_validator_finds_planted_faults(rows: list[dict]) -> None:  # type: ignore[type-arg]
    def planted(change) -> list[str]:  # type: ignore[no-untyped-def]
        some = copy.deepcopy(rows[:20])
        change(some)
        return check_rows(some)

    assert planted(lambda r: r[0].update(id=r[1]["id"]))
    assert planted(lambda r: r[0].update(expected_outcome="PERFECT"))
    assert planted(lambda r: r[0]["turns"][0]["truth"].update(pn="7"))
    assert planted(lambda r: r[0]["turns"][-1].update(start=-1))
    leak = copy.deepcopy(rows)
    dev, held = (next(r for r in leak if r["split"] == s and r["language"] == "te") for s in ("dev", "held"))
    held["turns"][0] = dev["turns"][0]
    assert check_split(leak)
