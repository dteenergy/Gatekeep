import json
from pathlib import Path
import subprocess

import pytest

from gatekeep.rebaseline_orchestration import (
    RebaselineOrchestrator,
    RebaselineOrchestrationError,
)


def git(repo: Path, *arguments: str) -> str:
    """Run Git and return stdout."""
    return subprocess.run(
        ["git", "-C", str(repo), *arguments],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def prepare_contracts(git_repo: Path) -> None:
    """Create baseline contract files."""
    (git_repo / "PRD.md").write_text("# PRD\n", encoding="utf-8")
    (git_repo / "SPEC.md").write_text(
        "## AC-1\n\nOld behavior\n",
        encoding="utf-8",
    )
    (git_repo / "TODO.md").write_text(
        "- [ ] T059 Rebaseline — AC-1 — depends: none\n",
        encoding="utf-8",
    )
    git(git_repo, "add", ".")
    git(git_repo, "commit", "-qm", "baseline contracts")


@pytest.mark.criterion("AC-59")
@pytest.mark.criterion("AC-60")
@pytest.mark.criterion("AC-61")
@pytest.mark.criterion("AC-62")
@pytest.mark.criterion("AC-63")
@pytest.mark.criterion("AC-64")
def test_rebaseline_commits_diff_and_selectively_unfreezes(
    git_repo: Path,
    tmp_path: Path,
) -> None:
    prepare_contracts(git_repo)
    (git_repo / "SPEC.md").write_text(
        "## AC-1\n\nChanged behavior\n"
        "## AC-2\n\nAdded behavior\n",
        encoding="utf-8",
    )
    state = tmp_path / "state.json"
    state.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "state": "BLOCKED",
                "task_id": "T059",
            }
        ),
        encoding="utf-8",
    )
    audit = tmp_path / "audit"
    orchestrator = RebaselineOrchestrator(git_repo, state, audit)

    result = orchestrator.run(
        task_id="T059",
        human_author="Human Developer",
        recorded_hashes={"SPEC.md": "old", "TODO.md": "same"},
        current_hashes={"SPEC.md": "new", "TODO.md": "same"},
        old_criteria={"AC-1": "Old behavior"},
        new_criteria={
            "AC-1": "Changed behavior",
            "AC-2": "Added behavior",
        },
        old_todo="- [ ] T059 Rebaseline — AC-1\n",
        new_todo="- [ ] T059 Rebaseline — AC-1, AC-2\n",
        frozen_tests={
            "tests/test_old.py": {
                "criterion": "AC-1",
                "hash": "a",
            },
            "tests/test_keep.py": {
                "criterion": "AC-3",
                "hash": "b",
            },
        },
        accounted_criteria=("AC-1", "AC-2"),
        restart_stage="RED",
        earliest_required_stage="RED",
        current_task_ids=("T059",),
    )

    assert result.state == "RED"
    assert result.restart_stage == "RED"
    assert result.unfrozen == ("tests/test_old.py",)
    assert result.remaining_frozen == ("tests/test_keep.py",)
    assert result.superseded is False
    assert git(git_repo, "log", "-1", "--pretty=%an") == "Human Developer"
    assert git(git_repo, "log", "-1", "--pretty=%s") == (
        "contracts: human revision for T059"
    )
    diff = json.loads((audit / "contract_diff.json").read_text())
    assert diff["criteria"]["AC-1"]["status"] == "changed"
    assert diff["criteria"]["AC-2"]["status"] == "added"
    assert (audit / "impact.json").is_file()
    assert json.loads(state.read_text())["state"] == "RED"


@pytest.mark.criterion("AC-65")
def test_removed_current_task_becomes_superseded(
    git_repo: Path,
    tmp_path: Path,
) -> None:
    prepare_contracts(git_repo)
    state = tmp_path / "state.json"
    state.write_text(
        json.dumps({"schema_version": 1, "state": "BLOCKED"}),
        encoding="utf-8",
    )
    (git_repo / "SPEC.md").write_text(
        "## AC-1\n\nNew behavior\n",
        encoding="utf-8",
    )
    (git_repo / "TODO.md").write_text(
        "- [ ] T060 Replacement — AC-1 — depends: none\n",
        encoding="utf-8",
    )

    result = RebaselineOrchestrator(
        git_repo,
        state,
        tmp_path / "audit",
    ).run(
        task_id="T059",
        human_author="Human Developer",
        recorded_hashes={"SPEC.md": "old"},
        current_hashes={"SPEC.md": "new"},
        old_criteria={"AC-1": "Old behavior"},
        new_criteria={"AC-1": "New behavior"},
        old_todo="- [ ] T059 Rebaseline — AC-1\n",
        new_todo="- [ ] T060 Replacement — AC-1\n",
        frozen_tests={},
        accounted_criteria=("AC-1",),
        restart_stage="INSTRUCT",
        earliest_required_stage="INSTRUCT",
        current_task_ids=("T060",),
    )

    assert result.state == "SUPERSEDED"
    assert result.superseded is True
    assert git(git_repo, "log", "-1", "--pretty=%s").startswith(
        "contracts: human revision for T059"
    )


@pytest.mark.criterion("AC-62")
def test_unaccounted_contract_diff_is_refused(
    git_repo: Path,
    tmp_path: Path,
) -> None:
    prepare_contracts(git_repo)

    with pytest.raises(RebaselineOrchestrationError, match="accounted"):
        RebaselineOrchestrator(
            git_repo,
            tmp_path / "state.json",
            tmp_path / "audit",
        ).run(
            task_id="T059",
            human_author="Human Developer",
            recorded_hashes={"SPEC.md": "old"},
            current_hashes={"SPEC.md": "new"},
            old_criteria={"AC-1": "Old behavior"},
            new_criteria={
                "AC-1": "New behavior",
                "AC-2": "Added behavior",
            },
            old_todo="- [ ] T059 Rebaseline — AC-1\n",
            new_todo="- [ ] T059 Rebaseline — AC-1, AC-2\n",
            frozen_tests={},
            accounted_criteria=("AC-1",),
            restart_stage="RED",
            earliest_required_stage="RED",
            current_task_ids=("T059",),
        )


@pytest.mark.criterion("AC-16")
def test_deferred_proposal_remains_open(
    git_repo: Path,
    tmp_path: Path,
) -> None:
    proposal = tmp_path / "P-001.md"
    proposal.write_text(
        "# Contract Proposal P-001\n\n"
        "status: open\n"
        "file: SPEC.md\n"
        "reason: Clarify\n"
        "criterion_ids: AC-1\n\n"
        "```diff\n@@\n-old\n+new\n```\n",
        encoding="utf-8",
    )
    orchestrator = RebaselineOrchestrator(
        git_repo,
        tmp_path / "state.json",
        tmp_path / "audit",
    )

    status = orchestrator.decide_proposal(proposal, "defer")

    assert status == "open"
    assert "status: open" in proposal.read_text()
