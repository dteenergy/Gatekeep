"""Deterministic task-loop state machine for Gatekeep."""

import json
import os
from enum import Enum
from pathlib import Path
import tempfile
from typing import Mapping

from gatekeep.state_validation import SCHEMA_VERSION


class TaskState(str, Enum):
    """States in the Gatekeep task loop."""

    SELECT = "SELECT"
    BRANCH = "BRANCH"
    INSTRUCT = "INSTRUCT"
    RED = "RED"
    RED_VERIFY = "RED_VERIFY"
    GREEN = "GREEN"
    GREEN_VERIFY = "GREEN_VERIFY"
    REVIEW = "REVIEW"
    REVIEW_VALIDATE = "REVIEW_VALIDATE"
    GATE = "GATE"
    ACCEPTING = "ACCEPTING"
    ACCEPTED = "ACCEPTED"
    REJECTING = "REJECTING"
    BLOCKED = "BLOCKED"
    AWAIT_CONTRACTS = "AWAIT_CONTRACTS"
    REBASELINE = "REBASELINE"
    INTERRUPTED = "INTERRUPTED"
    ABANDONED = "ABANDONED"
    SUPERSEDED = "SUPERSEDED"


class EngineError(Exception):
    """Raised when a state-machine operation is invalid."""


class ScriptedFakeModel:
    """Test model that returns a fixed sequence of state actions."""

    def __init__(self, actions: list[str]) -> None:
        """Initialize the scripted action sequence."""
        self.actions = list(actions)


class TaskEngine:
    """Gatekeep task-loop state engine."""

    TRANSITIONS: dict[TaskState, dict[str, TaskState]] = {
        TaskState.SELECT: {"eligible": TaskState.BRANCH},
        TaskState.BRANCH: {"branch": TaskState.INSTRUCT},
        TaskState.INSTRUCT: {
            "packet": TaskState.RED,
            "instruct_blocked": TaskState.BLOCKED,
        },
        TaskState.RED: {
            "red_done": TaskState.RED_VERIFY,
            "red_retry": TaskState.RED,
            "red_blocked": TaskState.BLOCKED,
        },
        TaskState.RED_VERIFY: {
            "red_verified": TaskState.GREEN,
            "red_retry": TaskState.RED,
            "red_blocked": TaskState.BLOCKED,
        },
        TaskState.GREEN: {
            "green_done": TaskState.GREEN_VERIFY,
            "green_retry": TaskState.GREEN,
            "green_blocked": TaskState.BLOCKED,
        },
        TaskState.GREEN_VERIFY: {
            "green_verified": TaskState.REVIEW,
            "green_retry": TaskState.GREEN,
            "green_blocked": TaskState.BLOCKED,
        },
        TaskState.REVIEW: {
            "report": TaskState.REVIEW_VALIDATE,
            "retry_review": TaskState.REVIEW,
            "review_to_blocked": TaskState.BLOCKED,
        },
        TaskState.REVIEW_VALIDATE: {
            "review_valid": TaskState.GATE,
            "retry_review": TaskState.REVIEW,
            "review_to_red": TaskState.RED,
            "review_to_green": TaskState.GREEN,
            "review_to_blocked": TaskState.BLOCKED,
        },
        TaskState.GATE: {
            "accept": TaskState.ACCEPTING,
            "reject": TaskState.REJECTING,
        },
        TaskState.ACCEPTING: {"accepted": TaskState.ACCEPTED},
        TaskState.REJECTING: {"rejected": TaskState.INSTRUCT},
    }

    def __init__(
        self,
        state_file: Path,
        model: ScriptedFakeModel,
        state: TaskState = TaskState.SELECT,
    ) -> None:
        """Initialize the engine and optional scripted model."""
        self.state_file = Path(state_file)
        self.model = model
        self.state = state
        self.blocked_deliverable: dict[str, object] = {}

    def _persist(
        self,
        metadata: Mapping[str, object] | None = None,
    ) -> None:
        """Atomically persist the current state and metadata to state.json."""
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        payload: dict[str, object] = dict(metadata) if metadata else {}
        payload["schema_version"] = SCHEMA_VERSION
        payload["state"] = self.state.value
        if self.blocked_deliverable:
            payload["blocked_deliverable"] = self.blocked_deliverable
        tmp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.state_file.parent,
                prefix=f".{self.state_file.name}.",
                suffix=".tmp",
                delete=False,
            ) as state_stream:
                tmp_path = Path(state_stream.name)
                json.dump(payload, state_stream, sort_keys=True)
                state_stream.write("\n")
                state_stream.flush()
                os.fsync(state_stream.fileno())
            tmp_path.replace(self.state_file)
        except BaseException:
            if tmp_path is not None:
                tmp_path.unlink(missing_ok=True)
            raise

    def advance(
        self,
        action: str,
        metadata: Mapping[str, object] | None = None,
    ) -> None:
        """Attempt one valid state-machine transition and persist it."""
        state_actions = self.TRANSITIONS.get(self.state)
        if state_actions is None or action not in state_actions:
            raise EngineError(
                f"invalid state transition: cannot apply {action!r} "
                f"while in {self.state.value}; state skip is rejected"
            )

        self.state = state_actions[action]
        self._persist(metadata=metadata)

    def raise_spec_question(
        self,
        source: str,
        criterion_ids: tuple[str, ...],
        question: str,
        evidence: str,
        proposals: tuple[str, ...],
    ) -> None:
        """Move to BLOCKED and record the spec-question deliverable."""
        if source not in {"Coordinator", "Implementer", "Reviewer"}:
            raise EngineError(f"invalid spec-question source: {source}")
        if not question.strip():
            raise EngineError("spec question cannot be empty")
        if not evidence.strip():
            raise EngineError("spec question evidence cannot be empty")

        self.blocked_deliverable = {
            "source": source,
            "criterion_ids": tuple(criterion_ids),
            "question": question,
            "evidence": evidence,
            "proposals": tuple(proposals),
        }
        self.state = TaskState.BLOCKED
        self._persist()

    def resume(self) -> None:
        """Resume a BLOCKED task only through the human resume action."""
        if self.state != TaskState.BLOCKED:
            raise EngineError(
                f"resume is only allowed from BLOCKED; current state is "
                f"{self.state.value}"
            )
        self.state = TaskState.AWAIT_CONTRACTS
        self._persist()
