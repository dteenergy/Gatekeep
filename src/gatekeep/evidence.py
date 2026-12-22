"""Evidence record creation and state hashing."""

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import tempfile
from typing import Mapping

from gatekeep.state_validation import (
    SCHEMA_VERSION,
    StateValidationError,
    validate_persisted_path,
)


class EvidenceError(Exception):
    """Raised when evidence cannot be created or verified."""


@dataclass(frozen=True)
class EvidenceRecord:
    """A Gatekeep-owned round evidence record."""

    content_hash: str

    REQUIRED_FIELDS = (
        "config_hash",
        "contract_hashes",
        "base_commit",
        "red_result",
        "freeze_hashes",
        "green_result",
        "diff_stats",
        "loop_counts",
        "no_progress_flags",
    )

    @classmethod
    def write_gatekeep(
        cls,
        evidence_file: Path,
        state_file: Path,
        payload: Mapping[str, object],
    ) -> "EvidenceRecord":
        """Write evidence atomically and link its SHA-256 hash to state."""
        evidence_file = Path(evidence_file)
        state_file = Path(state_file)

        missing = [
            field
            for field in cls.REQUIRED_FIELDS
            if field not in payload
        ]
        if missing:
            raise EvidenceError(
                f"missing evidence fields: {', '.join(missing)}"
            )

        if state_file.is_file():
            try:
                validate_persisted_path(state_file, "task_state")
            except StateValidationError as error:
                raise EvidenceError(str(error)) from error

        evidence_file.parent.mkdir(parents=True, exist_ok=True)
        state_file.parent.mkdir(parents=True, exist_ok=True)

        evidence_payload = dict(payload)
        evidence_payload["schema_version"] = SCHEMA_VERSION
        _atomic_write_json(evidence_file, evidence_payload)

        content_hash = hashlib.sha256(
            evidence_file.read_bytes()
        ).hexdigest()

        state_payload: dict[str, object] = {}
        if state_file.is_file():
            with state_file.open("r", encoding="utf-8") as state_stream:
                loaded = json.load(state_stream)
            if isinstance(loaded, dict):
                state_payload = loaded
        state_payload["evidence_hash"] = content_hash
        state_payload["schema_version"] = SCHEMA_VERSION

        _atomic_write_json(state_file, state_payload)

        return cls(content_hash=content_hash)


def _atomic_write_json(target: Path, payload: object) -> None:
    """Atomically write JSON with fsync using a unique temp file."""
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=target.parent,
            prefix=f".{target.name}.",
            suffix=".tmp",
            delete=False,
        ) as stream:
            tmp_path = Path(stream.name)
            json.dump(payload, stream, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        tmp_path.replace(target)
    except BaseException:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
        raise
