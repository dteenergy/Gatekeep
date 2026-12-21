import json
from pathlib import Path
import subprocess

import pytest

from gatekeep.blocked_workflow import (
    BlockedWorkflow,
    BlockedWorkflowError,
)


def git(repo: Path, *arguments: str) -> str:
    """Run Git and return stdout."""
    return subprocess.run(
        ["git", "-C", str(repo), *arguments],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def service(
    git_repo: Path,
    tmp_path: Path,
    state: dict[str, object],
) -> tuple[BlockedWorkflow, Path, Path]:
    """Build one blocked-workflow service."""
    state_file = tmp_path / "state.json"
    journal = tmp_path / "events.jsonl"
    state_file.write_text(
        json.dumps({"schema_version": 1, **state}),
        encoding="utf-8",
    )
    return (
        BlockedWorkflow(git_repo, state_file, journal),
        state_file,
        journal,
    )


@pytest.mark.criterion("AC-102")
def test_spec_question_persists_blocked_deliverable(
    git_repo: Path,
    tmp_path: Path,
) -> None:
    workflow, state, _ = service(
        git_repo,
        tmp_path,
        {"state": "REVIEW_VALIDATE", "task_id": "T063"},
    )

    result = workflow.handle_tool(
        "Reviewer",
        "raise_spec_question",
        {
            "criterion_ids": ["AC-102"],
            "question": "Which state owns the rework route?",
            "evidence": "The route is unspecified",
            "proposals": ["P-001"],
        },
    )

    persisted = json.loads(state.read_text())
    assert result.state == "BLOCKED"
    assert persisted["state"] == "BLOCKED"
    assert persisted["blocked_deliverable"]["question"].startswith("Which")


@pytest.mark.criterion("AC-102")
@pytest.mark.criterion("AC-33")
def test_upheld_objection_releases_one_frozen_test(
    git_repo: Path,
    tmp_path: Path,
) -> None:
    workflow, state, _ = service(
        git_repo,
        tmp_path,
        {
            "state": "GREEN",
            "freeze_hashes": {
                "tests/test_old.py": "a" * 64,
                "tests/test_keep.py": "b" * 64,
            },
            "criterion_tests": {
                "AC-102": ["tests/test_old.py"],
            },
            "spec_supported": True,
        },
    )

    result = workflow.handle_tool(
        "Implementer",
        "object_to_test",
        {
            "test_id": "tests/test_old.py",
            "criterion_id": "AC-102",
            "reason": "SPEC requires different behavior",
        },
    )

    persisted = json.loads(state.read_text())
    assert result.state == "RED"
    assert result.action == "red_retry"
    assert result.released_tests == ("tests/test_old.py",)
    assert "tests/test_old.py" not in persisted["freeze_hashes"]
    assert "tests/test_keep.py" in persisted["freeze_hashes"]


@pytest.mark.criterion("AC-102")
def test_blocked_resume_changed_contracts_runs_rebaseline(
    git_repo: Path,
    tmp_path: Path,
) -> None:
    (git_repo / "SPEC.md").write_text(
        "## AC-102\n\nNew behavior\n",
        encoding="utf-8",
    )
    (git_repo / "TODO.md").write_text(
        "- [ ] T063 Workflow — AC-102\n",
        encoding="utf-8",
    )
    workflow, state, _ = service(
        git_repo,
        tmp_path,
        {
            "state": "BLOCKED",
            "task_id": "T063",
            "recorded_contract_hashes": {"SPEC.md": "old"},
            "current_contract_hashes": {"SPEC.md": "new"},
            "old_criteria": {"AC-102": "Old behavior"},
            "new_criteria": {"AC-102": "New behavior"},
            "old_todo": "- [ ] T063 Workflow — AC-102\n",
            "new_todo": "- [ ] T063 Workflow — AC-102\n",
            "frozen_tests": {},
            "earliest_required_stage": "RED",
            "current_task_ids": ["T063"],
        },
    )

    result = workflow.resume("Apply human contract revision")

    persisted = json.loads(state.read_text())
    assert result.state == "RED"
    assert persisted["rebaseline"] is True
    assert persisted["contract_commit"]
    assert git(git_repo, "log", "-1", "--pretty=%s").startswith(
        "contracts: human revision for T063"
    )


@pytest.mark.criterion("AC-102")
def test_apply_proposal_uses_separate_human_contract_commit(
    git_repo: Path,
    tmp_path: Path,
) -> None:
    proposal = tmp_path / "P-001.md"
    proposal.write_text(
        "# Contract Proposal P-001\n\n"
        "status: open\n"
        "file: SPEC.md\n"
        "reason: Clarify\n"
        "criterion_ids: AC-102\n\n"
        "```diff\n@@\n-old\n+new\n```\n",
        encoding="utf-8",
    )
    (git_repo / "SPEC.md").write_text("old\n", encoding="utf-8")
    git(git_repo, "add", ".")
    git(git_repo, "commit", "-qm", "baseline")
    workflow, state, _ = service(
        git_repo,
        tmp_path,
        {"state": "GATE", "task_id": "T063"},
    )

    result = workflow.apply_proposal(proposal, "Human Developer")

    assert result.state == "BLOCKED"
    assert result.action == "rebaseline"
    assert (git_repo / "SPEC.md").read_text() == "new\n"
    assert git(git_repo, "log", "-1", "--pretty=%an") == "Human Developer"
    assert "status: applied" in proposal.read_text()


@pytest.mark.criterion("AC-102")
def test_silent_spec_objection_enters_blocked(
    git_repo: Path,
    tmp_path: Path,
) -> None:
    workflow, state, _ = service(
        git_repo,
        tmp_path,
        {
            "state": "GREEN",
            "freeze_hashes": {"tests/test_old.py": "a" * 64},
            "criterion_tests": {"AC-102": ["tests/test_old.py"]},
            "spec_supported": False,
        },
    )

    result = workflow.handle_tool(
        "Implementer",
        "object_to_test",
        {
            "test_id": "tests/test_old.py",
            "criterion_id": "AC-102",
            "reason": "SPEC is silent",
        },
    )

    assert result.state == "BLOCKED"
    assert json.loads(state.read_text())["state"] == "BLOCKED"
