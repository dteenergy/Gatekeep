import json
from pathlib import Path
import subprocess

import pytest

from gatekeep.acceptance import append_memory_entry, tick_todo
from gatekeep.persistence import TaskStateStore
from gatekeep.sequences import (
    audit_round_dir,
    decision_commit_artifacts,
)


@pytest.mark.criterion("AC-57")
def test_acceptance_records_are_persisted_and_committed(
    git_repo: Path,
) -> None:
    task_id = "T026"
    criterion = "AC-57"
    todo_file = git_repo / "TODO.md"
    memory_file = git_repo / "MEMORY.md"
    state_file = git_repo / ".gatekeep" / "state.json"
    todo_file.write_text(
        f"- [ ] {task_id} Acceptance — {criterion}\n",
        encoding="utf-8",
    )
    memory_file.write_text("# Memory\n\n", encoding="utf-8")

    tick_todo(todo_file, task_id, "ACCEPTING")
    append_memory_entry(
        memory_file,
        "ACCEPTING",
        f"\n## {task_id} — Accepted\n- Done: acceptance ({criterion})\n",
        task_id,
        (criterion,),
        (),
    )
    TaskStateStore(state_file).write(
        {
            "state": "ACCEPTED",
            "completed_steps": [
                "decision",
                "tick_todo",
                "append_memory",
                "commit",
            ],
        }
    )
    subprocess.run(
        ["git", "-C", str(git_repo), "add", "TODO.md", "MEMORY.md"],
        check=True,
    )
    subprocess.run(
        ["git", "-C", str(git_repo), "commit", "-qm", f"{task_id}: accept task"],
        check=True,
    )

    assert todo_file.read_text(encoding="utf-8").startswith(f"- [x] {task_id}")
    assert f"## {task_id}" in memory_file.read_text(encoding="utf-8")
    committed = subprocess.run(
        ["git", "-C", str(git_repo), "show", "--format=", "--name-only"],
        check=True,
        capture_output=True,
        text=True,
    )
    assert {"TODO.md", "MEMORY.md"} <= set(committed.stdout.splitlines())
    assert json.loads(state_file.read_text(encoding="utf-8"))["state"] == "ACCEPTED"


@pytest.mark.criterion("AC-58")
def test_decision_audit_artifact_is_written_to_round_commit(
    git_repo: Path,
) -> None:
    audit_dir = audit_round_dir(".gatekeep", "T026", 2)
    round_dir = git_repo / audit_dir
    round_dir.mkdir(parents=True)
    artifacts = (
        "instructions.md",
        "review.md",
        "evidence.json",
        "decision.md",
        "next.md",
    )
    for artifact in artifacts:
        (round_dir / artifact).write_text(
            f"{artifact}\n",
            encoding="utf-8",
        )
    decision = decision_commit_artifacts(audit_dir, artifacts)

    subprocess.run(
        ["git", "-C", str(git_repo), "add", audit_dir],
        check=True,
    )
    subprocess.run(
        ["git", "-C", str(git_repo), "commit", "-qm", "T026: reject round 2"],
        check=True,
    )
    committed_paths = subprocess.run(
        ["git", "-C", str(git_repo), "show", "--format=", "--name-only"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.splitlines()

    assert decision["artifacts"] == artifacts
    assert {
        f"{audit_dir}/{artifact}"
        for artifact in artifacts
    } <= set(committed_paths)
