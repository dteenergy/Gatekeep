"""Repository locks and interruption handling."""

from dataclasses import dataclass
import fcntl
from datetime import datetime, timezone
import json
import os
from pathlib import Path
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


class RepoLockHandle:
    """Owned repository lock that is released deterministically."""

    def __init__(self, lock_path: Path, lock: RepoLock) -> None:
        """Initialize an owned lock handle."""
        self.lock_path = Path(lock_path)
        self.lock = lock
        self._released = False

    def release(self) -> None:
        """Release this process's repository lock."""
        if self._released:
            return
        try:
            current = _read_lock_file(self.lock_path)
        except LockError:
            current = None
        if current == self.lock:
            try:
                self.lock_path.unlink()
            except FileNotFoundError:
                pass
        self._released = True

    def __enter__(self) -> "RepoLockHandle":
        """Enter the lock context."""
        return self

    def __exit__(
        self,
        exc_type: object,
        exc_value: object,
        traceback: object,
    ) -> None:
        """Release the lock when leaving the context."""
        self.release()


def acquire_lock_file(
    repo_root: Path,
    current_host: str,
    pid: int | None = None,
    pid_alive: Callable[[int], bool] | None = None,
) -> RepoLockHandle:
    """Atomically acquire the repository lock file."""
    repo = Path(repo_root)
    lock_path = repo / ".git" / "gatekeep.lock"
    if not (repo / ".git").is_dir():
        raise LockError(f"repository is missing a .git directory: {repo}")
    owner_pid = os.getpid() if pid is None else pid
    is_alive = _process_is_alive if pid_alive is None else pid_alive
    lock = RepoLock(
        pid=owner_pid,
        host=current_host,
        start_time=datetime.now(timezone.utc).isoformat(),
    )
    guard_path = lock_path.with_suffix(".lock.guard")
    with guard_path.open("a+", encoding="utf-8") as guard:
        try:
            fcntl.flock(
                guard.fileno(),
                fcntl.LOCK_EX | fcntl.LOCK_NB,
            )
        except BlockingIOError as error:
            raise LockError(
                "repository lock acquisition is already in progress"
            ) from error
        try:
            try:
                _create_lock_file(lock_path, lock)
                return RepoLockHandle(lock_path, lock)
            except FileExistsError:
                existing = _read_lock_file(lock_path)

            if existing.host != current_host:
                raise LockError(
                    f"repository lock is held on {existing.host} by pid "
                    f"{existing.pid}"
                )
            if is_alive(existing.pid):
                raise LockError(
                    f"repository lock is held on {existing.host} by pid "
                    f"{existing.pid}"
                )

            lock_path.unlink()
            _create_lock_file(lock_path, lock)
            return RepoLockHandle(lock_path, lock)
        finally:
            fcntl.flock(guard.fileno(), fcntl.LOCK_UN)


def _process_is_alive(pid: int) -> bool:
    """Return whether a local process ID is alive."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _read_lock_file(lock_path: Path) -> RepoLock:
    """Read one lock record and reject malformed content."""
    try:
        payload = json.loads(lock_path.read_text(encoding="utf-8"))
        return RepoLock(
            pid=int(payload["pid"]),
            host=str(payload["host"]),
            start_time=str(payload["start_time"]),
        )
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as error:
        raise LockError(f"invalid repository lock file {lock_path}: {error}") from error


def _lock_payload(lock: RepoLock) -> str:
    """Serialize one deterministic lock record."""
    return json.dumps(
        {
            "pid": lock.pid,
            "host": lock.host,
            "start_time": lock.start_time,
        },
        sort_keys=True,
    ) + "\n"


def _create_lock_file(lock_path: Path, lock: RepoLock) -> None:
    """Create the lock file atomically with exclusive-open semantics."""
    descriptor = os.open(
        lock_path,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL,
        0o600,
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(_lock_payload(lock))
            stream.flush()
            os.fsync(stream.fileno())
    except BaseException:
        lock_path.unlink(missing_ok=True)
        raise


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
