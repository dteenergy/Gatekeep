import json
from pathlib import Path

import pytest

from gatekeep.tool_executor import ToolExecutionError, ToolExecutor


@pytest.fixture
def target_repo(tmp_path: Path) -> Path:
    """Create a target repository with test and source paths."""
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "tests").mkdir()
    (repo / "src" / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    (repo / "tests" / "test_app.py").write_text(
        "def test_value():\n    assert True\n",
        encoding="utf-8",
    )
    return repo


@pytest.mark.criterion("AC-94")
def test_read_and_list_are_repo_relative_and_return_content(
    target_repo: Path,
) -> None:
    executor = ToolExecutor(
        target_repo,
        role="Implementer",
        state="RED",
        write_paths=("src/**", "tests/**"),
        test_paths=("tests/**",),
    )

    read = executor.execute("read_file", {"path": "src/app.py"})
    listed = executor.execute("list_dir", {"path": "tests"})

    assert read.result == "VALUE = 1\n"
    assert listed.result == ("test_app.py",)


@pytest.mark.criterion("AC-94")
@pytest.mark.parametrize("path", ["../outside.py", "/tmp/outside.py"])
def test_read_and_write_reject_path_escape(
    target_repo: Path,
    path: str,
) -> None:
    executor = ToolExecutor(
        target_repo,
        role="Implementer",
        state="RED",
        write_paths=("tests/**",),
        test_paths=("tests/**",),
    )

    with pytest.raises(ToolExecutionError, match="path"):
        executor.execute("read_file", {"path": path})
    with pytest.raises(ToolExecutionError, match="path"):
        executor.execute("write_file", {"path": path, "content": "bad"})


@pytest.mark.criterion("AC-94")
@pytest.mark.parametrize("contract", ["PRD.md", "SPEC.md", "TODO.md", "MEMORY.md"])
def test_write_file_rejects_all_contracts(
    target_repo: Path,
    contract: str,
) -> None:
    executor = ToolExecutor(
        target_repo,
        role="Implementer",
        state="RED",
        write_paths=("**",),
        test_paths=("**",),
    )

    with pytest.raises(ToolExecutionError, match="contract"):
        executor.execute(
            "write_file",
            {"path": contract, "content": "replaced"},
        )


@pytest.mark.criterion("AC-94")
def test_red_write_is_limited_to_test_paths(target_repo: Path) -> None:
    executor = ToolExecutor(
        target_repo,
        role="Implementer",
        state="RED",
        write_paths=("src/**", "tests/**"),
        test_paths=("tests/**",),
    )

    executor.execute(
        "write_file",
        {
            "path": "tests/test_new.py",
            "content": "def test_new():\n    assert False\n",
        },
    )
    with pytest.raises(ToolExecutionError, match="test_paths"):
        executor.execute(
            "write_file",
            {"path": "src/app.py", "content": "VALUE = 2\n"},
        )

    assert (target_repo / "tests" / "test_new.py").is_file()
    assert (target_repo / "src" / "app.py").read_text() == "VALUE = 1\n"


@pytest.mark.criterion("AC-94")
def test_green_write_rejects_frozen_tests_and_out_of_scope_paths(
    target_repo: Path,
) -> None:
    executor = ToolExecutor(
        target_repo,
        role="Implementer",
        state="GREEN",
        write_paths=("src/**",),
        test_paths=("tests/**",),
        frozen_tests=("tests/test_app.py",),
    )

    executor.execute("write_file", {"path": "src/app.py", "content": "VALUE = 2\n"})
    with pytest.raises(ToolExecutionError, match="frozen"):
        executor.execute(
            "write_file",
            {
                "path": "tests/test_app.py",
                "content": "def test_value():\n    assert False\n",
            },
        )
    with pytest.raises(ToolExecutionError, match="write_paths"):
        executor.execute(
            "write_file",
            {"path": "README.md", "content": "changed\n"},
        )

    assert (target_repo / "src" / "app.py").read_text() == "VALUE = 2\n"


@pytest.mark.criterion("AC-94")
def test_run_tests_executes_without_shell_and_is_informational(
    target_repo: Path,
) -> None:
    output = target_repo / "result.json"
    script = target_repo / "check.py"
    script.write_text(
        "import json, pathlib, sys\n"
        "pathlib.Path(sys.argv[1]).write_text("
        "json.dumps({'selection': sys.argv[2:]}))\n",
        encoding="utf-8",
    )
    executor = ToolExecutor(
        target_repo,
        role="Implementer",
        state="GREEN",
        write_paths=("src/**",),
        test_paths=("tests/**",),
        test_command=(str(Path(__import__("sys").executable)), "check.py", str(output)),
    )

    result = executor.execute(
        "run_tests",
        {"selection": "tests/test_app.py"},
    )

    assert result.ok is True
    assert result.informational is True
    assert result.terminal is False
    assert json.loads(output.read_text(encoding="utf-8")) == {
        "selection": ["tests/test_app.py"]
    }


@pytest.mark.criterion("AC-94")
def test_read_evidence_and_terminal_tools_return_structured_results(
    target_repo: Path,
) -> None:
    evidence = {"green_result": {"passed": True}}
    reviewer = ToolExecutor(
        target_repo,
        role="Reviewer",
        state="REVIEW",
        write_paths=(),
        test_paths=("tests/**",),
        evidence=evidence,
    )
    implementer = ToolExecutor(
        target_repo,
        role="Implementer",
        state="GREEN",
        write_paths=("src/**",),
        test_paths=("tests/**",),
    )

    read = reviewer.execute("read_evidence", {})
    terminal = implementer.execute(
        "submit_done",
        {"stage": "GREEN"},
    )

    assert read.result == evidence
    assert terminal.terminal is True
    assert terminal.result == {"stage": "GREEN"}


@pytest.mark.criterion("AC-94")
def test_executor_rechecks_role_state_permissions(
    target_repo: Path,
) -> None:
    executor = ToolExecutor(
        target_repo,
        role="Reviewer",
        state="REVIEW",
        write_paths=("src/**",),
        test_paths=("tests/**",),
    )

    with pytest.raises(ToolExecutionError, match="not permitted"):
        executor.execute(
            "write_file",
            {"path": "src/app.py", "content": "bad"},
        )


@pytest.mark.criterion("AC-94")
def test_specialized_tool_dispatches_to_deterministic_handler(
    target_repo: Path,
) -> None:
    executor = ToolExecutor(
        target_repo,
        role="Implementer",
        state="RED",
        write_paths=("tests/**",),
        test_paths=("tests/**",),
        handlers={
            "object_to_test": lambda arguments: {
                "test_id": arguments["test_id"],
                "status": "routed",
            }
        },
    )

    result = executor.execute(
        "object_to_test",
        {
            "test_id": "tests/test_app.py::test_value",
            "criterion_id": "AC-1",
            "reason": "Conflicts with SPEC",
        },
    )

    assert result.result == {
        "test_id": "tests/test_app.py::test_value",
        "status": "routed",
    }


@pytest.mark.criterion("AC-110")
def test_read_file_truncates_oversized_files_with_notice(
    target_repo: Path,
) -> None:
    (target_repo / "src" / "huge.txt").write_text("a" * 100_000, encoding="utf-8")
    (target_repo / "src" / "utf8_huge.txt").write_text("é" * 40_000, encoding="utf-8")
    executor = ToolExecutor(
        target_repo,
        role="Implementer",
        state="RED",
        write_paths=("src/**", "tests/**"),
        test_paths=("tests/**",),
    )

    small = executor.execute("read_file", {"path": "src/app.py"})
    huge = executor.execute("read_file", {"path": "src/huge.txt"})
    utf8_huge = executor.execute("read_file", {"path": "src/utf8_huge.txt"})

    assert small.result == "VALUE = 1\n"
    assert isinstance(huge.result, str)
    assert "truncated" in huge.result.lower()
    assert len(huge.result.encode("utf-8")) <= 65536 + 128
    assert isinstance(utf8_huge.result, str)
    assert "truncated" in utf8_huge.result.lower()
    assert len(utf8_huge.result.encode("utf-8")) <= 65536 + 128


@pytest.mark.criterion("AC-110")
def test_run_tests_truncates_oversized_stdout_and_stderr_with_notice(
    target_repo: Path,
) -> None:
    import sys

    noisy = target_repo / "noisy.py"
    noisy.write_text(
        "import sys\n"
        "sys.stdout.write('O' * 50_000)\n"
        "sys.stderr.write('E' * 50_000)\n",
        encoding="utf-8",
    )
    executor = ToolExecutor(
        target_repo,
        role="Implementer",
        state="GREEN",
        write_paths=("src/**",),
        test_paths=("tests/**",),
        test_command=(sys.executable, "noisy.py"),
    )

    result = executor.execute("run_tests", {})

    assert result.ok is True
    assert isinstance(result.result, dict)
    stdout = str(result.result["stdout"])
    stderr = str(result.result["stderr"])
    assert "truncated" in stdout.lower()
    assert "truncated" in stderr.lower()
    assert len(stdout.encode("utf-8")) <= 32768 + 128
    assert len(stderr.encode("utf-8")) <= 32768 + 128
