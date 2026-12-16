from pathlib import Path
import os
import subprocess
import sys
import tomllib


ROOT = Path(__file__).resolve().parents[1]


def test_package_metadata_exposes_supported_cli() -> None:
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text())

    assert pyproject["project"]["requires-python"] == ">=3.11"
    assert pyproject["project"]["scripts"]["gatekeep"] == "gatekeep.cli:main"
    assert (
        'criterion(id): acceptance criterion covered by a test'
        in pyproject["tool"]["pytest"]["ini_options"]["markers"]
    )


def test_launcher_help_runs_in_isolated_state(tmp_path: Path) -> None:
    environment = dict(os.environ)
    environment["GATEKEEP_HOME"] = str(tmp_path / "state")
    completed = subprocess.run(
        [str(ROOT / "gatekeep"), "--help"],
        cwd=tmp_path,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
    )

    assert completed.returncode == 0
    assert "project" in completed.stdout
    assert "trace" in completed.stdout
    assert completed.stderr == ""


def test_package_imports_from_declared_source_tree() -> None:
    completed = subprocess.run(
        [sys.executable, "-c", "import gatekeep.cli; print(gatekeep.cli.__file__)"],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )

    assert completed.returncode == 0
    assert str(ROOT / "src" / "gatekeep" / "cli.py") in completed.stdout
