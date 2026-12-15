"""Task branch and worktree operations for Gatekeep."""

from pathlib import Path


class BranchError(Exception):
    """Raised when a task branch or worktree operation is invalid."""


class TaskGitOps:
    """Validate task branches and resolve task worktrees."""

    def __init__(
        self,
        branch_pattern: str,
        phase: str,
        task_id: str,
        base_branch: str,
        project_id: str | None = None,
        gatekeep_home: Path | None = None,
    ) -> None:
        """Initialize task branch and worktree settings."""
        self.branch_pattern = branch_pattern
        self.phase = phase
        self.task_id = task_id
        self.base_branch = base_branch
        self.project_id = project_id
        self.gatekeep_home = gatekeep_home
        self.invalid_name_count = 0

    def validate_branch(
        self,
        name: str,
        branch_exists: bool,
        base_clean: bool,
    ) -> bool:
        """Validate a proposed task branch against all Gatekeep rules."""
        import re

        if not re.fullmatch(self.branch_pattern, name):
            raise BranchError(
                f"branch name does not match convention: {name}"
            )
        if self.phase not in name:
            raise BranchError(
                f"branch name does not contain phase {self.phase}: {name}"
            )
        if self.task_id not in name:
            raise BranchError(
                f"branch name does not contain task {self.task_id}: {name}"
            )
        if branch_exists:
            raise BranchError(f"branch already exists: {name}")
        if not base_clean:
            raise BranchError(
                f"base branch {self.base_branch} is not clean"
            )
        return True

    def record_invalid_name(self, name: str) -> None:
        """Record an invalid Coordinator-proposed branch name."""
        del name
        self.invalid_name_count += 1

    def fallback_branch_name(self) -> str:
        """Return the TODO-derived branch name after two invalid names."""
        if self.invalid_name_count < 2:
            raise BranchError(
                "fallback branch name requires two invalid names"
            )
        return f"feature/{self.phase}-{self.task_id}-task"

    def worktree_path(self) -> Path:
        """Return the task worktree path under GATEKEEP_HOME."""
        if self.project_id is None:
            raise BranchError("project_id is required for worktree path")
        if self.gatekeep_home is None:
            raise BranchError("gatekeep_home is required for worktree path")
        return (
            Path(self.gatekeep_home)
            / "projects"
            / self.project_id
            / "worktrees"
            / self.task_id
        )
