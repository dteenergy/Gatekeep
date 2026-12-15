import pytest

from gatekeep.engine import TaskState
from gatekeep.objections import TestObjectionError, TestObjectionHandler


@pytest.mark.criterion("AC-33")
def test_upheld_objection_returns_to_red_and_releases_one_test() -> None:
    handler = TestObjectionHandler(
        frozen_tests={"tests/test_a.py": "sha-a", "tests/test_b.py": "sha-b"},
        criterion_tests={"AC-31": ("tests/test_a.py",)},
    )

    outcome = handler.decide(
        test_id="tests/test_a.py",
        criterion_id="AC-31",
        spec_support=True,
    )

    assert outcome.state == TaskState.RED
    assert outcome.released_tests == ("tests/test_a.py",)
    assert "tests/test_b.py" in outcome.remaining_frozen_tests


@pytest.mark.criterion("AC-33")
def test_silent_spec_objection_moves_to_blocked() -> None:
    handler = TestObjectionHandler(
        frozen_tests={"tests/test_a.py": "sha-a"},
        criterion_tests={"AC-31": ("tests/test_a.py",)},
    )

    outcome = handler.decide(
        test_id="tests/test_a.py",
        criterion_id="AC-31",
        spec_support=False,
    )

    assert outcome.state == TaskState.BLOCKED
    assert outcome.released_tests == ()


@pytest.mark.criterion("AC-33")
def test_objection_requires_test_and_criterion_to_exist() -> None:
    handler = TestObjectionHandler(
        frozen_tests={"tests/test_a.py": "sha-a"},
        criterion_tests={"AC-31": ("tests/test_a.py",)},
    )

    with pytest.raises(TestObjectionError, match="test.*not exist"):
        handler.decide(
            test_id="tests/test_missing.py",
            criterion_id="AC-31",
            spec_support=True,
        )


@pytest.mark.criterion("AC-33")
def test_objection_requires_criterion_match_in_spec() -> None:
    handler = TestObjectionHandler(
        frozen_tests={"tests/test_a.py": "sha-a"},
        criterion_tests={"AC-31": ("tests/test_a.py",)},
    )

    with pytest.raises(TestObjectionError, match="criterion.*not exist"):
        handler.decide(
            test_id="tests/test_a.py",
            criterion_id="AC-99",
            spec_support=True,
        )
