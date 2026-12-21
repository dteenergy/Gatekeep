import json
from pathlib import Path

import pytest

from gatekeep.engine import EngineError, TaskState
from gatekeep.orchestrator import (
    OrchestrationError,
    Orchestrator,
)


ACTIONS = {
    TaskState.SELECT: "eligible",
    TaskState.BRANCH: "branch",
    TaskState.INSTRUCT: "packet",
    TaskState.RED: "red_done",
    TaskState.RED_VERIFY: "red_verified",
    TaskState.GREEN: "green_done",
    TaskState.GREEN_VERIFY: "green_verified",
    TaskState.REVIEW: "report",
    TaskState.REVIEW_VALIDATE: "review_valid",
}


@pytest.mark.criterion("AC-92")
def test_orchestrator_runs_each_handler_and_stops_at_gate(
    tmp_path: Path,
) -> None:
    state_file = tmp_path / "state.json"
    observed: list[TaskState] = []

    def handler(state: TaskState) -> str:
        observed.append(state)
        if state is not TaskState.SELECT:
            persisted = json.loads(state_file.read_text(encoding="utf-8"))
            assert persisted["state"] == state.value
        return ACTIONS[state]

    orchestrator = Orchestrator(
        state_file=state_file,
        initial_state=TaskState.SELECT,
        handlers={state: handler for state in ACTIONS},
    )

    result = orchestrator.run()

    assert result.state == TaskState.GATE
    assert result.steps == tuple(ACTIONS)
    assert observed == list(ACTIONS)
    assert json.loads(state_file.read_text(encoding="utf-8"))[
        "state"
    ] == "GATE"


@pytest.mark.criterion("AC-92")
def test_orchestrator_preserves_persisted_task_metadata(
    tmp_path: Path,
) -> None:
    state_file = tmp_path / "state.json"
    state_file.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "state": "SELECT",
                "task_id": "T052",
                "round": 1,
            }
        ),
        encoding="utf-8",
    )
    orchestrator = Orchestrator(
        state_file=state_file,
        initial_state=TaskState.SELECT,
        handlers={
            TaskState.SELECT: lambda state: "eligible",
        },
        stop_states=frozenset({TaskState.BRANCH}),
    )

    result = orchestrator.run()
    persisted = json.loads(state_file.read_text(encoding="utf-8"))

    assert result.state == TaskState.BRANCH
    assert persisted == {
        "schema_version": 1,
        "state": "BRANCH",
        "task_id": "T052",
        "round": 1,
    }


@pytest.mark.criterion("AC-66")
@pytest.mark.criterion("AC-108")
def test_orchestrator_persists_transition_and_metadata_in_single_atomic_fsynced_write(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import os

    state_file = tmp_path / "state.json"
    state_file.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "state": "SELECT",
                "task_id": "T069",
                "round": 1,
            }
        ),
        encoding="utf-8",
    )

    observed_writes: list[dict[str, object]] = []
    fsync_calls = 0
    real_replace = Path.replace
    real_fsync = os.fsync

    def tracking_fsync(fd: int) -> None:
        nonlocal fsync_calls
        fsync_calls += 1
        real_fsync(fd)

    def tracking_replace(self: Path, target: Path) -> Path:
        if Path(target) == state_file:
            observed_writes.append(
                json.loads(self.read_text(encoding="utf-8"))
            )
        return real_replace(self, target)

    monkeypatch.setattr(os, "fsync", tracking_fsync)
    monkeypatch.setattr(Path, "replace", tracking_replace)

    orchestrator = Orchestrator(
        state_file=state_file,
        initial_state=TaskState.SELECT,
        handlers={
            TaskState.SELECT: lambda state: "eligible",
        },
        stop_states=frozenset({TaskState.BRANCH}),
    )

    result = orchestrator.run()

    assert result.state == TaskState.BRANCH
    assert len(observed_writes) == 1
    assert observed_writes[0]["state"] == "BRANCH"
    assert observed_writes[0]["task_id"] == "T069"
    assert observed_writes[0]["round"] == 1
    assert fsync_calls >= 1


