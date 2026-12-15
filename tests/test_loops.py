import pytest

from gatekeep.engine import TaskState
from gatekeep.loops import LoopController, LoopStop


@pytest.mark.criterion("AC-30")
@pytest.mark.parametrize(
    ("stage", "limit"),
    [
        ("RED", 2),
        ("GREEN", 3),
        ("REVIEW", 2),
    ],
)
def test_stage_limit_stops_loop(stage: str, limit: int) -> None:
    controller = LoopController(red_max=2, green_max=3, review_max=2)

    for attempt in range(limit):
        controller.record_attempt(stage, diff_hash=f"diff-{attempt}", failing_tests=())

    with pytest.raises(LoopStop, match="limit"):
        controller.record_attempt(stage, diff_hash=f"diff-{limit}", failing_tests=())


@pytest.mark.criterion("AC-31")
def test_same_diff_and_failures_stop_as_no_progress() -> None:
    controller = LoopController(red_max=2, green_max=3, review_max=2)
    controller.record_attempt("RED", diff_hash="same-diff", failing_tests=("test_a",))

    with pytest.raises(LoopStop, match="no progress"):
        controller.record_attempt("RED", diff_hash="same-diff", failing_tests=("test_a",))


@pytest.mark.criterion("AC-31")
def test_different_failure_set_allows_progress_check_to_continue() -> None:
    controller = LoopController(red_max=2, green_max=3, review_max=2)
    controller.record_attempt("RED", diff_hash="same-diff", failing_tests=("test_a",))

    result = controller.record_attempt(
        "RED",
        diff_hash="same-diff",
        failing_tests=("test_b",),
    )

    assert result is True


@pytest.mark.criterion("AC-32")
@pytest.mark.parametrize("reason", ["limit", "no progress"])
def test_loop_stop_maps_to_blocked_with_evidence(reason: str) -> None:
    controller = LoopController(red_max=1, green_max=1, review_max=1)

    if reason == "limit":
        stop = LoopStop("limit reached", stage="GREEN", evidence={"attempt": 1})
    else:
        stop = LoopStop("no progress", stage="RED", evidence={"diff_hash": "same"})

    result = controller.blocked_transition(stop)

    assert result == TaskState.BLOCKED
    assert stop.evidence
