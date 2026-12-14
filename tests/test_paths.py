from pathlib import Path

import pytest

from gatekeep.paths import (
    GatekeepPaths,
    ensure_write_allowed,
    resolve_gatekeep_paths,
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
