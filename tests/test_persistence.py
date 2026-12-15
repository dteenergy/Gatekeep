import json
from pathlib import Path

import pytest

from gatekeep.persistence import PersistenceError, TaskPersistence
import gatekeep.persistence as persistence


@pytest.mark.criterion("AC-66")
def test_state_write_is_atomic_and_never_leaves_temp(tmp_path: Path) -> None:
    state_file = tmp_path / "tasks" / "T027" / "state.json"
    store = persistence.TaskStateStore(state_file)

    store.write({"state": "INSTRUCT", "round": 1})

    assert json.loads(state_file.read_text(encoding="utf-8"))["state"] == "INSTRUCT"
    assert not list(state_file.parent.glob("*.tmp"))


@pytest.mark.criterion("AC-66")
def test_state_store_preserves_partial_update_fields(tmp_path: Path) -> None:
    state_file = tmp_path / "state.json"
    store = persistence.TaskStateStore(state_file)
    store.write({"state": "RED", "round": 1})
    store.write({"state": "RED_VERIFY"})

    state = json.loads(state_file.read_text(encoding="utf-8"))
    assert state["state"] == "RED_VERIFY"
    assert state["round"] == 1


@pytest.mark.criterion("AC-66")
def test_event_journal_is_append_only(tmp_path: Path) -> None:
    journal_file = tmp_path / "events.jsonl"
    store = persistence.TaskJournal(journal_file)

    store.append({"event": "transition", "state": "INSTRUCT"})
    store.append({"event": "tool", "name": "submit_instructions"})

    lines = journal_file.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    assert json.loads(lines[0])["state"] == "INSTRUCT"
    assert json.loads(lines[1])["name"] == "submit_instructions"


@pytest.mark.criterion("AC-5")
def test_config_snapshot_is_frozen_for_task_round(tmp_path: Path) -> None:
    snapshot_file = tmp_path / "config.snapshot.json"
    snapshot = persistence.ConfigSnapshot(snapshot_file)
    snapshot.write({"loops": {"red_max": 2}, "endpoint": "http://local"})

    snapshot.write({"loops": {"red_max": 99}})

    resolved = json.loads(snapshot_file.read_text(encoding="utf-8"))
    assert resolved["loops"]["red_max"] == 2
    assert resolved["endpoint"] == "http://local"
