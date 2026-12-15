from pathlib import Path

import pytest

from gatekeep.paths import (
    GatekeepPaths,
    ensure_write_allowed,
    resolve_gatekeep_paths,
)
from gatekeep.safety import (
    PathSafetyError,
    reject_contract_write,
    resolve_repo_path,
)


@pytest.mark.criterion("AC-1")
def test_default_state_is_under_install_dir(tmp_path: Path) -> None:
    install_dir = tmp_path / "gatekeep-install"

    paths = resolve_gatekeep_paths(install_dir)

    assert isinstance(paths, GatekeepPaths)
    assert paths.install_dir == install_dir
    assert paths.state_dir == install_dir / "state"
    assert paths.registry_file == install_dir / "state" / "registry.json"


@pytest.mark.criterion("AC-2")
def test_gatekeep_home_replaces_default_state_dir(
    tmp_path: Path,
) -> None:
    install_dir = tmp_path / "gatekeep-install"
    gatekeep_home = tmp_path / "external-state"

    paths = resolve_gatekeep_paths(
        install_dir,
        gatekeep_home=gatekeep_home,
    )

    assert paths.install_dir == install_dir
    assert paths.state_dir == gatekeep_home
    assert paths.registry_file == gatekeep_home / "registry.json"


@pytest.mark.criterion("AC-2")
def test_gatekeep_home_environment_variable_is_used(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    install_dir = tmp_path / "gatekeep-install"
    gatekeep_home = tmp_path / "from-environment"
    monkeypatch.setenv("GATEKEEP_HOME", str(gatekeep_home))

    paths = resolve_gatekeep_paths(install_dir)

    assert paths.state_dir == gatekeep_home


@pytest.mark.criterion("AC-1")
def test_write_is_allowed_under_install_or_gatekeep_home(tmp_path: Path) -> None:
    install_dir = tmp_path / "gatekeep-install"
    gatekeep_home = tmp_path / "gatekeep-state"
    paths = resolve_gatekeep_paths(
        install_dir,
        gatekeep_home=gatekeep_home,
    )

    ensure_write_allowed(
        gatekeep_home / "projects" / "gk-12345678" / "state.json",
        (paths.install_dir, paths.state_dir),
    )
    ensure_write_allowed(
        install_dir / "config.yaml",
        (paths.install_dir, paths.state_dir),
    )


@pytest.mark.criterion("AC-1")
def test_write_outside_allowed_roots_is_rejected(tmp_path: Path) -> None:
    allowed_roots = (
        tmp_path / "gatekeep-install",
        tmp_path / "gatekeep-state",
    )
    outside_path = tmp_path / "outside" / "config.yaml"

    with pytest.raises(ValueError, match="outside"):
        ensure_write_allowed(outside_path, allowed_roots)


@pytest.mark.criterion("AC-25")
def test_dot_dot_escape_is_rejected(tmp_path: Path) -> None:
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    with pytest.raises(PathSafetyError, match="escape"):
        resolve_repo_path(repo_root, "../outside.py")


@pytest.mark.criterion("AC-25")
def test_symlink_escape_is_rejected(tmp_path: Path) -> None:
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (repo_root / "linked").symlink_to(outside, target_is_directory=True)

    with pytest.raises(PathSafetyError, match="symlink|escape"):
        resolve_repo_path(repo_root, "linked/file.py")


@pytest.mark.criterion("AC-25")
def test_symlink_within_repo_is_allowed(tmp_path: Path) -> None:
    repo_root = tmp_path / "repo"
    (repo_root / "src").mkdir(parents=True)
    (repo_root / "linked").symlink_to(repo_root / "src", target_is_directory=True)

    resolved = resolve_repo_path(repo_root, "linked/module.py")

    assert resolved.is_relative_to(repo_root.resolve())


@pytest.mark.criterion("AC-13")
@pytest.mark.parametrize("contract_name", ["PRD.md", "SPEC.md"])
def test_contract_write_is_rejected_and_traced(
    tmp_path: Path,
    contract_name: str,
) -> None:
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    trace = reject_contract_write(repo_root, contract_name)

    assert trace.tool == "write_file"
    assert trace.path == contract_name
    assert "contract" in trace.reason.lower()
