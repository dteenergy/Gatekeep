"""Atomic task state, journal, and config snapshot persistence."""

from dataclasses import dataclass
import json
import os
from pathlib import Path
from typing import Mapping

from gatekeep.state_validation import (
    SCHEMA_VERSION,
    StateValidationError,
    _require_schema,
    validated_mapping,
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
                existing = validated_mapping(self.state_file, "task_state")
            except StateValidationError as error:
                raise PersistenceError(str(error)) from error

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
            os.fsync(state_stream.fileno())
        temporary.replace(self.state_file)


class TaskJournal:
    """Append-only task event journal."""

    def __init__(self, journal_file: Path) -> None:
        """Initialize a task event journal."""
        self.journal_file = Path(journal_file)
        self._fd: int | None = None

    def append(self, event: Mapping[str, object]) -> None:
        """Append one validated JSON line to events.jsonl in O(1)."""
        if not isinstance(event, Mapping):
            raise PersistenceError(
                f"{self.journal_file}: event must be a mapping"
            )
        record = dict(event)
        record["schema_version"] = SCHEMA_VERSION
        try:
            _require_schema(record, self.journal_file, "events")
            encoded = (json.dumps(record, sort_keys=True) + "\n").encode(
                "utf-8"
            )
        except (StateValidationError, TypeError, ValueError) as error:
            raise PersistenceError(str(error)) from error
        if self._fd is None:
            self.journal_file.parent.mkdir(parents=True, exist_ok=True)
            self._fd = os.open(
                self.journal_file,
                os.O_WRONLY | os.O_CREAT | os.O_APPEND,
                0o644,
            )
        os.write(self._fd, encoded)

    def close(self) -> None:
        """Close the underlying append file descriptor if open."""
        if self._fd is not None:
            try:
                os.close(self._fd)
            finally:
                self._fd = None

    def __del__(self) -> None:
        """Ensure the file descriptor is released on garbage collection."""
        self.close()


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
            os.fsync(snapshot_stream.fileno())
        temporary.replace(self.snapshot_file)
