"""Fast-forward merge policy for Gatekeep."""

from dataclasses import dataclass
from pathlib import Path
import subprocess


class MergeError(Exception):
    """Raised when a merge cannot proceed."""


@dataclass(frozen=True)
class MergeResult:
    """Result of a fast-forward merge decision."""

    base_branch: str
    task_branch: str
    fast_forward_only: bool
    pushed: bool


def _git(repo: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    """Run one Git command in a target repository."""
    try:
        return subprocess.run(
            ["git", "-C", str(repo), *arguments],
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError) as error:
        detail = (
            error.stderr.strip()
            if isinstance(error, subprocess.CalledProcessError)
            else str(error)
        )
        raise MergeError(f"git merge failed: {detail}") from error


def perform_fast_forward_merge(
    repo: Path,
    base_branch: str,
    task_branch: str,
) -> MergeResult:
    """Fast-forward a base branch to a task branch without pushing."""
    repository = Path(repo)
    if not repository.is_dir():
        raise MergeError(f"repository does not exist: {repository}")

    status = _git(repository, "status", "--porcelain").stdout
    if status.strip():
        raise MergeError("merge refused: working tree is not clean")

    _git(repository, "checkout", base_branch)
    ancestry = subprocess.run(
        ["git", "-C", str(repository), "merge-base", "--is-ancestor",
         base_branch, task_branch],
        check=False,
        capture_output=True,
        text=True,
    )
    if ancestry.returncode == 1:
        raise MergeError(
            f"merge is not fast-forward into {base_branch}; "
            f"task branch {task_branch} remains unmerged"
        )
    if ancestry.returncode != 0:
        raise MergeError(
            f"cannot verify merge ancestry: {ancestry.stderr.strip()}"
        )

    try:
        _git(repository, "merge", "--ff-only", task_branch)
    except MergeError as error:
        raise MergeError(
            f"merge conflict prevented fast-forward into {base_branch}: {error}"
        ) from error
    return MergeResult(
        base_branch=base_branch,
        task_branch=task_branch,
        fast_forward_only=True,
        pushed=False,
    )


def merge_fast_forward(
    base_branch: str,
    task_branch: str,
    fast_forward_possible: bool,
    conflict: bool,
    push_requested: bool = False,
) -> MergeResult:
    """Perform the Gatekeep fast-forward-only merge decision."""
    del push_requested
    if conflict:
        raise MergeError(
            f"merge conflict prevented fast-forward into {base_branch}"
        )
    if not fast_forward_possible:
        raise MergeError(
            f"merge is not fast-forward into {base_branch}; "
            f"task branch {task_branch} remains at BLOCKED"
        )
    return MergeResult(
        base_branch=base_branch,
        task_branch=task_branch,
        fast_forward_only=True,
        pushed=False,
    )
