"""Evidence record creation and state hashing."""

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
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

        evidence_tmp = evidence_file.with_name(
            f".{evidence_file.name}.tmp"
        )
        with evidence_tmp.open("w", encoding="utf-8") as evidence_stream:
            evidence_payload = dict(payload)
            evidence_payload["schema_version"] = SCHEMA_VERSION
            json.dump(evidence_payload, evidence_stream, sort_keys=True)
            evidence_stream.write("\n")
            evidence_stream.flush()
        evidence_tmp.replace(evidence_file)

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

        state_tmp = state_file.with_name(f".{state_file.name}.tmp")
        with state_tmp.open("w", encoding="utf-8") as state_stream:
            json.dump(state_payload, state_stream, sort_keys=True)
            state_stream.write("\n")
            state_stream.flush()
        state_tmp.replace(state_file)

        return cls(content_hash=content_hash)
