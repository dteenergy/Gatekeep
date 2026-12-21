import json
from pathlib import Path

import pytest

from gatekeep.engine import (
    EngineError,
    ScriptedFakeModel,
    TaskEngine,
    TaskState,
)


@pytest.mark.criterion("AC-27")
@pytest.mark.criterion("AC-28")
def test_normal_task_loop_transitions_are_enforced(tmp_path: Path) -> None:
    model = ScriptedFakeModel(
        [
            "BRANCH",
            "INSTRUCT",
            "RED",
            "RED_VERIFY",
            "GREEN",
            "GREEN_VERIFY",
            "REVIEW",
            "REVIEW_VALIDATE",
            "GATE",
        ]
    )
    engine = TaskEngine(state_file=tmp_path / "state.json", model=model)

    assert engine.state == TaskState.SELECT
    engine.advance("eligible")
    assert engine.state == TaskState.BRANCH
    engine.advance("branch")
    assert engine.state == TaskState.INSTRUCT
    engine.advance("packet")
    assert engine.state == TaskState.RED
    engine.advance("red_done")
    assert engine.state == TaskState.RED_VERIFY
    engine.advance("red_verified")
    assert engine.state == TaskState.GREEN
    engine.advance("green_done")
    assert engine.state == TaskState.GREEN_VERIFY
    engine.advance("green_verified")
    assert engine.state == TaskState.REVIEW
    engine.advance("report")
    assert engine.state == TaskState.REVIEW_VALIDATE
    engine.advance("review_valid")
    assert engine.state == TaskState.GATE


@pytest.mark.criterion("AC-27")
def test_engine_rejects_attempt_to_skip_state(tmp_path: Path) -> None:
    engine = TaskEngine(
        state_file=tmp_path / "state.json",
        model=ScriptedFakeModel([]),
    )

    with pytest.raises(EngineError, match="skip"):
        engine.advance("branch")

    assert engine.state == TaskState.SELECT
    assert not (tmp_path / "state.json").exists()


@pytest.mark.criterion("AC-27")
def test_transition_is_persisted_before_return(tmp_path: Path) -> None:
    state_file = tmp_path / "state.json"
    engine = TaskEngine(
        state_file=state_file,
        model=ScriptedFakeModel(["BRANCH"]),
    )

    engine.advance("eligible")

    state = json.loads(state_file.read_text(encoding="utf-8"))
    assert state["state"] == "BRANCH"


@pytest.mark.criterion("AC-28")
@pytest.mark.parametrize(
    ("start", "action", "result"),
    [
        ("SELECT", "eligible", "BRANCH"),
        ("BRANCH", "branch", "INSTRUCT"),
        ("INSTRUCT", "packet", "RED"),
        ("RED", "red_done", "RED_VERIFY"),
        ("RED_VERIFY", "red_verified", "GREEN"),
        ("GREEN", "green_done", "GREEN_VERIFY"),
        ("GREEN_VERIFY", "green_verified", "REVIEW"),
        ("REVIEW", "report", "REVIEW_VALIDATE"),
        ("REVIEW_VALIDATE", "review_valid", "GATE"),
        ("GATE", "accept", "ACCEPTING"),
        ("ACCEPTING", "accepted", "ACCEPTED"),
        ("GATE", "reject", "REJECTING"),
        ("REJECTING", "rejected", "INSTRUCT"),
    ],
)
def test_all_primary_transitions(
    tmp_path: Path,
    start: str,
    action: str,
    result: str,
) -> None:
    engine = TaskEngine(
        state=TaskState(start),
        state_file=tmp_path / f"{start}-{action}.json",
        model=ScriptedFakeModel([]),
    )

    engine.advance(action)

    assert engine.state == TaskState(result)


@pytest.mark.criterion("AC-100")
@pytest.mark.parametrize(
    ("start", "action", "result"),
    [
        ("RED_VERIFY", "red_retry", "RED"),
        ("RED_VERIFY", "red_blocked", "BLOCKED"),
        ("GREEN_VERIFY", "green_retry", "GREEN"),
        ("GREEN_VERIFY", "green_blocked", "BLOCKED"),
        ("REVIEW_VALIDATE", "retry_review", "REVIEW"),
        ("REVIEW_VALIDATE", "review_to_red", "RED"),
        ("REVIEW_VALIDATE", "review_to_green", "GREEN"),
        ("REVIEW_VALIDATE", "review_to_blocked", "BLOCKED"),
    ],
)
def test_failure_retry_and_block_transitions_are_explicit(
    tmp_path: Path,
    start: str,
    action: str,
    result: str,
) -> None:
    engine = TaskEngine(
        state=TaskState(start),
        state_file=tmp_path / f"{start}-{action}.json",
        model=ScriptedFakeModel([]),
    )

    engine.advance(action)

    assert engine.state == TaskState(result)
