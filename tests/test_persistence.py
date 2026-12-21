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


@pytest.mark.criterion("AC-108")
def test_event_journal_append_scales_linearly_without_rereading_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import time
    import gatekeep.state_validation as state_validation

    reread_calls = 0
    original_load = state_validation._load_json_lines

    def counting_load(path: Path) -> list[object]:
        nonlocal reread_calls
        reread_calls += 1
        return original_load(path)

    monkeypatch.setattr(state_validation, "_load_json_lines", counting_load)

    journal_file = tmp_path / "events.jsonl"
    store = persistence.TaskJournal(journal_file)

    started = time.perf_counter()
    for index in range(500):
        store.append({"event": "step", "index": index})
    elapsed = time.perf_counter() - started

    assert reread_calls == 0
    assert elapsed < 0.5
    lines = journal_file.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 500
    assert json.loads(lines[-1])["schema_version"] == 1


@pytest.mark.criterion("AC-66")
@pytest.mark.criterion("AC-108")
def test_task_state_store_write_reads_once_and_fsyncs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import os

    state_file = tmp_path / "state.json"
    store = persistence.TaskStateStore(state_file)
    store.write({"state": "SELECT", "task_id": "T069"})

    fsync_calls = 0
    json_load_calls = 0
    real_fsync = os.fsync
    real_json_load = json.load

    def counting_fsync(fd: int) -> None:
        nonlocal fsync_calls
        fsync_calls += 1
        real_fsync(fd)

    def counting_json_load(stream: object) -> object:
        nonlocal json_load_calls
        json_load_calls += 1
        return real_json_load(stream)

    monkeypatch.setattr(os, "fsync", counting_fsync)
    monkeypatch.setattr(json, "load", counting_json_load)

    store.write({"state": "BRANCH"})

    assert json_load_calls == 1
    assert fsync_calls >= 1
    final = json.loads(state_file.read_text(encoding="utf-8"))
    assert final["state"] == "BRANCH"
    assert final["task_id"] == "T069"
