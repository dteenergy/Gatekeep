import json
from pathlib import Path

import pytest

from gatekeep.engine import ScriptedFakeModel, TaskEngine, TaskState
from gatekeep.persistence import TaskStateStore


TRANSITIONS = {
    TaskState.SELECT: ("eligible", TaskState.BRANCH),
    TaskState.BRANCH: ("branch", TaskState.INSTRUCT),
    TaskState.INSTRUCT: ("packet", TaskState.RED),
    TaskState.RED: ("red_done", TaskState.RED_VERIFY),
    TaskState.RED_VERIFY: ("red_verified", TaskState.GREEN),
    TaskState.GREEN: ("green_done", TaskState.GREEN_VERIFY),
    TaskState.GREEN_VERIFY: ("green_verified", TaskState.REVIEW),
    TaskState.REVIEW: ("report", TaskState.REVIEW_VALIDATE),
    TaskState.REVIEW_VALIDATE: ("review_valid", TaskState.GATE),
    TaskState.GATE: ("accept", TaskState.ACCEPTING),
    TaskState.ACCEPTING: ("accepted", TaskState.ACCEPTED),
}


@pytest.mark.criterion("AC-74")
@pytest.mark.parametrize("state", tuple(TRANSITIONS))
def test_persisted_transition_resumes_from_same_state(
    tmp_path: Path,
    state: TaskState,
) -> None:
    state_file = tmp_path / "state.json"
    engine = TaskEngine(
        state_file=state_file,
        model=ScriptedFakeModel([]),
        state=state,
    )
    action, expected = TRANSITIONS[state]

    engine.advance(action)

    persisted = json.loads(state_file.read_text(encoding="utf-8"))
    reconstructed = TaskEngine(
        state_file=state_file,
        model=ScriptedFakeModel([]),
        state=TaskState(persisted["state"]),
    )
    assert reconstructed.state == expected
    assert persisted["state"] == expected.value


@pytest.mark.criterion("AC-74")
def test_partial_state_updates_survive_reconstruction(tmp_path: Path) -> None:
    state_file = tmp_path / "state.json"
    store = TaskStateStore(state_file)
    store.write(
        {
            "state": "ACCEPTING",
            "completed_steps": ["decision", "tick_todo"],
            "task_id": "T034",
        }
    )
    store.write(
        {
            "completed_steps": [
                "decision",
                "tick_todo",
                "append_memory",
            ]
        }
    )

    recovered = json.loads(state_file.read_text(encoding="utf-8"))

    assert recovered == {
        "completed_steps": ["decision", "tick_todo", "append_memory"],
        "schema_version": 1,
        "state": "ACCEPTING",
        "task_id": "T034",
    }


@pytest.mark.criterion("AC-74")
def test_repeated_state_write_does_not_duplicate_accept_substeps(
    tmp_path: Path,
) -> None:
    state_file = tmp_path / "state.json"
    store = TaskStateStore(state_file)
    completed = ["decision", "tick_todo", "append_memory"]

    store.write({"state": "ACCEPTING", "completed_steps": completed})
    store.write({"state": "ACCEPTING", "completed_steps": completed})

    recovered = json.loads(state_file.read_text(encoding="utf-8"))
    assert recovered["completed_steps"] == completed
    assert recovered["completed_steps"].count("tick_todo") == 1
