import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest

from gatekeep.evidence import EvidenceRecord
from gatekeep.green_execution import GreenExecutionError, GreenExecutor


def git(repo: Path, *arguments: str) -> str:
    """Run Git and return stdout."""
    return subprocess.run(
        ["git", "-C", str(repo), *arguments],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


@pytest.fixture
def frozen_feature(git_repo: Path) -> tuple[Path, dict[str, str]]:
    """Create and freeze one failing-then-passable test file."""
    test_file = git_repo / "tests" / "test_feature.py"
    test_file.parent.mkdir()
    test_file.write_text(
        "from pathlib import Path\n"
        "def test_feature():\n"
        "    assert Path('src/value.txt').read_text() == 'green'\n",
        encoding="utf-8",
    )
    return test_file, {
        "tests/test_feature.py": hashlib.sha256(
            test_file.read_bytes()
        ).hexdigest()
    }


@pytest.mark.criterion("AC-95")
@pytest.mark.criterion("AC-36")
@pytest.mark.criterion("AC-39")
def test_green_executor_requires_passing_tests_and_preserves_frozen_hashes(
    git_repo: Path,
    frozen_feature: tuple[Path, dict[str, str]],
    tmp_path: Path,
) -> None:
    _, frozen_hashes = frozen_feature
    source = git_repo / "src" / "value.txt"
    source.parent.mkdir()
    source.write_text("green", encoding="utf-8")
    junit = tmp_path / "green.xml"
    executor = GreenExecutor(
        git_repo,
        (sys.executable, "-m", "pytest"),
        ("src/**",),
        frozen_hashes,
        30,
    )

    result = executor.run(
        changed_paths=("src/value.txt",),
        preexisting_tests=(),
        junit_xml=junit,
    )

    assert result.passed is True
    assert result.source == "gatekeep"
    assert result.returncode == 0
    assert result.timed_out is False
    assert result.verified_frozen_hashes == frozen_hashes
    assert junit.is_file()


@pytest.mark.criterion("AC-39")
def test_green_executor_rejects_changed_frozen_test(
    git_repo: Path,
    frozen_feature: tuple[Path, dict[str, str]],
    tmp_path: Path,
) -> None:
    test_file, frozen_hashes = frozen_feature
    test_file.write_text("def test_feature():\n    assert True\n", encoding="utf-8")
    executor = GreenExecutor(
        git_repo,
        (sys.executable, "-m", "pytest"),
        ("src/**", "tests/**"),
        frozen_hashes,
        30,
    )

    with pytest.raises(GreenExecutionError, match="frozen"):
        executor.run(
            changed_paths=("tests/test_feature.py",),
            preexisting_tests=(),
            junit_xml=tmp_path / "green.xml",
        )


@pytest.mark.criterion("AC-39")
def test_green_executor_rejects_failing_suite(
    git_repo: Path,
    frozen_feature: tuple[Path, dict[str, str]],
    tmp_path: Path,
) -> None:
    _, frozen_hashes = frozen_feature
    executor = GreenExecutor(
        git_repo,
        (sys.executable, "-m", "pytest"),
        ("src/**",),
        frozen_hashes,
        30,
    )

    with pytest.raises(GreenExecutionError, match="did not pass"):
        executor.run(
            changed_paths=("src/value.txt",),
            preexisting_tests=(),
            junit_xml=tmp_path / "green.xml",
        )


@pytest.mark.criterion("AC-39")
def test_green_executor_rejects_removed_preexisting_test(
    git_repo: Path,
    frozen_feature: tuple[Path, dict[str, str]],
    tmp_path: Path,
) -> None:
    _, frozen_hashes = frozen_feature
    old_test = git_repo / "tests" / "test_old.py"
    old_test.write_text("def test_old():\n    assert True\n", encoding="utf-8")
    git(git_repo, "add", ".")
    git(git_repo, "commit", "-qm", "old test")
    old_test.unlink()
    source = git_repo / "src" / "value.txt"
    source.parent.mkdir()
    source.write_text("green", encoding="utf-8")
    executor = GreenExecutor(
        git_repo,
        (sys.executable, "-m", "pytest"),
        ("src/**",),
        frozen_hashes,
        30,
    )

    with pytest.raises(GreenExecutionError, match="removed"):
        executor.run(
            changed_paths=("src/value.txt", "tests/test_old.py"),
            preexisting_tests=("tests/test_old.py",),
            junit_xml=tmp_path / "green.xml",
        )


@pytest.mark.criterion("AC-39")
def test_green_executor_rejects_skipped_preexisting_test(
    git_repo: Path,
    frozen_feature: tuple[Path, dict[str, str]],
    tmp_path: Path,
) -> None:
    _, frozen_hashes = frozen_feature
    source = git_repo / "src" / "value.txt"
    source.parent.mkdir()
    source.write_text("green", encoding="utf-8")
    skipped = git_repo / "tests" / "test_old.py"
    skipped.write_text(
        "import pytest\n"
        "@pytest.mark.skip(reason='disabled')\n"
        "def test_old():\n"
        "    assert True\n",
        encoding="utf-8",
    )
    executor = GreenExecutor(
        git_repo,
        (sys.executable, "-m", "pytest"),
        ("src/**",),
        frozen_hashes,
        30,
    )

    with pytest.raises(GreenExecutionError, match="skipped"):
        executor.run(
            changed_paths=("src/value.txt",),
            preexisting_tests=("tests/test_old.py",),
            junit_xml=tmp_path / "green.xml",
        )


@pytest.mark.criterion("AC-40")
@pytest.mark.criterion("AC-95")
def test_green_result_can_replace_partial_review_evidence(
    git_repo: Path,
    frozen_feature: tuple[Path, dict[str, str]],
    tmp_path: Path,
) -> None:
    _, frozen_hashes = frozen_feature
    source = git_repo / "src" / "value.txt"
    source.parent.mkdir()
    source.write_text("green", encoding="utf-8")
    green = GreenExecutor(
        git_repo,
        (sys.executable, "-m", "pytest"),
        ("src/**",),
        frozen_hashes,
        30,
    ).run(("src/value.txt",), (), tmp_path / "green.xml")
    state_file = tmp_path / "state.json"
    state_file.write_text(
        json.dumps({"schema_version": 1, "state": "GREEN_VERIFY"}),
        encoding="utf-8",
    )

    record = EvidenceRecord.write_gatekeep(
        tmp_path / "evidence.json",
        state_file,
        {
            "config_hash": "a" * 64,
            "contract_hashes": {"SPEC.md": "b" * 64},
            "base_commit": "c" * 40,
            "red_result": {"passed": True},
            "freeze_hashes": frozen_hashes,
            "green_result": {
                "passed": green.passed,
                "source": green.source,
                "returncode": green.returncode,
                "timed_out": green.timed_out,
            },
            "diff_stats": {"files": 1, "added": 1, "removed": 0},
            "loop_counts": {"red": 1, "green": 1, "review": 0},
            "no_progress_flags": [],
        },
    )

    assert json.loads(state_file.read_text(encoding="utf-8"))[
        "evidence_hash"
    ] == record.content_hash
