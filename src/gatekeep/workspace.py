"""Production Git workspace for one orchestrated task."""

from dataclasses import dataclass
from pathlib import Path
import subprocess

from gatekeep.checkpoints import (
    CheckpointError,
    CheckpointRef,
    create_checkpoint_record,
)
from gatekeep.engine import TaskState
from gatekeep.gitops import BranchError, TaskGitOps
from gatekeep.locks import LockError, RepoLockHandle, acquire_lock_file


class WorkspaceError(Exception):
    """Raised when a task Git workspace cannot be prepared safely."""


@dataclass(frozen=True)
class WorkspaceResult:
    """Prepared task workspace and branch metadata."""

    repo_root: Path
    worktree: Path
    task_branch: str
    base_head: str


class TaskWorkspace:
    """Own the lock, worktree, branch, and checkpoint refs for one task."""

    def __init__(
        self,
        repo_root: Path,
        project_id: str,
        task_id: str,
        phase: str,
        branch_pattern: str,
        base_branch: str,
        gatekeep_home: Path,
        host: str,
        round_number: int = 1,
    ) -> None:
        """Initialize task workspace settings."""
        self.repo_root = Path(repo_root)
        self.project_id = project_id
        self.task_id = task_id
        self.phase = phase
        self.branch_pattern = branch_pattern
        self.base_branch = base_branch
        self.gatekeep_home = Path(gatekeep_home)
        self.host = host
        self.round_number = round_number
        self.gitops = TaskGitOps(
            branch_pattern=branch_pattern,
            phase=phase,
            task_id=task_id,
            base_branch=base_branch,
            project_id=project_id,
            gatekeep_home=gatekeep_home,
        )
        self._lock: RepoLockHandle | None = None
        self._prepared: WorkspaceResult | None = None

    def prepare(self, branch_name: str) -> WorkspaceResult:
        """Create and validate the task branch worktree."""
        if self._prepared is not None:
            return self._prepared
        try:
            self._lock = acquire_lock_file(
                self.repo_root,
                self.host,
            )
        except LockError as error:
            raise WorkspaceError(
                f"cannot acquire repository lock: {error}"
            ) from error

        try:
            current_branch = self._git(
                self.repo_root,
                "branch",
                "--show-current",
            )
            if current_branch != self.base_branch:
                raise WorkspaceError(
                    f"base repository must be on {self.base_branch}, "
                    f"currently on {current_branch}"
                )
            if self._git(self.repo_root, "status", "--porcelain"):
                raise WorkspaceError(
                    f"base branch {self.base_branch} is not clean"
                )
            branch_exists = bool(
                self._git(
                    self.repo_root,
                    "branch",
                    "--list",
                    branch_name,
                )
            )
            try:
                self.gitops.validate_branch(
                    branch_name,
                    branch_exists,
                    base_clean=True,
                )
            except BranchError as error:
                raise WorkspaceError(str(error)) from error

            worktree = self.gitops.worktree_path()
            if worktree.exists():
                raise WorkspaceError(f"task worktree already exists: {worktree}")
            worktree.parent.mkdir(parents=True, exist_ok=True)
            self._git(
                self.repo_root,
                "worktree",
                "add",
                "-b",
                branch_name,
                str(worktree),
                self.base_branch,
            )
            base_head = self._git(
                self.repo_root,
                "rev-parse",
                self.base_branch,
            )
            self._prepared = WorkspaceResult(
                repo_root=self.repo_root,
                worktree=worktree,
                task_branch=branch_name,
                base_head=base_head,
            )
            return self._prepared
        except BaseException:
            self.close()
            raise

    def checkpoint(self, stage: str) -> str:
        """Create one Gatekeep checkpoint ref for the current worktree."""
        if self._prepared is None:
            raise WorkspaceError("task workspace is not prepared")
        checkpoint = CheckpointRef(
            task_id=self.task_id,
            round_number=self.round_number,
            stage=stage,
        )
        commit_id = self._git(
            self._prepared.worktree,
            "rev-parse",
            "HEAD",
        )
        try:
            record = create_checkpoint_record(
                checkpoint,
                commit_id,
                push=False,
            )
        except CheckpointError as error:
            raise WorkspaceError(str(error)) from error
        self._git(
            self.repo_root,
            "update-ref",
            str(record["ref"]),
            commit_id,
        )
        return str(record["ref"])

    def close(self) -> None:
        """Release the workspace lock without deleting history."""
        if self._lock is not None:
            self._lock.release()
            self._lock = None

    @property
    def worktree_path(self) -> Path | None:
        """Return the prepared task worktree, if one exists."""
        if self._prepared is None:
            return None
        return self._prepared.worktree

    def handler(self, state: TaskState) -> str:
        """Execute the BRANCH orchestrator state."""
        if state != TaskState.BRANCH:
            raise WorkspaceError(
                f"workspace handler does not support state {state.value}"
            )
        self.prepare(self.gitops.fallback_branch_name()
                     if self.gitops.invalid_name_count >= 2
                     else f"feature/{self.phase}-{self.task_id}-task")
        return "branch"

    def __enter__(self) -> "TaskWorkspace":
        """Enter a workspace context."""
        return self

    def __exit__(
        self,
        exc_type: object,
        exc_value: object,
        traceback: object,
    ) -> None:
        """Release owned workspace resources."""
        self.close()

    @staticmethod
    def _git(repo: Path, *arguments: str) -> str:
        """Run one Git command and convert failures to workspace errors."""
        try:
            completed = subprocess.run(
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
            raise WorkspaceError(f"git workspace operation failed: {detail}") from error
        return completed.stdout.strip()
