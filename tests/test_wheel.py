from email.parser import BytesParser
from email.policy import default
import os
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

import pytest


ROOT = Path(__file__).resolve().parents[1]
PROMPT_FILES = {
    "coordinator.md",
    "coordinator.select.md",
    "coordinator.validate.md",
    "coordinator.accept.md",
    "coordinator.reject.md",
    "coordinator.rebaseline.md",
    "implementer.md",
    "implementer.red.md",
    "implementer.green.md",
    "reviewer.md",
}


@pytest.fixture(scope="session")
def built_wheel(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Build one wheel for packaging acceptance tests."""
    output = tmp_path_factory.mktemp("wheel")
    subprocess.run(
        ["uv", "build", "--wheel", "--out-dir", str(output)],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    wheels = tuple(output.glob("gatekeep-*.whl"))
    assert len(wheels) == 1
    return wheels[0]


@pytest.mark.criterion("AC-89")
def test_wheel_contains_runtime_prompts_metadata_and_license(
    built_wheel: Path,
) -> None:
    with ZipFile(built_wheel) as archive:
        names = set(archive.namelist())
        metadata_name = next(
            name
            for name in names
            if name.endswith(".dist-info/METADATA")
        )
        metadata = BytesParser(policy=default).parsebytes(
            archive.read(metadata_name)
        )
        entry_points_name = next(
            name
            for name in names
            if name.endswith(".dist-info/entry_points.txt")
        )
        entry_points = archive.read(entry_points_name).decode("utf-8")

        packaged_prompts = {
            Path(name).name
            for name in names
            if name.startswith("gatekeep/prompts/")
            and name.endswith(".md")
        }
        assert packaged_prompts == PROMPT_FILES
        assert "gatekeep/cli.py" in names
        assert any(
            name.endswith(".dist-info/licenses/LICENSE")
            for name in names
        )
        assert metadata["Name"] == "gatekeep"
        assert metadata["Requires-Python"] == ">=3.11"
        assert "gatekeep = gatekeep.cli:main" in entry_points
        assert metadata.get_all("Requires-Dist")

        development_prefixes = (
            "tests/",
            "docs/",
            "state/",
            ".gatekeep/",
        )
        assert not any(
            name.startswith(development_prefixes)
            for name in names
        )
        assert not any(
            Path(name).name
            in {
                "SPEC.md",
                "TODO.md",
                "MANUAL.md",
                "config.example.yaml",
                "pyproject.toml",
            }
            for name in names
        )


@pytest.mark.criterion("AC-89")
def test_installed_wheel_runs_console_without_source_checkout(
    built_wheel: Path,
    tmp_path: Path,
) -> None:
    venv = tmp_path / "venv"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "venv",
            "--system-site-packages",
            str(venv),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    command = venv / (
        "Scripts/gatekeep.exe" if os.name == "nt" else "bin/gatekeep"
    )
    subprocess.run(
        [
            "uv",
            "pip",
            "install",
            "--python",
            str(python),
            str(built_wheel),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    working_directory = tmp_path / "outside-checkout"
    working_directory.mkdir()
    state_directory = tmp_path / "installed-state"
    environment = dict(os.environ)
    environment.pop("PYTHONPATH", None)
    environment["GATEKEEP_HOME"] = str(state_directory)

    completed = subprocess.run(
        [str(command), "--help"],
        cwd=working_directory,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
    )

    assert completed.returncode == 0, completed.stderr
    assert "project" in completed.stdout
    assert "config" in completed.stdout
    assert not (working_directory / "gatekeep").exists()
