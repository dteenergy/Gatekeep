"""Repository locks and interruption handling."""

from dataclasses import dataclass
from typing import Callable

from gatekeep.engine import TaskState


class LockError(Exception):
    """Raised when a repository lock or active-run limit prevents execution."""


@dataclass(frozen=True)
class RepoLock:
    """One repository run lock."""

    pid: int
    host: str
    start_time: str


@dataclass(frozen=True)
class LockAcquireResult:
    """Result of acquiring or reclaiming a repository lock."""

    acquired: bool
    state: TaskState


@dataclass(frozen=True)
class ActiveRunCapacity:
    """Result of checking active-run capacity."""

    allowed: bool
    active_runs: tuple[str, ...]


def acquire_repo_lock(
    existing_lock: RepoLock | None,
    current_host: str,
    pid_alive: Callable[[int], bool],
) -> LockAcquireResult:
    """Acquire a live lock or reclaim a stale same-host lock."""
    if existing_lock is None:
        return LockAcquireResult(acquired=True, state=TaskState.SELECT)

    if existing_lock.host == current_host and not pid_alive(existing_lock.pid):
        return LockAcquireResult(acquired=True, state=TaskState.INTERRUPTED)

    raise LockError(
        f"repository lock is held on {existing_lock.host} by pid "
        f"{existing_lock.pid}"
    )


class SigintHandler:
    """Track first and second SIGINT behavior."""

    def __init__(self) -> None:
        """Initialize SIGINT count."""
        self.sigint_count = 0

    def handle(self) -> str:
        """Handle the next SIGINT."""
        self.sigint_count += 1
        if self.sigint_count == 1:
            return "INTERRUPTED"
        return "EXIT_IMMEDIATELY"

    def interrupt(
        self,
        current_step: str,
        lock_held: bool,
    ) -> dict[str, object]:
        """Record first-SIGINT interruption and lock release."""
        return {
            "state": "INTERRUPTED",
            "current_step": current_step,
            "lock_released": bool(lock_held),
        }


def check_active_run_limit(
    active_runs: tuple[str, ...],
    max_active_runs: int,
) -> None:
    """Reject a run when the configured active-run limit is reached."""
    if len(active_runs) >= max_active_runs:
        raise LockError(
            f"active run limit reached; active runs: {', '.join(active_runs)}"
        )


def check_active_run_capacity(
    active_runs: tuple[str, ...],
    max_active_runs: int,
) -> ActiveRunCapacity:
    """Check whether a new run can start and preserve the live-run list."""
    normalized = tuple(active_runs)
    if len(normalized) >= max_active_runs:
        raise LockError(
            f"active run limit reached; active runs: "
            f"{', '.join(normalized)}"
        )
    return ActiveRunCapacity(
        allowed=True,
        active_runs=normalized,
    )
