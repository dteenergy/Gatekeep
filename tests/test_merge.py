from pathlib import Path
import subprocess

import pytest

from gatekeep.merge import MergeError, perform_fast_forward_merge


def git(repo: Path, *arguments: str) -> str:
    """Run Git and return stdout."""
    return subprocess.run(
        ["git", "-C", str(repo), *arguments],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


@pytest.mark.criterion("AC-55")
def test_fast_forward_merge_updates_base_branch(git_repo: Path) -> None:
    base_head = git(git_repo, "rev-parse", "main")
    task_branch = "feature/Phase3-T025-FastForwardMerge"
    git(git_repo, "switch", "-c", task_branch)
    (git_repo / "feature.py").write_text("VALUE = 1\n", encoding="utf-8")
    git(git_repo, "add", "feature.py")
    git(git_repo, "commit", "-qm", "add feature")
    task_head = git(git_repo, "rev-parse", "HEAD")

    result = perform_fast_forward_merge(
        git_repo,
        base_branch="main",
        task_branch=task_branch,
    )

    assert result.base_branch == "main"
    assert result.fast_forward_only is True
    assert result.pushed is False
    assert git(git_repo, "rev-parse", "main") == task_head
    assert task_head != base_head
    assert (git_repo / "feature.py").is_file()


@pytest.mark.criterion("AC-55")
def test_divergent_branch_is_not_merged(git_repo: Path) -> None:
    task_branch = "feature/Phase3-T025-Divergent"
    git(git_repo, "switch", "-c", task_branch)
    (git_repo / "feature.py").write_text("FEATURE = True\n", encoding="utf-8")
    git(git_repo, "add", "feature.py")
    git(git_repo, "commit", "-qm", "feature work")
    task_head = git(git_repo, "rev-parse", "HEAD")
    git(git_repo, "switch", "main")
    (git_repo / "main.py").write_text("MAIN = True\n", encoding="utf-8")
    git(git_repo, "add", "main.py")
    git(git_repo, "commit", "-qm", "main work")
    base_head = git(git_repo, "rev-parse", "main")

    with pytest.raises(MergeError, match="fast-forward"):
        perform_fast_forward_merge(git_repo, "main", task_branch)

    assert git(git_repo, "rev-parse", "main") == base_head
    assert git(git_repo, "rev-parse", task_branch) == task_head


@pytest.mark.criterion("AC-55")
def test_dirty_base_branch_refuses_merge(git_repo: Path) -> None:
    task_branch = "feature/Phase3-T025-DirtyBase"
    git(git_repo, "switch", "-c", task_branch)
    (git_repo / "feature.py").write_text("FEATURE = True\n", encoding="utf-8")
    git(git_repo, "add", "feature.py")
    git(git_repo, "commit", "-qm", "feature work")
    git(git_repo, "switch", "main")
    (git_repo / "README.md").write_text("dirty\n", encoding="utf-8")

    with pytest.raises(MergeError, match="working tree"):
        perform_fast_forward_merge(git_repo, "main", task_branch)

    assert "dirty" in (git_repo / "README.md").read_text(encoding="utf-8")


@pytest.mark.criterion("AC-56")
def test_fast_forward_merge_never_updates_remote(
    git_repo: Path,
    tmp_path: Path,
) -> None:
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--bare", "-q", str(remote)], check=True)
    git(git_repo, "remote", "add", "origin", str(remote))
    git(git_repo, "push", "-q", "-u", "origin", "main")
    remote_before = subprocess.run(
        ["git", "--git-dir", str(remote), "rev-parse", "refs/heads/main"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    task_branch = "feature/Phase3-T025-NoPush"
    git(git_repo, "switch", "-c", task_branch)
    (git_repo / "feature.py").write_text("FEATURE = True\n", encoding="utf-8")
    git(git_repo, "add", "feature.py")
    git(git_repo, "commit", "-qm", "feature work")

    perform_fast_forward_merge(git_repo, "main", task_branch)

    assert git(git_repo, "rev-parse", "main") != remote_before
    remote_after = subprocess.run(
        ["git", "--git-dir", str(remote), "rev-parse", "refs/heads/main"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    assert remote_after == remote_before
