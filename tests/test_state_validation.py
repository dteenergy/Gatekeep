import json
from pathlib import Path

import pytest
import yaml

from gatekeep.evidence import EvidenceError, EvidenceRecord
import gatekeep.cli as cli
from gatekeep.persistence import PersistenceError, TaskJournal, TaskStateStore
from gatekeep.projects import ProjectRegistryError, list_projects
from gatekeep.state_validation import (
    SCHEMA_VERSION,
    StateValidationError,
    validate_persisted_path,
)


def valid_evidence() -> dict[str, object]:
    """Return a complete evidence payload."""
    return {
        "config_hash": "a" * 64,
        "contract_hashes": {"SPEC.md": "b" * 64},
        "base_commit": "c" * 40,
        "red_result": {"passed": True},
        "freeze_hashes": {},
        "green_result": {"passed": True},
        "diff_stats": {"files": 0, "added": 0, "removed": 0},
        "loop_counts": {"red": 1, "green": 1, "review": 1},
        "no_progress_flags": [],
    }


@pytest.mark.criterion("AC-90")
def test_persistence_writers_add_current_schema_version(tmp_path: Path) -> None:
    state_file = tmp_path / "state.json"
    events_file = tmp_path / "events.jsonl"
    evidence_file = tmp_path / "evidence.json"
    TaskStateStore(state_file).write({"state": "SELECT"})
    TaskJournal(events_file).append({"event": "transition"})
    EvidenceRecord.write_gatekeep(
        evidence_file,
        state_file,
        valid_evidence(),
    )

    assert json.loads(state_file.read_text(encoding="utf-8"))[
        "schema_version"
    ] == SCHEMA_VERSION
    event = json.loads(events_file.read_text(encoding="utf-8"))
    assert event["schema_version"] == SCHEMA_VERSION
    assert json.loads(evidence_file.read_text(encoding="utf-8"))[
        "schema_version"
    ] == SCHEMA_VERSION


@pytest.mark.criterion("AC-90")
@pytest.mark.parametrize(
    ("store_kind", "content"),
    [
        ("registry", "not json"),
        ("task_state", '{"state": "SELECT"'),
        ("events", '{"schema_version": 1}\nnot json\n'),
        ("evidence", "[]"),
    ],
)
def test_invalid_persisted_json_names_path_and_reason_without_modification(
    tmp_path: Path,
    store_kind: str,
    content: str,
) -> None:
    persisted = tmp_path / f"{store_kind}.json"
    persisted.write_text(content, encoding="utf-8")
    original = persisted.read_bytes()

    with pytest.raises(StateValidationError) as error:
        validate_persisted_path(persisted, store_kind)

    assert str(persisted) in str(error.value)
    assert persisted.read_bytes() == original


@pytest.mark.criterion("AC-90")
@pytest.mark.parametrize(
    ("store_kind", "content"),
    [
        (
            "registry",
            [{"schema_version": 999, "project_id": "gk-12345678",
              "alias": "app", "path": "/tmp/app", "fingerprint": "abc"}],
        ),
        (
            "task_state",
            {"schema_version": 999, "state": "SELECT"},
        ),
        (
            "events",
            {"schema_version": 999, "event": "transition"},
        ),
        (
            "evidence",
            {**valid_evidence(), "schema_version": 999},
        ),
    ],
)
def test_newer_schema_version_is_refused(
    tmp_path: Path,
    store_kind: str,
    content: object,
) -> None:
    persisted = tmp_path / (
        f"{store_kind}.jsonl" if store_kind == "events" else f"{store_kind}.json"
    )
    rendered = (
        json.dumps(content) + "\n"
        if store_kind == "events"
        else json.dumps(content)
    )
    persisted.write_text(rendered, encoding="utf-8")

    with pytest.raises(StateValidationError, match="schema version"):
        validate_persisted_path(persisted, store_kind)


@pytest.mark.criterion("AC-90")
def test_project_yaml_requires_complete_current_schema(
    tmp_path: Path,
) -> None:
    project_file = tmp_path / "project.yaml"
    project_file.write_text(
        "schema_version: 1\n"
        "project_id: gk-12345678\n"
        "alias: app\n",
        encoding="utf-8",
    )

    with pytest.raises(StateValidationError, match="fingerprint"):
        validate_persisted_path(project_file, "project")


@pytest.mark.criterion("AC-90")
def test_task_store_refuses_to_overwrite_corrupt_state(tmp_path: Path) -> None:
    state_file = tmp_path / "state.json"
    state_file.write_text('{"state":', encoding="utf-8")
    original = state_file.read_bytes()

    with pytest.raises(PersistenceError, match=str(state_file)):
        TaskStateStore(state_file).write({"state": "RED"})

    assert state_file.read_bytes() == original
    assert not list(tmp_path.glob("*.tmp"))


@pytest.mark.criterion("AC-90")
def test_evidence_write_validates_state_before_creating_output(
    tmp_path: Path,
) -> None:
    state_file = tmp_path / "state.json"
    state_file.write_text('{"state":', encoding="utf-8")
    evidence_file = tmp_path / "evidence.json"

    with pytest.raises(EvidenceError, match=str(state_file)):
        EvidenceRecord.write_gatekeep(
            evidence_file,
            state_file,
            valid_evidence(),
        )

    assert not evidence_file.exists()


@pytest.mark.criterion("AC-90")
def test_registry_reader_refuses_invalid_persisted_records_without_mutation(
    tmp_path: Path,
) -> None:
    registry_file = tmp_path / "registry.json"
    original = json.dumps(
        [
            {
                "schema_version": SCHEMA_VERSION,
                "project_id": "gk-12345678",
                "alias": "app",
                "path": "/tmp/app",
            }
        ]
    )
    registry_file.write_text(original, encoding="utf-8")

    with pytest.raises(ProjectRegistryError, match="fingerprint"):
        list_projects(registry_file)

    assert registry_file.read_text(encoding="utf-8") == original


@pytest.mark.criterion("AC-90")
def test_run_refuses_corrupt_active_state_without_modification(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    gatekeep_home = tmp_path / "state"
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".git").mkdir()
    (repo / "docs").mkdir()
    (repo / "docs" / "SPEC.md").write_text(
        "## AC-1\n\nSelectable.\n",
        encoding="utf-8",
    )
    (repo / "docs" / "TODO.md").write_text(
        "# Phase1\n\n- [ ] T001 Smoke — AC-1 — depends: none\n",
        encoding="utf-8",
    )
    registry_file = gatekeep_home / "registry.json"
    registry_file.parent.mkdir(parents=True)
    registry_file.write_text(
        json.dumps(
            [
                {
                    "schema_version": SCHEMA_VERSION,
                    "project_id": "gk-12345678",
                    "alias": "app",
                    "path": str(repo),
                    "fingerprint": "abc",
                }
            ]
        ),
        encoding="utf-8",
    )
    state_file = gatekeep_home / "projects" / "gk-12345678" / "state.json"
    state_file.parent.mkdir(parents=True)
    state_file.write_text(
        json.dumps({"state": "SELECT", "task_id": "T001"}),
        encoding="utf-8",
    )
    original = state_file.read_bytes()

    with pytest.raises(SystemExit) as error:
        cli.main(
            [
                "--gatekeep-home",
                str(gatekeep_home),
                "run",
                "app",
            ]
        )

    assert error.value.code == 2
    assert "schema_version" in capsys.readouterr().err
    assert state_file.read_bytes() == original
