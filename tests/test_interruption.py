import json
import os
from pathlib import Path
import signal

import pytest

from gatekeep.interruption import (
    InterruptionController,
)
from gatekeep.locks import acquire_lock_file


@pytest.mark.criterion("AC-103")
def test_interruption_persists_state_and_releases_lock(
    git_repo: Path,
    tmp_path: Path,
) -> None:
    state_file = tmp_path / "state.json"
    state_file.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "state": "GREEN",
                "checkpoint": "RED_VERIFY",
            }
        ),
        encoding="utf-8",
    )
    lock = acquire_lock_file(git_repo, "test-host")
    controller = InterruptionController(
        state_file,
        tmp_path / "events.jsonl",
        lock,
    )

    result = controller.interrupt(
        current_step="GREEN",
        checkpoint="RED_VERIFY",
        partial_output='{"unfinished":true}',
    )

    state = json.loads(state_file.read_text())
    assert result["state"] == "INTERRUPTED"
    assert state["state"] == "INTERRUPTED"
    assert state["current_step"] == "GREEN"
    assert state["checkpoint"] == "RED_VERIFY"
    assert state["partial_output_discarded"] is True
    assert not (git_repo / ".git" / "gatekeep.lock").exists()


@pytest.mark.criterion("AC-103")
def test_first_sigint_persists_and_second_exits_immediately(
    git_repo: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state_file = tmp_path / "state.json"
    state_file.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "state": "REVIEW",
                "checkpoint": "GREEN_VERIFY",
            }
        ),
        encoding="utf-8",
    )
    controller = InterruptionController(
        state_file,
        tmp_path / "events.jsonl",
        acquire_lock_file(git_repo, "test-host"),
    )
    controller.current_step = "REVIEW"
    controller.checkpoint = "GREEN_VERIFY"
    exit_code: list[int] = []
    monkeypatch.setattr(
        controller,
        "_exit",
        lambda code: exit_code.append(code),
    )

    controller.signal(signal.SIGINT, None)
    controller.signal(signal.SIGINT, None)

    assert exit_code == [130, 130]
    assert json.loads(state_file.read_text())["state"] == "INTERRUPTED"


@pytest.mark.criterion("AC-103")
@pytest.mark.parametrize("state", [
    "SELECT",
    "BRANCH",
    "INSTRUCT",
    "RED",
    "RED_VERIFY",
    "GREEN",
    "GREEN_VERIFY",
    "REVIEW",
    "REVIEW_VALIDATE",
    "GATE",
])
def test_interruption_can_reconstruct_each_runtime_state(
    git_repo: Path,
    tmp_path: Path,
    state: str,
) -> None:
    state_file = tmp_path / f"{state}.json"
    state_file.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "state": state,
                "checkpoint": state,
            }
        ),
        encoding="utf-8",
    )
    controller = InterruptionController(
        state_file,
        tmp_path / "events.jsonl",
        acquire_lock_file(git_repo, "test-host"),
    )

    controller.interrupt(state, state)
    persisted = json.loads(state_file.read_text())

    assert persisted["state"] == "INTERRUPTED"
    assert persisted["interrupted_state"] == state
