from pathlib import Path
import subprocess

import pytest

from gatekeep.overrides import (
    OverrideError,
    apply_override,
    archive_restart_branch,
)


def git(repo: Path, *arguments: str) -> str:
    """Run Git and return stdout."""
    return subprocess.run(
        ["git", "-C", str(repo), *arguments],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


@pytest.mark.criterion("AC-72")
@pytest.mark.parametrize("command", ["resume", "rewind", "restart", "abandon"])
def test_every_override_requires_note(command: str) -> None:
    with pytest.raises(OverrideError, match="note"):
        apply_override(command=command, note="")


@pytest.mark.criterion("AC-72")
def test_resume_override_requires_matching_persisted_prerequisites() -> None:
    with pytest.raises(OverrideError, match="checkpoint"):
        apply_override(
            command="resume",
            note="Resume from known checkpoint",
            checkpoint_exists=False,
            contract_hashes_match=True,
        )
    with pytest.raises(OverrideError, match="contract"):
        apply_override(
            command="resume",
            note="Resume after contract review",
            checkpoint_exists=True,
            contract_hashes_match=False,
        )
    with pytest.raises(OverrideError, match="RED"):
        apply_override(
            command="resume",
            note="Return to GREEN",
            checkpoint="GREEN",
            red_verified=False,
        )


@pytest.mark.criterion("AC-72")
def test_rewind_and_restart_require_identifying_history() -> None:
    with pytest.raises(OverrideError, match="round"):
        apply_override(command="rewind", note="Earlier round")
    with pytest.raises(OverrideError, match="branch"):
        apply_override(command="restart", note="Clean restart")


@pytest.mark.criterion("AC-73")
def test_restart_archives_branch_without_deleting_history(
    git_repo: Path,
) -> None:
    branch = "feature/Phase4-T031-OverrideCommands"
    archive_tag = "gatekeep/archive/T031/1"
    git(git_repo, "switch", "-c", branch)
    (git_repo / "attempt.txt").write_text("first attempt\n", encoding="utf-8")
    git(git_repo, "add", "attempt.txt")
    git(git_repo, "commit", "-qm", "first attempt")
    branch_head = git(git_repo, "rev-parse", branch)

    archive_restart_branch(git_repo, branch, archive_tag)

    assert git(git_repo, "rev-parse", branch) == branch_head
    assert git(git_repo, "rev-parse", archive_tag) == branch_head
    assert git(git_repo, "rev-parse", f"refs/heads/{branch}") == branch_head


@pytest.mark.criterion("AC-73")
def test_restart_refuses_to_overwrite_existing_archive(
    git_repo: Path,
) -> None:
    branch = "feature/Phase4-T031-ExistingArchive"
    archive_tag = "gatekeep/archive/T031/existing"
    git(git_repo, "switch", "-c", branch)
    git(git_repo, "tag", archive_tag)

    with pytest.raises(OverrideError, match="already exists"):
        archive_restart_branch(git_repo, branch, archive_tag)

    assert git(git_repo, "rev-parse", archive_tag) == git(
        git_repo,
        "rev-parse",
        branch,
    )
