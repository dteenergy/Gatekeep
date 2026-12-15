"""Target-repository path and contract-write safety."""

from dataclasses import dataclass
from pathlib import Path


class PathSafetyError(Exception):
    """Raised when a model tool attempts an unsafe path operation."""


@dataclass(frozen=True)
class PathTrace:
    """Audit record for a rejected path operation."""

    tool: str
    path: str
    reason: str


def resolve_repo_path(
    repo_root: Path,
    requested_path: str,
) -> Path:
    """Resolve and validate a path inside a target repository."""
    root = repo_root.expanduser().resolve()
    requested = Path(requested_path)

    if requested.is_absolute():
        raise PathSafetyError(
            f"absolute path is outside repo-relative path policy: {requested_path}"
        )

    resolved = (root / requested).resolve()
    try:
        resolved.relative_to(root)
    except ValueError as error:
        raise PathSafetyError(
            f"path escape rejected for {requested_path}: resolved outside repository"
        ) from error

    return resolved


def reject_contract_write(
    repo_root: Path,
    requested_path: str,
) -> PathTrace:
    """Reject writes to PRD.md or SPEC.md and return a trace record."""
    resolved = resolve_repo_path(repo_root, requested_path)
    contract_names = {"PRD.md", "SPEC.md"}

    if resolved.name not in contract_names:
        raise PathSafetyError(
            f"contract write protection only applies to PRD.md/SPEC.md: "
            f"{requested_path}"
        )

    return PathTrace(
        tool="write_file",
        path=requested_path,
        reason=f"contract write protection rejects {resolved.name}",
    )
