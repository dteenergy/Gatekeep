"""Schema validation for Gatekeep persisted state."""

import json
from pathlib import Path
from typing import Mapping

import yaml


class StateValidationError(Exception):
    """Raised when persisted state is invalid or unsupported."""


SCHEMA_VERSION = 1

REQUIRED_FIELDS = {
    "project": {
        "schema_version",
        "project_id",
        "alias",
        "fingerprint",
    },
    "registry": {
        "schema_version",
        "project_id",
        "alias",
        "path",
        "fingerprint",
    },
    "task_state": {
        "schema_version",
    },
    "events": {
        "schema_version",
    },
    "evidence": {
        "schema_version",
        "config_hash",
        "contract_hashes",
        "base_commit",
        "red_result",
        "freeze_hashes",
        "green_result",
        "diff_stats",
        "loop_counts",
        "no_progress_flags",
    },
}


def _require_schema(record: object, path: Path, kind: str) -> None:
    """Validate one mapping's version and required fields."""
    if not isinstance(record, Mapping):
        raise StateValidationError(
            f"{path}: {kind} must contain an object"
        )
    try:
        raw_version = record["schema_version"]
    except KeyError as error:
        raise StateValidationError(
            f"{path}: missing schema_version"
        ) from error
    if isinstance(raw_version, bool):
        raise StateValidationError(
            f"{path}: invalid schema version"
        )
    try:
        version = int(raw_version)
    except (TypeError, ValueError) as error:
        raise StateValidationError(
            f"{path}: invalid schema version"
        ) from error
    if version != SCHEMA_VERSION:
        raise StateValidationError(
            f"{path}: unsupported schema version {version}; "
            f"expected {SCHEMA_VERSION}"
        )

    missing = sorted(REQUIRED_FIELDS[kind] - set(record))
    if missing:
        raise StateValidationError(
            f"{path}: missing required field {missing[0]}"
        )


def _load_json(path: Path) -> object:
    """Load JSON while converting parser failures to state errors."""
    try:
        with path.open("r", encoding="utf-8") as stream:
            return json.load(stream)
    except (OSError, json.JSONDecodeError) as error:
        raise StateValidationError(
            f"{path}: invalid JSON: {error}"
        ) from error


def _load_json_lines(path: Path) -> list[object]:
    """Load a JSONL file without accepting malformed lines."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as error:
        raise StateValidationError(
            f"{path}: cannot read JSONL: {error}"
        ) from error
    records: list[object] = []
    for line_number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError as error:
            raise StateValidationError(
                f"{path}: invalid JSON on line {line_number}: {error}"
            ) from error
    return records


def validate_persisted_path(path: Path, store_kind: str) -> None:
    """Validate one persisted Gatekeep state file."""
    persisted = Path(path)
    if store_kind not in REQUIRED_FIELDS:
        raise StateValidationError(f"{persisted}: unknown store kind {store_kind}")
    if not persisted.is_file():
        raise StateValidationError(f"{persisted}: persisted file not found")

    if store_kind == "project":
        try:
            with persisted.open("r", encoding="utf-8") as stream:
                record = yaml.safe_load(stream)
        except (OSError, yaml.YAMLError) as error:
            raise StateValidationError(
                f"{persisted}: invalid YAML: {error}"
            ) from error
        _require_schema(record, persisted, store_kind)
        return

    if store_kind == "events":
        for record in _load_json_lines(persisted):
            _require_schema(record, persisted, store_kind)
        return

    loaded = _load_json(persisted)
    if store_kind == "registry":
        if not isinstance(loaded, list):
            raise StateValidationError(
                f"{persisted}: registry must be a JSON list"
            )
        for record in loaded:
            _require_schema(record, persisted, store_kind)
        return

    _require_schema(loaded, persisted, store_kind)


def validated_mapping(path: Path, store_kind: str) -> dict[str, object]:
    """Validate and return one persisted JSON or YAML mapping in one read."""
    persisted = Path(path)
    if store_kind not in REQUIRED_FIELDS:
        raise StateValidationError(
            f"{persisted}: unknown store kind {store_kind}"
        )
    if not persisted.is_file():
        raise StateValidationError(
            f"{persisted}: persisted file not found"
        )
    if store_kind == "project":
        try:
            with persisted.open("r", encoding="utf-8") as stream:
                loaded = yaml.safe_load(stream)
        except (OSError, yaml.YAMLError) as error:
            raise StateValidationError(
                f"{persisted}: invalid YAML: {error}"
            ) from error
    else:
        loaded = _load_json(persisted)
    _require_schema(loaded, persisted, store_kind)
    if not isinstance(loaded, dict):
        raise StateValidationError(f"{persisted}: {store_kind} must be an object")
    return dict(loaded)
