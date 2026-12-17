"""Atomic task state, journal, and config snapshot persistence."""

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Mapping

from gatekeep.state_validation import (
    SCHEMA_VERSION,
    StateValidationError,
    validate_persisted_path,
)


class PersistenceError(Exception):
    """Raised when task persistence is invalid."""


@dataclass(frozen=True)
class TaskPersistence:
    """Paths and snapshot data for one task."""

    state_file: Path
    journal_file: Path


class TaskStateStore:
    """Atomically merge and persist task state."""

    def __init__(self, state_file: Path) -> None:
        """Initialize a task state store."""
        self.state_file = Path(state_file)

    def write(self, updates: Mapping[str, object]) -> None:
        """Merge updates and atomically replace state.json."""
        existing: dict[str, object] = {}
        if self.state_file.is_file():
            try:
                validate_persisted_path(self.state_file, "task_state")
                with self.state_file.open("r", encoding="utf-8") as state_stream:
                    loaded = json.load(state_stream)
            except StateValidationError as error:
                raise PersistenceError(str(error)) from error
            if isinstance(loaded, dict):
                existing = loaded

        existing.update(updates)
        existing["schema_version"] = SCHEMA_VERSION
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.state_file.with_name(
            f".{self.state_file.name}.tmp"
        )
        with temporary.open("w", encoding="utf-8") as state_stream:
            json.dump(existing, state_stream, sort_keys=True)
            state_stream.write("\n")
            state_stream.flush()
        temporary.replace(self.state_file)


class TaskJournal:
    """Append-only task event journal."""

    def __init__(self, journal_file: Path) -> None:
        """Initialize a task event journal."""
        self.journal_file = Path(journal_file)

    def append(self, event: Mapping[str, object]) -> None:
        """Append one JSON line to events.jsonl."""
        self.journal_file.parent.mkdir(parents=True, exist_ok=True)
        if self.journal_file.is_file():
            try:
                validate_persisted_path(self.journal_file, "events")
            except StateValidationError as error:
                raise PersistenceError(str(error)) from error
        record = dict(event)
        record["schema_version"] = SCHEMA_VERSION
        with self.journal_file.open("a", encoding="utf-8") as journal_stream:
            journal_stream.write(
                json.dumps(record, sort_keys=True) + "\n"
            )


class ConfigSnapshot:
    """Immutable resolved configuration snapshot."""

    def __init__(self, snapshot_file: Path) -> None:
        """Initialize a config snapshot store."""
        self.snapshot_file = Path(snapshot_file)

    def write(self, resolved_config: Mapping[str, object]) -> None:
        """Write the snapshot only on first creation."""
        if self.snapshot_file.is_file():
            return
        self.snapshot_file.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.snapshot_file.with_name(
            f".{self.snapshot_file.name}.tmp"
        )
        payload = dict(resolved_config)
        payload["schema_version"] = SCHEMA_VERSION
        with temporary.open("w", encoding="utf-8") as snapshot_stream:
            json.dump(payload, snapshot_stream, sort_keys=True)
            snapshot_stream.write("\n")
            snapshot_stream.flush()
        temporary.replace(self.snapshot_file)
