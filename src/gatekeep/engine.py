"""Deterministic task-loop state machine for Gatekeep."""

import json
from enum import Enum
from pathlib import Path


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
        TaskState.INSTRUCT: {"packet": TaskState.RED},
        TaskState.RED: {"red_done": TaskState.RED_VERIFY},
        TaskState.RED_VERIFY: {"red_verified": TaskState.GREEN},
        TaskState.GREEN: {"green_done": TaskState.GREEN_VERIFY},
        TaskState.GREEN_VERIFY: {"green_verified": TaskState.REVIEW},
        TaskState.REVIEW: {"report": TaskState.REVIEW_VALIDATE},
        TaskState.REVIEW_VALIDATE: {"review_valid": TaskState.GATE},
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

    def _persist(self) -> None:
        """Atomically persist the current state to state.json."""
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        temporary_file = self.state_file.with_name(
            f".{self.state_file.name}.tmp"
        )
        with temporary_file.open("w", encoding="utf-8") as state_stream:
            json.dump({"state": self.state.value}, state_stream)
            state_stream.flush()
        temporary_file.replace(self.state_file)

    def advance(self, action: str) -> None:
        """Attempt one valid state-machine transition and persist it."""
        state_actions = self.TRANSITIONS.get(self.state)
        if state_actions is None or action not in state_actions:
            raise EngineError(
                f"invalid state transition: cannot apply {action!r} "
                f"while in {self.state.value}; state skip is rejected"
            )

        self.state = state_actions[action]
        self._persist()
