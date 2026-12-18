"""Production resume and crash recovery for orchestrated tasks."""

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Mapping

from gatekeep.engine import TaskState
from gatekeep.persistence import TaskJournal
from gatekeep.resume import ResumeError, validate_resume
from gatekeep.state_validation import (
    StateValidationError,
    validate_persisted_path,
)


class ProductionRecoveryError(Exception):
    """Raised when production recovery cannot resume safely."""


@dataclass(frozen=True)
class RecoveryPlan:
    """Validated plan for resuming one persisted task."""

    state: TaskState
    completed_steps: tuple[str, ...]
    rerun_state: bool
    rebaseline: bool


class ProductionRecovery:
    """Validate and reconstruct a task after interruption."""

    def __init__(
        self,
        state_file: Path,
        journal_file: Path,
        repo: Path,
    ) -> None:
        """Initialize recovery over persisted task state."""
        self.state_file = Path(state_file)
        self.journal_file = Path(journal_file)
        self.repo = Path(repo)

    def plan(
        self,
        fingerprint_matches: bool,
        branch_head_matches: bool,
        working_tree_dirty: bool,
        contracts_changed: bool,
        dirty_action: str | None = None,
    ) -> RecoveryPlan:
        """Validate recovery and return the exact persisted resume point."""
        try:
            validate_persisted_path(self.state_file, "task_state")
            persisted = json.loads(
                self.state_file.read_text(encoding="utf-8")
            )
            resume = validate_resume(
                fingerprint_matches=fingerprint_matches,
                branch_head_matches=branch_head_matches,
                working_tree_dirty=working_tree_dirty,
                contracts_changed=contracts_changed,
                checkpoint=str(persisted["checkpoint"]),
                dirty_action=dirty_action,
            )
            state = TaskState(str(persisted["state"]))
            completed = tuple(
                str(step)
                for step in persisted.get("completed_steps", ())
            )
        except (
            OSError,
            json.JSONDecodeError,
            KeyError,
            ValueError,
            StateValidationError,
            ResumeError,
        ) as error:
            raise ProductionRecoveryError(str(error)) from error

        return RecoveryPlan(
            state=state,
            completed_steps=completed,
            rerun_state=state in {
                TaskState.INTERRUPTED,
                TaskState.ACCEPTING,
                TaskState.REJECTING,
            },
            rebaseline=resume.rebaseline,
        )

    def override(
        self,
        command: str,
        note: str,
        checkpoint: str | None = None,
    ) -> Mapping[str, object]:
        """Journal a validated recovery override."""
        if command not in {"resume", "rewind", "restart", "abandon"}:
            raise ProductionRecoveryError(
                f"unknown recovery command: {command}"
            )
        if not note.strip():
            raise ProductionRecoveryError(
                f"{command} override requires a note"
            )
        entry: dict[str, object] = {
            "event": "override",
            "command": command,
            "note": note,
            "checkpoint": checkpoint,
        }
        TaskJournal(self.journal_file).append(entry)
        return entry
