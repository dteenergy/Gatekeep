from pathlib import Path

import pytest

from gatekeep.gitops import BranchError, TaskGitOps


BRANCH_PATTERN = r"^feature/Phase\d+-T\d{3}-[A-Za-z0-9-]{1,40}$"


@pytest.mark.criterion("AC-46")
def test_valid_branch_name_is_accepted() -> None:
    gitops = TaskGitOps(
        branch_pattern=BRANCH_PATTERN,
        phase="Phase1",
        task_id="T022",
        base_branch="main",
    )

    assert gitops.validate_branch(
        "feature/Phase1-T022-TaskBranches",
        branch_exists=False,
        base_clean=True,
    )


@pytest.mark.criterion("AC-46")
@pytest.mark.parametrize(
    ("name", "branch_exists", "base_clean"),
    [
        ("wrong/branch", False, True),
        ("feature/Phase1-T022-TaskBranches", True, True),
        ("feature/Phase1-T022-TaskBranches", False, False),
        ("feature/Phase2-T022-TaskBranches", False, True),
    ],
)
def test_invalid_branch_name_exists_or_dirty_base_is_rejected(
    name: str,
    branch_exists: bool,
    base_clean: bool,
) -> None:
    gitops = TaskGitOps(
        branch_pattern=BRANCH_PATTERN,
        phase="Phase1",
        task_id="T022",
        base_branch="main",
    )

    with pytest.raises(BranchError):
        gitops.validate_branch(name, branch_exists, base_clean)


@pytest.mark.criterion("AC-47")
def test_two_invalid_names_build_todo_fallback() -> None:
    gitops = TaskGitOps(
        branch_pattern=BRANCH_PATTERN,
        phase="Phase1",
        task_id="T022",
        base_branch="main",
    )

    gitops.record_invalid_name("bad-one")
    gitops.record_invalid_name("bad-two")

    assert gitops.fallback_branch_name() == "feature/Phase1-T022-task"


@pytest.mark.criterion("AC-48")
def test_task_worktree_uses_gatekeep_home_projects_layout(tmp_path: Path) -> None:
    gatekeep_home = tmp_path / "state"
    gitops = TaskGitOps(
        branch_pattern=BRANCH_PATTERN,
        phase="Phase1",
        task_id="T022",
        base_branch="main",
        project_id="gk-12345678",
        gatekeep_home=gatekeep_home,
    )

    worktree = gitops.worktree_path()

    assert worktree == (
        gatekeep_home
        / "projects"
        / "gk-12345678"
        / "worktrees"
        / "T022"
    )
