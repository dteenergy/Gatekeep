import json
from pathlib import Path
import subprocess

import pytest

import gatekeep.cli as cli
from gatekeep.gate_transaction import (
    GateTransaction,
    GateTransactionError,
)
from gatekeep.projects import add_project


def git(repo: Path, *arguments: str) -> str:
    """Run Git and return stdout."""
    return subprocess.run(
        ["git", "-C", str(repo), *arguments],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def transaction(
    git_repo: Path,
    tmp_path: Path,
) -> GateTransaction:
    """Build one initialized gate transaction."""
    return GateTransaction(
        repo=git_repo,
        state_file=tmp_path / "state.json",
        journal_file=tmp_path / "events.jsonl",
        task_id="T057",
        criterion_ids=("AC-97",),
        round_number=1,
        branch=git(git_repo, "branch", "--show-current"),
        base_branch="main",
        audit_dir=".gatekeep",
        todo_path="TODO.md",
        memory_path="MEMORY.md",
    )


def prepare_gate(git_repo: Path, tmp_path: Path) -> GateTransaction:
    """Create contracts and a task branch for a gate transaction."""
    (git_repo / "TODO.md").write_text(
        "- [ ] T057 Gate transaction — AC-97 — depends: none\n",
        encoding="utf-8",
    )
    (git_repo / "MEMORY.md").write_text("# Memory\n\n", encoding="utf-8")
    (git_repo / "feature.py").write_text("VALUE = 1\n", encoding="utf-8")
    git(git_repo, "add", ".")
    git(git_repo, "commit", "-qm", "base contracts")
    git(git_repo, "switch", "-c", "feature/Phase8-T057-GateTransaction")
    (git_repo / "feature.py").write_text("VALUE = 2\n", encoding="utf-8")
    git(git_repo, "add", "feature.py")
    git(git_repo, "commit", "-qm", "implementation")
    gate = transaction(git_repo, tmp_path)
    gate.state_file.write_text(
        json.dumps({"schema_version": 1, "state": "GATE"}),
        encoding="utf-8",
    )
    return gate


@pytest.mark.criterion("AC-97")
@pytest.mark.criterion("AC-52")
@pytest.mark.criterion("AC-53")
@pytest.mark.criterion("AC-57")
def test_accept_executes_complete_commit_and_merge(
    git_repo: Path,
    tmp_path: Path,
) -> None:
    gate = prepare_gate(git_repo, tmp_path)
    entry = (
        "\n## T057 — 2026-12-18 — Accepted\n"
        "- Done: Gate transaction (AC-97)\n"
        "- Decisions: none\n"
        "- Commits: pending\n"
    )

    result = gate.accept(
        state="GATE",
        memory_entry=entry,
        commit_message="T057: accept gate transaction\n\nAC-97",
    )

    assert result.state == "ACCEPTED"
    assert result.merged is True
    assert result.completed_steps == (
        "decision",
        "tick_todo",
        "append_memory",
        "commit",
        "merge",
    )
    assert "- [x] T057" in (git_repo / "TODO.md").read_text()
    assert "## T057" in (git_repo / "MEMORY.md").read_text()
    assert git(git_repo, "branch", "--show-current") == "main"
    assert git(git_repo, "log", "-1", "--pretty=%s").startswith(
        "T057:"
    )
    round_dir = git_repo / ".gatekeep" / "T057" / "round-1"
    assert (round_dir / "decision.md").read_text() == "accept\n"
    state = json.loads(gate.state_file.read_text())
    assert state["state"] == "ACCEPTED"


@pytest.mark.criterion("AC-97")
@pytest.mark.criterion("AC-58")
def test_reject_commits_note_and_next_instructions_without_merge(
    git_repo: Path,
    tmp_path: Path,
) -> None:
    gate = prepare_gate(git_repo, tmp_path)
    branch_head = git(git_repo, "rev-parse", "HEAD")

    result = gate.reject(
        state="GATE",
        note="Add the missing edge case",
        commit_message="T057: reject gate round 1\n\nAC-97",
        next_instructions="Round 2: add the edge case.",
    )

    assert result.state == "INSTRUCT"
    assert result.merged is False
    assert result.completed_steps == (
        "decision",
        "commit_audit",
        "next_instructions",
    )
    assert git(git_repo, "branch", "--show-current") == gate.branch
    assert git(git_repo, "rev-parse", "main") != git(
        git_repo,
        "rev-parse",
        gate.branch,
    )
    assert git(git_repo, "rev-parse", "HEAD") != branch_head
    round_dir = git_repo / ".gatekeep" / "T057" / "round-1"
    assert "missing edge case" in (round_dir / "decision.md").read_text()
    assert (round_dir / "next.md").read_text() == (
        "Round 2: add the edge case."
    )


@pytest.mark.criterion("AC-97")
def test_accept_replay_does_not_duplicate_side_effects(
    git_repo: Path,
    tmp_path: Path,
) -> None:
    gate = prepare_gate(git_repo, tmp_path)
    entry = (
        "\n## T057 — 2026-12-18 — Accepted\n"
        "- Done: Gate transaction (AC-97)\n"
        "- Decisions: none\n"
    )
    gate.accept(
        "GATE",
        entry,
        "T057: accept gate transaction\n\nAC-97",
    )
    commit_count = git(git_repo, "rev-list", "--count", "main")

    replay = gate.accept(
        "ACCEPTED",
        entry,
        "T057: accept gate transaction\n\nAC-97",
    )

    assert replay.state == "ACCEPTED"
    assert git(git_repo, "rev-list", "--count", "main") == commit_count
    assert (git_repo / "MEMORY.md").read_text().count("## T057") == 1


@pytest.mark.criterion("AC-82")
@pytest.mark.criterion("AC-83")
def test_gate_transaction_requires_gate_and_reject_note(
    git_repo: Path,
    tmp_path: Path,
) -> None:
    gate = prepare_gate(git_repo, tmp_path)

    with pytest.raises(GateTransactionError, match="GATE"):
        gate.accept("GREEN_VERIFY", "entry", "message")
    with pytest.raises(GateTransactionError, match="note"):
        gate.reject("GATE", " ", "message", "next")


@pytest.mark.criterion("AC-97")
@pytest.mark.criterion("AC-81")
def test_gate_transaction_can_render_summary_from_persisted_artifacts(
    git_repo: Path,
    tmp_path: Path,
) -> None:
    gate = prepare_gate(git_repo, tmp_path)
    state = json.loads(gate.state_file.read_text())
    evidence = tmp_path / "evidence.json"
    review = tmp_path / "review.json"
    evidence.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "red_result": {"passed": True},
                "green_result": {"passed": True},
                "freeze_hashes": {"tests/test_feature.py": "a" * 64},
                "diff_stats": {"files": 2, "added": 8, "removed": 1},
                "loop_counts": {"red": 1, "green": 1, "review": 1},
                "open_proposals": [],
            }
        ),
        encoding="utf-8",
    )
    review.write_text(
        json.dumps(
            {
                "overall_score": 92,
                "overall_justification": "All behavior is covered",
                "findings": [],
            }
        ),
        encoding="utf-8",
    )
    gate.state_file.write_text(
        json.dumps(
            {
                **state,
                "evidence_file": str(evidence),
                "review_file": str(review),
                "branch": gate.branch,
                "models_used": [
                    "coordinator",
                    "implementer",
                    "reviewer",
                ],
                "criteria": list(gate.criterion_ids),
            }
        ),
        encoding="utf-8",
    )

    summary = gate.summary()

    assert summary.text.startswith("Task: T057")
    assert "Tests: RED: pass; GREEN: pass" in summary.text
    assert "Review: score=92" in summary.text