@pytest.mark.criterion("AC-92")
def test_orchestrator_reconstructs_validated_state(tmp_path: Path) -> None:
    state_file = tmp_path / "state.json"
    state_file.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "state": "RED_VERIFY",
                "task_id": "T052",
            }
        ),
        encoding="utf-8",
    )

    orchestrator = Orchestrator.from_state_file(
        state_file,
        handlers={
            TaskState.RED_VERIFY: lambda state: "red_verified",
        },
        stop_states=frozenset({TaskState.GREEN}),
    )
    result = orchestrator.run()

    assert result.state == TaskState.GREEN
    assert result.steps == (TaskState.RED_VERIFY,)


@pytest.mark.criterion("AC-92")
def test_orchestrator_preserves_handler_persisted_metadata(
    tmp_path: Path,
) -> None:
    state_file = tmp_path / "state.json"
    state_file.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "state": "RED",
                "task_id": "T052",
            }
        ),
        encoding="utf-8",
    )

    def handler(state: TaskState) -> str:
        persisted = json.loads(state_file.read_text())
        persisted["model_deliverable"] = {"stage": "RED"}
        state_file.write_text(json.dumps(persisted), encoding="utf-8")
        return "red_done"

    result = Orchestrator(
        state_file,
        TaskState.RED,
        {TaskState.RED: handler},
        stop_states=frozenset({TaskState.RED_VERIFY}),
    ).run()

    persisted = json.loads(state_file.read_text())
    assert result.state == TaskState.RED_VERIFY
    assert persisted["model_deliverable"] == {"stage": "RED"}


@pytest.mark.criterion("AC-92")
def test_missing_handler_stops_without_transition(tmp_path: Path) -> None:
    state_file = tmp_path / "state.json"
    orchestrator = Orchestrator(
        state_file=state_file,
        initial_state=TaskState.GREEN,
        handlers={},
    )

    with pytest.raises(OrchestrationError, match="GREEN"):
        orchestrator.run()

    assert orchestrator.engine.state == TaskState.GREEN
    assert not state_file.exists()


@pytest.mark.criterion("AC-100")
def test_orchestrator_preflights_next_handler_before_transition(
    tmp_path: Path,
) -> None:
    state_file = tmp_path / "state.json"
    calls = []
    orchestrator = Orchestrator(
        state_file=state_file,
        initial_state=TaskState.RED,
        handlers={
            TaskState.RED: lambda state: calls.append(state) or "red_done",
        },
    )

    with pytest.raises(OrchestrationError, match="RED_VERIFY"):
        orchestrator.run()

    assert calls == []
    assert orchestrator.engine.state == TaskState.RED
    assert not state_file.exists()


@pytest.mark.criterion("AC-92")
def test_invalid_handler_action_does_not_persist_transition(
    tmp_path: Path,
) -> None:
    state_file = tmp_path / "state.json"
    orchestrator = Orchestrator(
        state_file=state_file,
        initial_state=TaskState.RED,
        handlers={
            TaskState.RED: lambda state: "green_done",
            TaskState.RED_VERIFY: lambda state: "red_verified",
        },
    )

    with pytest.raises(EngineError, match="invalid state transition"):
        orchestrator.run()

    assert orchestrator.engine.state == TaskState.RED
    assert not state_file.exists()


@pytest.mark.criterion("AC-92")
@pytest.mark.parametrize(
    "state",
    [
        TaskState.GATE,
        TaskState.BLOCKED,
        TaskState.INTERRUPTED,
        TaskState.ACCEPTED,
        TaskState.ABANDONED,
        TaskState.SUPERSEDED,
    ],
)
def test_orchestrator_does_not_run_stop_states(
    tmp_path: Path,
    state: TaskState,
) -> None:
    invoked = False

    def handler(current: TaskState) -> str:
        nonlocal invoked
        invoked = True
        return "invalid"

    result = Orchestrator(
        state_file=tmp_path / "state.json",
        initial_state=state,
        handlers={state: handler},
    ).run()

    assert result.state == state
    assert result.steps == ()
    assert invoked is False
