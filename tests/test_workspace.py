from pathlib import Path
import subprocess

import pytest

from gatekeep.engine import TaskState
from gatekeep.workspace import TaskWorkspace, WorkspaceError


BRANCH_PATTERN = r"^feature/Phase\d+-T\d{3}-[A-Za-z0-9-]{1,40}$"


def git(repo: Path, *arguments: str) -> str:
    """Run Git and return stdout."""
    return subprocess.run(
        ["git", "-C", str(repo), *arguments],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


@pytest.mark.criterion("AC-92")
@pytest.mark.criterion("AC-46")
@pytest.mark.criterion("AC-48")
def test_prepare_creates_task_branch_and_gatekeep_home_worktree(
    git_repo: Path,
    tmp_path: Path,
) -> None:
    workspace = TaskWorkspace(
        repo_root=git_repo,
        project_id="gk-12345678",
        task_id="T053",
        phase="Phase8",
        branch_pattern=BRANCH_PATTERN,
        base_branch="main",
        gatekeep_home=tmp_path / "state",
        host="test-host",
    )

    prepared = workspace.prepare("feature/Phase8-T053-GitOrchestration")

    assert prepared.worktree == (
        tmp_path
        / "state"
        / "projects"
        / "gk-12345678"
        / "worktrees"
        / "T053"
    )
    assert prepared.worktree.is_dir()
    assert git(prepared.worktree, "branch", "--show-current") == (
        "feature/Phase8-T053-GitOrchestration"
    )
    assert git(
        git_repo,
        "show-ref",
        "--verify",
        f"refs/heads/{prepared.task_branch}",
    )
    assert (git_repo / ".git" / "gatekeep.lock").is_file()

    workspace.close()
    assert not (git_repo / ".git" / "gatekeep.lock").exists()


@pytest.mark.criterion("AC-46")
def test_prepare_refuses_dirty_base_branch(
    git_repo: Path,
    tmp_path: Path,
) -> None:
    (git_repo / "dirty.txt").write_text("dirty\n", encoding="utf-8")
    workspace = TaskWorkspace(
        git_repo,
        "gk-12345678",
        "T053",
        "Phase8",
        BRANCH_PATTERN,
        "main",
        tmp_path / "state",
        "test-host",
    )

    with pytest.raises(WorkspaceError, match="clean"):
        workspace.prepare("feature/Phase8-T053-DirtyBase")

    assert not (
        tmp_path / "state" / "projects" / "gk-12345678" / "worktrees" / "T053"
    ).exists()
    assert not (git_repo / ".git" / "gatekeep.lock").exists()


@pytest.mark.criterion("AC-67")
def test_checkpoint_ref_points_at_worktree_without_branch_history(
    git_repo: Path,
    tmp_path: Path,
) -> None:
    workspace = TaskWorkspace(
        git_repo,
        "gk-12345678",
        "T053",
        "Phase8",
        BRANCH_PATTERN,
        "main",
        tmp_path / "state",
        "test-host",
    )
    prepared = workspace.prepare("feature/Phase8-T053-Checkpoint")
    (prepared.worktree / "checkpoint.txt").write_text(
        "checkpoint\n",
        encoding="utf-8",
    )
    git(prepared.worktree, "add", "checkpoint.txt")
    git(prepared.worktree, "commit", "-qm", "checkpoint content")
    commit = git(prepared.worktree, "rev-parse", "HEAD")

    ref = workspace.checkpoint("INSTRUCT")

    assert git(git_repo, "rev-parse", ref) == commit
    assert ref not in git(git_repo, "log", "--format=%D", "main")
    assert not git(git_repo, "branch", "--contains", commit).startswith(
        "refs/gatekeep"
    )
    workspace.close()


@pytest.mark.criterion("AC-92")
def test_branch_state_handler_prepares_and_returns_branch_action(
    git_repo: Path,
    tmp_path: Path,
) -> None:
    workspace = TaskWorkspace(
        git_repo,
        "gk-12345678",
        "T053",
        "Phase8",
        BRANCH_PATTERN,
        "main",
        tmp_path / "state",
        "test-host",
    )
    action = workspace.handler(TaskState.BRANCH)

    assert action == "branch"
    assert git(git_repo, "branch", "--show-current") == "main"
    assert git(
        workspace.gitops.worktree_path(),
        "branch",
        "--show-current",
    ) == "feature/Phase8-T053-task"
    workspace.close()


@pytest.mark.criterion("AC-91")
def test_workspace_lock_is_retained_while_worktree_is_open(
    git_repo: Path,
    tmp_path: Path,
) -> None:
    workspace = TaskWorkspace(
        git_repo,
        "gk-12345678",
        "T053",
        "Phase8",
        BRANCH_PATTERN,
        "main",
        tmp_path / "state",
        "test-host",
    )
    workspace.prepare("feature/Phase8-T053-LockLifetime")

    with pytest.raises(WorkspaceError, match="lock"):
        competitor = TaskWorkspace(
            git_repo,
            "gk-12345678",
            "T053",
            "Phase8",
            BRANCH_PATTERN,
            "main",
            tmp_path / "state",
            "test-host",
        )
        competitor.prepare("feature/Phase8-T053-Competing")

    workspace.close()
