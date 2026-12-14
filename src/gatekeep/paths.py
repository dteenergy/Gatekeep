"""Install and state path resolution for Gatekeep."""

from dataclasses import dataclass
import os
from pathlib import Path


@dataclass(frozen=True)
class GatekeepPaths:
    """Resolved Gatekeep install and state locations."""

    install_dir: Path
    state_dir: Path
    registry_file: Path
    projects_dir: Path


def resolve_gatekeep_paths(
    install_dir: Path,
    gatekeep_home: Path | None = None,
) -> GatekeepPaths:
    """Resolve install and state paths."""
    install_dir = install_dir.expanduser().resolve()

    if gatekeep_home is not None:
        state_dir = gatekeep_home
    else:
        environment_home = os.environ.get("GATEKEEP_HOME")
        state_dir = (
            Path(environment_home)
            if environment_home
            else install_dir / "state"
        )

    state_dir = state_dir.expanduser().resolve()
    return GatekeepPaths(
        install_dir=install_dir,
        state_dir=state_dir,
        registry_file=state_dir / "registry.json",
        projects_dir=state_dir / "projects",
    )


def ensure_write_allowed(path: Path, allowed_roots: tuple[Path, ...]) -> None:
    """Reject writes outside the install, state, or registered repository roots."""
    resolved_path = path.expanduser().resolve()

    for root in allowed_roots:
        resolved_root = root.expanduser().resolve()
        try:
            resolved_path.relative_to(resolved_root)
            return
        except ValueError:
            continue

    raise ValueError(
        f"write path is outside allowed Gatekeep roots: {resolved_path}"
    )
