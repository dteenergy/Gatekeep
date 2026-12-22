"""Project registry for target repositories."""

from dataclasses import dataclass
import os
from pathlib import Path
import tempfile

import yaml

from gatekeep.state_validation import (
    SCHEMA_VERSION,
    StateValidationError,
    validate_persisted_path,
)


class ProjectRegistryError(Exception):
    """Raised when project registry operations are invalid."""


@dataclass(frozen=True)
class RegisteredProject:
    """One registered target project."""

    project_id: str
    alias: str
    path: str
    fingerprint: str


def _load_registry(registry_file: Path) -> list[dict[str, str]]:
    """Load the JSON project registry."""
    registry_path = Path(registry_file)
    if not registry_path.is_file():
        return []
    import json
    try:
        validate_persisted_path(registry_path, "registry")
        with registry_path.open("r", encoding="utf-8") as registry_stream:
            loaded = json.load(registry_stream)
    except StateValidationError as error:
        raise ProjectRegistryError(str(error)) from error
    if not isinstance(loaded, list):
        raise ProjectRegistryError("project registry must be a JSON list")
    return loaded


def _write_registry(
    registry_file: Path,
    projects: list[dict[str, str]],
) -> None:
    """Atomically write the JSON project registry."""
    import json
    registry_path = Path(registry_file)
    registry_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=registry_path.parent,
            prefix=f".{registry_path.name}.",
            suffix=".tmp",
            delete=False,
        ) as registry_stream:
            tmp_path = Path(registry_stream.name)
            json.dump(projects, registry_stream, sort_keys=True)
            registry_stream.write("\n")
            registry_stream.flush()
            os.fsync(registry_stream.fileno())
        tmp_path.replace(registry_path)
    except BaseException:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
        raise


def _write_project_yaml(
    project_file: Path,
    project_id: str,
    alias: str,
    fingerprint: str,
) -> None:
    """Write .gatekeep/project.yaml using safe YAML serialization."""
    payload = {
        "schema_version": SCHEMA_VERSION,
        "project_id": project_id,
        "alias": alias,
        "fingerprint": fingerprint,
    }
    project_file.write_text(
        yaml.safe_dump(payload, sort_keys=False),
        encoding="utf-8",
    )


def add_project(
    registry_file: Path,
    repo_path: Path,
    alias: str,
    root_commit_hash: str,
    origin_url: str | None,
) -> RegisteredProject:
    """Register a target repository with a unique alias and fingerprint."""
    import secrets
    import json

    if not alias.strip():
        raise ProjectRegistryError("project alias is required")

    registry_path = Path(registry_file)
    repo = Path(repo_path).resolve()
    if not repo.is_dir():
        raise ProjectRegistryError(f"project path does not exist: {repo}")

    registry = _load_registry(registry_path)
    if any(record["alias"] == alias for record in registry):
        raise ProjectRegistryError(f"project alias already exists: {alias}")

    project_id = f"gk-{secrets.token_hex(4)}"
    fingerprint = root_commit_hash
    if origin_url:
        fingerprint = f"{root_commit_hash}|{origin_url}"

    project = RegisteredProject(
        project_id=project_id,
        alias=alias,
        path=str(repo),
        fingerprint=fingerprint,
    )
    registry.append({
        "project_id": project.project_id,
        "alias": project.alias,
        "path": project.path,
        "fingerprint": project.fingerprint,
        "schema_version": SCHEMA_VERSION,
    })
    _write_registry(registry_path, registry)

    gatekeep_dir = repo / ".gatekeep"
    gatekeep_dir.mkdir(parents=True, exist_ok=True)
    project_file = gatekeep_dir / "project.yaml"
    _write_project_yaml(project_file, project.project_id, alias, fingerprint)

    return project


def resolve_task_project(
    alias: str | None,
    registry_file: Path | None = None,
) -> RegisteredProject:
    """Require and resolve an explicit project alias."""
    if not alias or not alias.strip():
        raise ProjectRegistryError("project alias is required")
    if registry_file is None:
        gatekeep_home = os.environ.get("GATEKEEP_HOME")
        if gatekeep_home:
            registry_path = Path(gatekeep_home).expanduser() / "registry.json"
        else:
            registry_path = (
                Path(__file__).resolve().parents[2]
                / "state"
                / "registry.json"
            )
    else:
        registry_path = Path(registry_file)

    for project in list_projects(registry_path):
        if project.alias == alias:
            return project
    raise ProjectRegistryError(f"project alias not found: {alias}")


def list_projects(registry_file: Path) -> list[RegisteredProject]:
    """List registered projects."""
    registry = _load_registry(Path(registry_file))
    return [
        RegisteredProject(
            project_id=record["project_id"],
            alias=record["alias"],
            path=record["path"],
            fingerprint=record["fingerprint"],
        )
        for record in registry
    ]


def remove_project(
    registry_file: Path,
    alias: str,
) -> RegisteredProject:
    """Remove a project by alias."""
    registry = _load_registry(Path(registry_file))
    remaining: list[dict[str, str]] = []
    removed: RegisteredProject | None = None
    for record in registry:
        if record["alias"] == alias:
            removed = RegisteredProject(
                project_id=record["project_id"],
                alias=record["alias"],
                path=record["path"],
                fingerprint=record["fingerprint"],
            )
        else:
            remaining.append(record)
    if removed is None:
        raise ProjectRegistryError(f"project alias not found: {alias}")
    _write_registry(Path(registry_file), remaining)
    return removed


def relink_project(
    registry_file: Path,
    alias: str,
    new_repo_path: Path,
    new_fingerprint: str,
) -> RegisteredProject:
    """Relink a registered project only when the fingerprint matches."""
    registry_path = Path(registry_file)
    registry = _load_registry(registry_path)
    matched: dict[str, str] | None = None
    for record in registry:
        if record["alias"] == alias:
            matched = record
            break
    if matched is None:
        raise ProjectRegistryError(f"project alias not found: {alias}")
    if matched["fingerprint"] != new_fingerprint:
        raise ProjectRegistryError(
            "project fingerprint mismatch; relink refused"
        )

    new_repo = Path(new_repo_path).resolve()
    if not new_repo.is_dir():
        raise ProjectRegistryError(
            f"relink path does not exist: {new_repo}"
        )

    for record in registry:
        if record["alias"] == alias:
            record["path"] = str(new_repo)

    _write_registry(registry_path, registry)
    gatekeep_dir = new_repo / ".gatekeep"
    gatekeep_dir.mkdir(parents=True, exist_ok=True)
    project_file = gatekeep_dir / "project.yaml"
    _write_project_yaml(
        project_file,
        matched["project_id"],
        alias,
        matched["fingerprint"],
    )

    return RegisteredProject(
        project_id=matched["project_id"],
        alias=alias,
        path=str(new_repo),
        fingerprint=matched["fingerprint"],
    )
