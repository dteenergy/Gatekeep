from pathlib import Path
import tomllib


ROOT = Path(__file__).resolve().parents[1]


def test_pyproject_declares_uv_project_and_pytest_marker() -> None:
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text())

    assert pyproject["project"]["requires-python"] == ">=3.11"
    assert pyproject["tool"]["pytest"]["ini_options"]["markers"] == [
        'criterion(id): acceptance criterion covered by a test'
    ]


def test_python_package_layout_exists() -> None:
    assert (ROOT / "src" / "gatekeep").is_dir()
    assert (ROOT / "src" / "gatekeep" / "__init__.py").is_file()


def test_cli_entry_point_exists_and_is_executable() -> None:
    entry_point = ROOT / "gatekeep"

    assert entry_point.is_file()
    assert entry_point.stat().st_mode & 0o111


def test_example_config_exists() -> None:
    assert (ROOT / "config.example.yaml").is_file()
