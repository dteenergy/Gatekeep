"""Deterministic production task-state orchestration."""

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Callable, Mapping

from gatekeep.engine import TaskEngine, TaskState
from gatekeep.state_validation import validate_persisted_path


class OrchestrationError(Exception):
    """Raised when production state orchestration cannot continue."""


@dataclass(frozen=True)
class OrchestrationResult:
    """Result of one orchestrated run-to-stop-state session."""

    state: TaskState
    steps: tuple[TaskState, ...]


StateHandler = Callable[[TaskState], str]


class Orchestrator:
    """Run validated state handlers through the task engine."""

    def __init__(
        self,
        state_file: Path,
        initial_state: TaskState,
        handlers: Mapping[TaskState, StateHandler],
        stop_states: frozenset[TaskState] | None = None,
    ) -> None:
        """Initialize a state-driven orchestration run."""
        self.state_file = Path(state_file)
        self.engine = TaskEngine(
            state_file=self.state_file,
            model=None,
            state=initial_state,
        )
        self.handlers = dict(handlers)
        self.stop_states = stop_states or frozenset(
            {
                TaskState.GATE,
                TaskState.BLOCKED,
                TaskState.INTERRUPTED,
                TaskState.ACCEPTED,
                TaskState.ABANDONED,
                TaskState.SUPERSEDED,
            }
        )

    def run(self) -> OrchestrationResult:
        """Run one handler at a time until a stop state is reached."""
        steps: list[TaskState] = []
        persisted = self._load_persisted()

        while self.engine.state not in self.stop_states:
            state = self.engine.state
            handler = self.handlers.get(state)
            if handler is None:
                raise OrchestrationError(
                    f"no handler configured for state {state.value}"
                )

            possible_transitions = self.engine.TRANSITIONS.get(state, {})
            possible_next_states = set(possible_transitions.values())
            if possible_next_states and all(
                next_state not in self.stop_states
                and next_state not in self.handlers
                for next_state in possible_next_states
            ):
                missing = sorted(
                    next_state.value
                    for next_state in possible_next_states
                    if next_state not in self.stop_states
                )
                raise OrchestrationError(
                    f"no handler configured for next state "
                    f"{'/'.join(missing)}"
                )

            action = handler(state)
            if not isinstance(action, str) or not action:
                raise OrchestrationError(
                    f"handler for state {state.value} returned no action"
                )

            persisted = self._load_persisted()
            self.engine.advance(action)
            steps.append(state)
            persisted = self._merge_transition(persisted)

        return OrchestrationResult(
            state=self.engine.state,
            steps=tuple(steps),
        )

    @classmethod
    def from_state_file(
        cls,
        state_file: Path,
        handlers: Mapping[TaskState, StateHandler],
        stop_states: frozenset[TaskState] | None = None,
    ) -> "Orchestrator":
        """Construct an orchestrator from validated persisted state."""
        path = Path(state_file)
        validate_persisted_path(path, "task_state")
        try:
            with path.open("r", encoding="utf-8") as stream:
                persisted = json.load(stream)
            state = TaskState(str(persisted["state"]))
        except (OSError, json.JSONDecodeError, KeyError, ValueError) as error:
            raise OrchestrationError(
                f"cannot reconstruct orchestrator state from {path}: {error}"
            ) from error
        return cls(
            state_file=path,
            initial_state=state,
            handlers=handlers,
            stop_states=stop_states,
        )

    def _load_persisted(self) -> dict[str, object]:
        """Load existing task metadata without changing it."""
        if not self.state_file.is_file():
            return {}
        try:
            with self.state_file.open("r", encoding="utf-8") as stream:
                loaded = json.load(stream)
        except (OSError, json.JSONDecodeError) as error:
            raise OrchestrationError(
                f"cannot read persisted state {self.state_file}: {error}"
            ) from error
        if not isinstance(loaded, dict):
            raise OrchestrationError(
                f"persisted state must be an object: {self.state_file}"
            )
        return dict(loaded)

    def _merge_transition(
        self,
        persisted: dict[str, object],
    ) -> dict[str, object]:
        """Restore task metadata after TaskEngine persists transition state."""
        with self.state_file.open("r", encoding="utf-8") as stream:
            transition = json.load(stream)
        if not isinstance(transition, dict):
            raise OrchestrationError(
                f"engine wrote invalid state: {self.state_file}"
            )
        merged = dict(persisted)
        merged.update(transition)
        temporary = self.state_file.with_name(
            f".{self.state_file.name}.tmp"
        )
        with temporary.open("w", encoding="utf-8") as stream:
            json.dump(merged, stream, sort_keys=True)
            stream.write("\n")
        temporary.replace(self.state_file)
        return merged
