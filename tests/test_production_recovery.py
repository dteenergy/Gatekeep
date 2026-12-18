import json
from pathlib import Path
import subprocess

import pytest

from gatekeep.engine import TaskState
from gatekeep.gate_transaction import GateTransaction
from gatekeep.production_recovery import (
    ProductionRecovery,
    ProductionRecoveryError,
)


def git(repo: Path, *arguments: str) -> str:
    """Run Git and return stdout."""
    return subprocess.run(
        ["git", "-C", str(repo), *arguments],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def state_file(tmp_path: Path, state: str = "INTERRUPTED") -> Path:
    """Write one valid persisted state."""
    path = tmp_path / "state.json"
    path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "state": state,
                "task_id": "T058",
                "completed_steps": ["decision", "tick_todo"],
                "checkpoint": "GREEN_VERIFY",
                "branch_head": "abc123",
                "contract_hashes": {"SPEC.md": "old"},
            }
        ),
        encoding="utf-8",
    )
    return path


@pytest.mark.criterion("AC-98")
def test_recovery_plan_resumes_exact_persisted_transition(
    git_repo: Path,
    tmp_path: Path,
) -> None:
    path = state_file(tmp_path)
    plan = ProductionRecovery(
        path,
        tmp_path / "events.jsonl",
        git_repo,
    ).plan(
        fingerprint_matches=True,
        branch_head_matches=True,
        working_tree_dirty=False,
        contracts_changed=False,
    )

    assert plan.state == TaskState.INTERRUPTED
    assert plan.completed_steps == ("decision", "tick_todo")
    assert plan.rerun_state is True
    assert plan.rebaseline is False


@pytest.mark.criterion("AC-98")
@pytest.mark.parametrize(
    ("fingerprint", "branch", "message"),
    [
        (False, True, "fingerprint"),
        (True, False, "branch head"),
    ],
)
def test_recovery_refuses_mismatched_repository_identity(
    git_repo: Path,
    tmp_path: Path,
    fingerprint: bool,
    branch: bool,
    message: str,
) -> None:
    recovery = ProductionRecovery(
        state_file(tmp_path),
        tmp_path / "events.jsonl",
        git_repo,
    )

    with pytest.raises(ProductionRecoveryError, match=message):
        recovery.plan(
            fingerprint_matches=fingerprint,
            branch_head_matches=branch,
            working_tree_dirty=False,
            contracts_changed=False,
        )


@pytest.mark.criterion("AC-98")
def test_dirty_recovery_requires_keep_or_discard_choice(
    git_repo: Path,
    tmp_path: Path,
) -> None:
    recovery = ProductionRecovery(
        state_file(tmp_path),
        tmp_path / "events.jsonl",
        git_repo,
    )

    with pytest.raises(ProductionRecoveryError, match="dirty"):
        recovery.plan(True, True, True, False)

    kept = recovery.plan(True, True, True, False, dirty_action="keep")
    assert kept.state == TaskState.INTERRUPTED


@pytest.mark.criterion("AC-98")
def test_contract_change_routes_recovery_to_rebaseline(
    git_repo: Path,
    tmp_path: Path,
) -> None:
    plan = ProductionRecovery(
        state_file(tmp_path),
        tmp_path / "events.jsonl",
        git_repo,
    ).plan(
        True,
        True,
        False,
        True,
    )

    assert plan.rebaseline is True


@pytest.mark.criterion("AC-98")
def test_resume_override_is_journaled_and_preserves_state(
    git_repo: Path,
    tmp_path: Path,
) -> None:
    path = state_file(tmp_path)
    journal = tmp_path / "events.jsonl"
    recovery = ProductionRecovery(path, journal, git_repo)
    original = path.read_bytes()

    result = recovery.override(
        "resume",
        "Continue from verified checkpoint",
        checkpoint="GREEN_VERIFY",
    )

    assert result["command"] == "resume"
    assert json.loads(journal.read_text())["note"] == (
        "Continue from verified checkpoint"
    )
    assert path.read_bytes() == original


@pytest.mark.criterion("AC-98")
def test_gate_transaction_replay_after_partial_accept_has_one_effect(
    git_repo: Path,
    tmp_path: Path,
) -> None:
    (git_repo / "TODO.md").write_text(
        "- [x] T058 Recovery — AC-98\n",
        encoding="utf-8",
    )
    (git_repo / "MEMORY.md").write_text(
        "# Memory\n\n## T058 — 2026-12-18 — Accepted\n"
        "- Done: Recovery (AC-98)\n",
        encoding="utf-8",
    )
    git(git_repo, "add", ".")
    git(git_repo, "commit", "-qm", "partial accept")
    git(git_repo, "switch", "-c", "feature/Phase8-T058-Recovery")
    path = state_file(tmp_path, state="ACCEPTING")
    path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "state": "ACCEPTING",
                "completed_steps": ["decision", "tick_todo", "append_memory"],
                "task_id": "T058",
                "round": 1,
            }
        ),
        encoding="utf-8",
    )
    transaction = GateTransaction(
        repo=git_repo,
        state_file=path,
        journal_file=tmp_path / "events.jsonl",
        task_id="T058",
        criterion_ids=("AC-98",),
        round_number=1,
        branch="feature/Phase8-T058-Recovery",
        base_branch="main",
        audit_dir=".gatekeep",
        todo_path="TODO.md",
        memory_path="MEMORY.md",
    )

    result = transaction.accept(
        state="ACCEPTING",
        memory_entry=(
            "\n## T058 — 2026-12-18 — Accepted\n"
            "- Done: Recovery (AC-98)\n"
        ),
        commit_message="T058: accept recovery\n\nAC-98",
    )

    assert result.state == "ACCEPTED"
    assert (git_repo / "MEMORY.md").read_text().count("## T058") == 1
    assert (git_repo / "TODO.md").read_text().count("- [x] T058") == 1