@pytest.mark.criterion("AC-97")
def test_cli_accept_executes_persisted_gate_transaction(
    git_repo: Path,
    tmp_path: Path,
) -> None:
    gate = prepare_gate(git_repo, tmp_path)
    state_home = tmp_path / "state"
    registry = state_home / "registry.json"
    project = add_project(
        registry,
        git_repo,
        "app",
        git(git_repo, "rev-list", "--max-parents=0", "HEAD"),
        None,
    )
    (git_repo / ".gatekeep" / "config.yaml").write_text(
        "target:\n"
        "  contracts:\n"
        "    prd: PRD.md\n"
        "    spec: SPEC.md\n"
        "    todo: TODO.md\n"
        "    memory: MEMORY.md\n",
        encoding="utf-8",
    )
    cli_state = state_home / "projects" / project.project_id / "state.json"
    cli_state.parent.mkdir(parents=True)
    cli_state.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "state": "GATE",
                "task_id": "T057",
                "criteria": ["AC-97"],
                "round": 1,
                "branch": gate.branch,
                "worktree": str(git_repo),
                "memory_entry": (
                    "\n## T057 — 2026-12-18 — Accepted\n"
                    "- Done: Gate CLI transaction (AC-97)\n"
                    "- Decisions: none\n"
                ),
                "commit_message": "T057: accept CLI gate\n\nAC-97",
            }
        ),
        encoding="utf-8",
    )
    gate.state_file = cli_state

    cli.main(
        [
            "--gatekeep-home",
            str(state_home),
            "accept",
            "app",
        ]
    )

    assert git(git_repo, "branch", "--show-current") == "main"
    assert json.loads(cli_state.read_text())["state"] == "ACCEPTED"
    assert "- [x] T057" in (git_repo / "TODO.md").read_text()
