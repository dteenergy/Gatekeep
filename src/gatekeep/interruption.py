"""Production interruption handling for orchestrated runs."""

from pathlib import Path
import os

from gatekeep.locks import RepoLockHandle
from gatekeep.persistence import TaskJournal, TaskStateStore


class InterruptionError(Exception):
    """Raised when interruption state cannot be persisted safely."""


class InterruptionController:
    """Persist interruption checkpoints and release owned resources."""

    def __init__(
        self,
        state_file: Path,
        journal_file: Path,
        lock: RepoLockHandle | None,
    ) -> None:
        """Initialize one interruption controller."""
        self.state_file = Path(state_file)
        self.journal_file = Path(journal_file)
        self.lock = lock
        self.current_step = "UNKNOWN"
        self.checkpoint = ""
        self.sigint_count = 0

    def interrupt(
        self,
        current_step: str,
        checkpoint: str,
        partial_output: str | None = None,
    ) -> dict[str, object]:
        """Persist interruption state and release the repository lock."""
        result = {
            "state": "INTERRUPTED",
            "interrupted_state": current_step,
            "current_step": current_step,
            "checkpoint": checkpoint,
            "partial_output_discarded": partial_output is not None,
            "lock_released": True,
        }
        TaskStateStore(self.state_file).write(result)
        TaskJournal(self.journal_file).append(
            {
                "event": "interrupted",
                "current_step": current_step,
                "checkpoint": checkpoint,
                "partial_output_discarded": partial_output is not None,
            }
        )
        if self.lock is not None:
            self.lock.release()
        return result

    def signal(self, signum: int, frame: object) -> None:
        """Handle the first SIGINT through persisted interruption state."""
        del signum, frame
        self.sigint_count += 1
        if self.sigint_count > 1:
            self._exit(130)
            return
        self.interrupt(
            self.current_step,
            self.checkpoint,
            partial_output=None,
        )
        self._exit(130)

    @staticmethod
    def _exit(code: int) -> None:
        """Exit after a persisted interruption."""
        raise SystemExit(code)
