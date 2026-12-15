"""Fast-forward merge policy for Gatekeep."""

from dataclasses import dataclass


class MergeError(Exception):
    """Raised when a merge cannot proceed."""


@dataclass(frozen=True)
class MergeResult:
    """Result of a fast-forward merge decision."""

    base_branch: str
    task_branch: str
    fast_forward_only: bool
    pushed: bool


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
