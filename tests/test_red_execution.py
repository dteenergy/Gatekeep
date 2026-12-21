import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest

from gatekeep.evidence import EvidenceRecord
from gatekeep.red_execution import RedExecutionError, RedExecutor


def git(repo: Path, *arguments: str) -> str:
    """Run Git and return stdout."""
    return subprocess.run(
        ["git", "-C", str(repo), *arguments],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


@pytest.mark.criterion("AC-95")
@pytest.mark.criterion("AC-36")
@pytest.mark.criterion("AC-37")
@pytest.mark.criterion("AC-38")
def test_red_executor_produces_junit_failures_and_frozen_hashes(
    git_repo: Path,
    tmp_path: Path,
) -> None:
    test_file = git_repo / "tests" / "test_feature.py"
    test_file.parent.mkdir()
    test_file.write_text(
        "import pytest\n\n"
        "@pytest.mark.criterion(\"AC-1\")\n"
        "def test_feature():\n"
        "    assert False\n",
        encoding="utf-8",
    )
    git(git_repo, "add", "tests/test_feature.py")
    junit = tmp_path / "red.xml"
    executor = RedExecutor(
        worktree=git_repo,
        test_command=(sys.executable, "-m", "pytest"),
        test_paths=("tests/**",),
        packet_criteria=("AC-1",),
        timeout_s=30,
    )

    result = executor.run(
        changed_paths=("tests/test_feature.py",),
        new_tests=("tests/test_feature.py::test_feature",),
        preexisting_tests_passed=True,
        criterion_tests={
            "AC-1": ("tests/test_feature.py::test_feature",)
        },
        junit_xml=junit,
    )

    assert result.passed is True
    assert result.source == "gatekeep"
    assert result.returncode != 0
    assert result.timed_out is False
    assert junit.is_file()
    assert result.failure_types == {
        "tests/test_feature.py::test_feature": "assertion"
    }
    assert result.freeze_hashes["tests/test_feature.py"] == hashlib.sha256(
        test_file.read_bytes()
    ).hexdigest()


@pytest.mark.criterion("AC-95")
def test_red_executor_accepts_pytest_fail_inside_except_import_error(
    git_repo: Path,
    tmp_path: Path,
) -> None:
    test_file = git_repo / "tests" / "test_greenfield.py"
    test_file.parent.mkdir()
    test_file.write_text(
        "import pytest\n\n"
        "@pytest.mark.criterion(\"AC-1\")\n"
        "def test_greenfield_module():\n"
        "    try:\n"
        "        from missing_pkg import MissingClass\n"
        "    except ImportError:\n"
        "        pytest.fail('MissingClass not yet implemented')\n"
        "    assert MissingClass is not None\n",
        encoding="utf-8",
    )
    git(git_repo, "add", "tests/test_greenfield.py")
    junit = tmp_path / "red.xml"
    executor = RedExecutor(
        worktree=git_repo,
        test_command=(sys.executable, "-m", "pytest"),
        test_paths=("tests/**",),
        packet_criteria=("AC-1",),
        timeout_s=30,
    )

    result = executor.run(
        changed_paths=("tests/test_greenfield.py",),
        new_tests=("tests/test_greenfield.py",),
        preexisting_tests_passed=True,
        criterion_tests={"AC-1": ("tests/test_greenfield.py",)},
        junit_xml=junit,
    )

    assert result.passed is True
    assert result.failure_types == {"tests/test_greenfield.py": "assertion"}


@pytest.mark.criterion("AC-95")
def test_red_executor_freeze_hashes_are_worktree_relative_when_under_cwd(
    git_repo: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    test_file = git_repo / "tests" / "test_nested.py"
    test_file.parent.mkdir()
    test_file.write_text(
        "import pytest\n\n"
        "@pytest.mark.criterion(\"AC-1\")\n"
        "def test_nested():\n"
        "    assert False\n",
        encoding="utf-8",
    )
    git(git_repo, "add", "tests/test_nested.py")
    monkeypatch.chdir(git_repo.parent)
    executor = RedExecutor(
        worktree=git_repo,
        test_command=(sys.executable, "-m", "pytest"),
        test_paths=("tests/**",),
        packet_criteria=("AC-1",),
        timeout_s=30,
    )

    result = executor.run(
        changed_paths=("tests/test_nested.py",),
        new_tests=("tests/test_nested.py",),
        preexisting_tests_passed=True,
        criterion_tests={"AC-1": ("tests/test_nested.py",)},
        junit_xml=tmp_path / "red.xml",
    )

    assert list(result.freeze_hashes) == ["tests/test_nested.py"]


@pytest.mark.criterion("AC-95")
def test_red_executor_does_not_write_pycache_into_worktree(
    git_repo: Path,
    tmp_path: Path,
) -> None:
    pkg = git_repo / "src" / "pkg"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("VALUE = 1\n", encoding="utf-8")
    test_file = git_repo / "tests" / "test_pkg.py"
    test_file.parent.mkdir()
    test_file.write_text(
        "import pytest\n"
        "import sys\n"
        "sys.path.insert(0, 'src')\n"
        "import pkg\n\n"
        "@pytest.mark.criterion('AC-1')\n"
        "def test_pkg():\n"
        "    assert pkg.VALUE == 2\n",
        encoding="utf-8",
    )
    git(git_repo, "add", "src/pkg/__init__.py", "tests/test_pkg.py")
    executor = RedExecutor(
        worktree=git_repo,
        test_command=(sys.executable, "-m", "pytest"),
        test_paths=("tests/**",),
        packet_criteria=("AC-1",),
        timeout_s=30,
    )

    result = executor.run(
        changed_paths=("tests/test_pkg.py",),
        new_tests=("tests/test_pkg.py",),
        preexisting_tests_passed=True,
        criterion_tests={"AC-1": ("tests/test_pkg.py",)},
        junit_xml=tmp_path / "red.xml",
    )

    assert result.passed is True
    assert not list((git_repo / "src").rglob("*.pyc"))


@pytest.mark.criterion("AC-95")
def test_red_executor_rejects_collection_failure_and_keeps_scope(
    git_repo: Path,
    tmp_path: Path,
) -> None:
    test_file = git_repo / "tests" / "test_broken.py"
    test_file.parent.mkdir()
    test_file.write_text("def broken(:\n", encoding="utf-8")
    executor = RedExecutor(
        git_repo,
        (sys.executable, "-m", "pytest"),
        ("tests/**",),
        ("AC-1",),
        30,
    )

    with pytest.raises(RedExecutionError, match="collected|RED"):
        executor.run(
            changed_paths=("tests/test_broken.py",),
            new_tests=("tests/test_broken.py",),
            preexisting_tests_passed=True,
            criterion_tests={"AC-1": ("tests/test_broken.py",)},
            junit_xml=tmp_path / "red.xml",
        )


@pytest.mark.criterion("AC-95")
def test_red_executor_refuses_out_of_scope_changes_before_run(
    git_repo: Path,
    tmp_path: Path,
) -> None:
    executor = RedExecutor(
        git_repo,
        (sys.executable, "-m", "pytest"),
        ("tests/**",),
        ("AC-1",),
        30,
    )

    with pytest.raises(RedExecutionError, match="test_paths"):
        executor.run(
            changed_paths=("src/app.py",),
            new_tests=(),
            preexisting_tests_passed=True,
            criterion_tests={"AC-1": ("tests/test_app.py::test_app",)},
            junit_xml=tmp_path / "red.xml",
        )

    assert not (tmp_path / "red.xml").exists()


@pytest.mark.criterion("AC-95")
def test_red_executor_timeout_is_not_usable_verdict_evidence(
    git_repo: Path,
    tmp_path: Path,
) -> None:
    (git_repo / "tests").mkdir()
    (git_repo / "tests" / "test_slow.py").write_text(
        "import time\n"
        "def test_slow():\n"
        "    time.sleep(1)\n"
        "    assert False\n",
        encoding="utf-8",
    )
    executor = RedExecutor(
        git_repo,
        (sys.executable, "-m", "pytest"),
        ("tests/**",),
        ("AC-1",),
        0,
    )

    with pytest.raises(RedExecutionError, match="timed out"):
        executor.run(
            changed_paths=("tests/test_slow.py",),
            new_tests=("tests/test_slow.py::test_slow",),
            preexisting_tests_passed=True,
            criterion_tests={"AC-1": ("tests/test_slow.py::test_slow",)},
            junit_xml=tmp_path / "red.xml",
        )


@pytest.mark.criterion("AC-40")
@pytest.mark.criterion("AC-95")
def test_red_result_can_be_persisted_as_gatekeep_evidence(
    git_repo: Path,
    tmp_path: Path,
) -> None:
    state_file = tmp_path / "state.json"
    state_file.write_text(
        json.dumps({"schema_version": 1, "state": "RED_VERIFY"}),
        encoding="utf-8",
    )
    test_file = git_repo / "tests" / "test_feature.py"
    test_file.parent.mkdir()
    test_file.write_text(
        "import pytest\n"
        "@pytest.mark.criterion(\"AC-1\")\n"
        "def test_feature():\n"
        "    assert False\n",
        encoding="utf-8",
    )
    red = RedExecutor(
        git_repo,
        (sys.executable, "-m", "pytest"),
        ("tests/**",),
        ("AC-1",),
        30,
    ).run(
        ("tests/test_feature.py",),
        ("tests/test_feature.py::test_feature",),
        True,
        {"AC-1": ("tests/test_feature.py::test_feature",)},
        tmp_path / "red.xml",
    )
    evidence = tmp_path / "evidence.json"

    record = EvidenceRecord.write_gatekeep(
        evidence,
        state_file,
        {
            "config_hash": "a" * 64,
            "contract_hashes": {"SPEC.md": "b" * 64},
            "base_commit": "c" * 40,
            "red_result": {
                "passed": red.passed,
                "source": red.source,
                "returncode": red.returncode,
                "timed_out": red.timed_out,
            },
            "freeze_hashes": red.freeze_hashes,
            "green_result": None,
            "diff_stats": {"files": 1, "added": 4, "removed": 0},
            "loop_counts": {"red": 1, "green": 0, "review": 0},
            "no_progress_flags": [],
        },
    )

    payload = json.loads(evidence.read_text(encoding="utf-8"))
    linked = json.loads(state_file.read_text(encoding="utf-8"))
    assert payload["red_result"]["source"] == "gatekeep"
    assert linked["evidence_hash"] == record.content_hash
