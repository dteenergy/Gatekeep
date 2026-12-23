"""Focused regression tests for bugs identified in BUG_REPORT.md."""

import json
from pathlib import Path
import subprocess
import yaml

import pytest

from gatekeep.blocked_workflow import BlockedWorkflow, BlockedWorkflowError
from gatekeep.commits import CommitValidator
from gatekeep.contracts import parse_spec_criteria
from gatekeep.projects import add_project
from gatekeep.rebaseline_orchestration import (
    RebaselineOrchestrator,
    RebaselineOrchestrationError,
)
from gatekeep.recovery_commands import RecoveryCommandError, RecoveryCommands
from gatekeep.red_execution import _parse_junit, _touched_test_files
from gatekeep.review_routing import (
    ReviewRoutingError,
    validate_and_route_review,
)
from gatekeep.runtime import ProductionRuntime, _is_pytest_test_module
from gatekeep.state_validation import StateValidationError, validate_persisted_path
from gatekeep.tool_executor import ToolExecutionError, ToolExecutor, _truncate_text


def _git(repo: Path, *arguments: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *arguments],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def test_frozen_test_cannot_be_bypassed_via_non_canonical_path(
    tmp_path: Path,
) -> None:
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_a.py").write_text("assert True\n", encoding="utf-8")
    executor = ToolExecutor(
        tmp_path,
        role="Implementer",
        state="GREEN",
        write_paths=("**",),
        test_paths=("tests/**",),
        frozen_tests=("./tests/test_a.py",),
    )

    for variant in ("./tests/test_a.py", "tests/./test_a.py", "tests/sub/../test_a.py"):
        with pytest.raises(ToolExecutionError, match="frozen"):
            executor.execute("write_file", {"path": variant, "content": "assert False\n"})


def test_changed_paths_preserves_first_char_and_parses_renames(
    git_repo: Path,
) -> None:
    (git_repo / "src").mkdir()
    (git_repo / "src" / "alpha.py").write_text("x = 1\n", encoding="utf-8")
    (git_repo / "src" / "old.py").write_text("y = 2\n", encoding="utf-8")
    _git(git_repo, "add", ".")
    _git(git_repo, "commit", "-qm", "init")

    (git_repo / "src" / "alpha.py").write_text("x = 2\n", encoding="utf-8")
    _git(git_repo, "mv", "src/old.py", "src/new.py")

    changed = ProductionRuntime._changed_paths_static(git_repo)
    assert "src/alpha.py" in changed
    assert "src/new.py" in changed
    assert not any(" -> " in path for path in changed)


def test_proposal_id_traversal_rejected(git_repo: Path, tmp_path: Path) -> None:
    home = tmp_path / "home"
    project = add_project(
        home / "registry.json",
        git_repo,
        "app",
        _git(git_repo, "rev-list", "--max-parents=0", "HEAD"),
        None,
    )
    state_file = home / "projects" / project.project_id / "state.json"
    state_file.parent.mkdir(parents=True)
    state_file.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "state": "GATE",
                "task_id": "T001",
                "round": 1,
                "worktree": str(git_repo),
            }
        ),
        encoding="utf-8",
    )
    commands = RecoveryCommands(project, state_file, state_file.parent / "events.jsonl")

    with pytest.raises(RecoveryCommandError, match="invalid proposal id"):
        commands.proposal("../../escape", "defer")


def test_red_junit_precedence_keeps_collection_over_assertion(tmp_path: Path) -> None:
    junit = tmp_path / "red.xml"
    junit.write_text(
        """<?xml version="1.0" encoding="utf-8"?>
<testsuite name="pytest" tests="2" failures="1" errors="1">
  <testcase classname="tests.test_mod" name="test_err">
    <error message="collection error">ImportError: cannot import</error>
  </testcase>
  <testcase classname="tests.test_mod" name="test_fail">
    <failure message="AssertionError">assert False</failure>
  </testcase>
</testsuite>
""",
        encoding="utf-8",
    )
    failure_types, _ = _parse_junit(junit, ("tests/test_mod.py",))
    assert failure_types["tests/test_mod.py"] == "collection"


def test_apply_unified_diff_is_line_anchored() -> None:
    original = "old_value = 1\nold\nkeep = 2\n"
    diff = "@@ -2,1 +2,1 @@\n-old\n+new\n"
    patched = BlockedWorkflow._apply_unified_diff(original, diff)
    assert patched == "old_value = 1\nnew\nkeep = 2\n"

    with pytest.raises(BlockedWorkflowError, match="no longer applies"):
        BlockedWorkflow._apply_unified_diff("old_value = 1\n", diff)


def test_review_routing_validates_overall_refs_before_in_scope() -> None:
    report = {
        "task_id": "T001",
        "round": 1,
        "rubric": (
            {
                "dimension": "coverage",
                "score": 90,
                "justification": "Covers AC-1",
                "refs": ("AC-1",),
            },
        ),
        "overall_score": 90,
        "overall_justification": "Covers AC-2 in overall refs",
        "overall_refs": ("AC-2",),
        "findings": (),
        "verdict": "pass",
        "min_score": 80,
    }
    routing = validate_and_route_review(
        report,
        in_scope_criteria=("AC-1", "AC-2"),
        known_criteria=("AC-1", "AC-2"),
        known_files=("src/a.py",),
        evidence={"green_result": {"passed": True}},
    )
    assert routing.valid is True

    bad_report = dict(report, overall_refs=("missing.py:1",))
    with pytest.raises(ReviewRoutingError, match="nonexistent file"):
        validate_and_route_review(
            bad_report,
            in_scope_criteria=("AC-1", "AC-2"),
            known_criteria=("AC-1", "AC-2"),
            known_files=("src/a.py",),
            evidence={"green_result": {"passed": True}},
        )


def test_schema_version_boolean_is_rejected(tmp_path: Path) -> None:
    state = tmp_path / "state.json"
    state.write_text(json.dumps({"schema_version": True, "state": "SELECT"}), encoding="utf-8")
    with pytest.raises(StateValidationError, match="invalid schema version"):
        validate_persisted_path(state, "task_state")


def test_commit_body_parses_punctuated_criterion_ids() -> None:
    validator = CommitValidator("T001", ("AC-1", "AC-2"))
    result = validator.validate_commit(
        "T001: implement feature\n\nCovers (AC-1) and AC-2: both verified.",
        state="ACCEPTING",
        human_contract_commit=False,
    )
    assert result.allowed is True


def test_decide_proposal_rejects_already_decided_proposal(
    git_repo: Path,
    tmp_path: Path,
) -> None:
    proposal = tmp_path / "P-001.md"
    proposal.write_text(
        "# Contract Proposal P-001\n\n"
        "status: applied\n"
        "file: SPEC.md\n"
        "reason: Already done\n"
        "criterion_ids: AC-1\n\n"
        "```diff\n@@\n-old\n+new\n```\n",
        encoding="utf-8",
    )
    orchestrator = RebaselineOrchestrator(
        git_repo,
        tmp_path / "state.json",
        tmp_path / "audit",
    )
    with pytest.raises(RebaselineOrchestrationError, match="already applied"):
        orchestrator.decide_proposal(proposal, "reject")


def test_rewind_clears_stale_round_fields(git_repo: Path, tmp_path: Path) -> None:
    home = tmp_path / "home"
    project = add_project(
        home / "registry.json",
        git_repo,
        "app",
        _git(git_repo, "rev-list", "--max-parents=0", "HEAD"),
        None,
    )
    state_file = home / "projects" / project.project_id / "state.json"
    state_file.parent.mkdir(parents=True)
    state_file.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "state": "GATE",
                "task_id": "T001",
                "round": 2,
                "branch": "feature/Phase1-T001-task",
                "worktree": str(git_repo),
                "freeze_hashes": {"tests/test_a.py": "abc"},
                "red_result": {"passed": True},
                "loop_counts": {"red": 2},
            }
        ),
        encoding="utf-8",
    )
    RecoveryCommands(project, state_file, state_file.parent / "events.jsonl").rewind(
        "retry round 1",
        1,
    )
    persisted = json.loads(state_file.read_text(encoding="utf-8"))
    assert persisted["state"] == "INSTRUCT"
    assert persisted["round"] == 1
    assert "freeze_hashes" not in persisted
    assert "red_result" not in persisted
    assert "loop_counts" not in persisted


def test_add_project_yaml_safely_serializes_metacharacters(
    git_repo: Path,
    tmp_path: Path,
) -> None:
    alias = "app: [prod] #1"
    add_project(
        tmp_path / "registry.json",
        git_repo,
        alias,
        _git(git_repo, "rev-list", "--max-parents=0", "HEAD"),
        None,
    )
    loaded = yaml.safe_load((git_repo / ".gatekeep" / "project.yaml").read_text(encoding="utf-8"))
    assert loaded["alias"] == alias


def test_touched_test_files_supports_globs(tmp_path: Path) -> None:
    (tmp_path / "tests").mkdir()
    test_file = tmp_path / "tests" / "test_demo.py"
    test_file.write_text("assert True\n", encoding="utf-8")
    touched = _touched_test_files(tmp_path, ("tests/test_demo.py",), ("tests/test_*.py",))
    assert touched == (test_file,)


def test_spec_parser_bisect_boundaries_and_truncate_text(tmp_path: Path) -> None:
    spec = tmp_path / "SPEC.md"
    spec.write_text(
        "# Top\n## Section 1\n### AC-1\nFirst body\n## Section 2\n### AC-2\nSecond body\n",
        encoding="utf-8",
    )
    criteria = parse_spec_criteria(spec)
    assert "First body" in criteria["AC-1"]
    assert "Section 2" not in criteria["AC-1"]
    assert "Second body" in criteria["AC-2"]

    truncated = _truncate_text("a" * 10000, 32)
    assert truncated.startswith("a" * 32)
    assert "truncated to 32 bytes" in truncated


def test_failed_proposal_apply_leaves_status_open_and_success_returns_blocked(
    git_repo: Path,
    tmp_path: Path,
) -> None:
    (git_repo / "SPEC.md").write_text("old\n", encoding="utf-8")
    _git(git_repo, "add", ".")
    _git(git_repo, "commit", "-qm", "baseline")
    home = tmp_path / "home"
    project = add_project(
        home / "registry.json",
        git_repo,
        "app",
        _git(git_repo, "rev-list", "--max-parents=0", "HEAD"),
        None,
    )
    state_file = home / "projects" / project.project_id / "state.json"
    state_file.parent.mkdir(parents=True)
    state_file.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "state": "GATE",
                "task_id": "T001",
                "round": 1,
                "branch": "feature/Phase1-T001-task",
                "worktree": str(git_repo),
            }
        ),
        encoding="utf-8",
    )
    proposals_dir = git_repo / ".gatekeep" / "T001" / "round-1" / "proposals"
    proposals_dir.mkdir(parents=True)
    bad_proposal = proposals_dir / "P-BAD.md"
    bad_proposal.write_text(
        "# Contract Proposal P-BAD\n\n"
        "status: open\n"
        "file: SPEC.md\n"
        "reason: Stale\n"
        "criterion_ids: AC-1\n\n"
        "```diff\n@@\n-missing\n+new\n```\n",
        encoding="utf-8",
    )
    commands = RecoveryCommands(project, state_file, state_file.parent / "events.jsonl")
    with pytest.raises(RecoveryCommandError, match="no longer applies"):
        commands.proposal("P-BAD", "apply")
    assert "status: open" in bad_proposal.read_text(encoding="utf-8")

    good_proposal = proposals_dir / "P-GOOD.md"
    good_proposal.write_text(
        "# Contract Proposal P-GOOD\n\n"
        "status: open\n"
        "file: SPEC.md\n"
        "reason: Clarify\n"
        "criterion_ids: AC-1\n\n"
        "```diff\n@@\n-old\n+new\n```\n",
        encoding="utf-8",
    )
    applied = commands.proposal("P-GOOD", "apply")
    assert applied.state == "BLOCKED"
    assert applied.commit is not None
    assert "status: applied" in good_proposal.read_text(encoding="utf-8")

    # Re-deciding an already-applied proposal raises RecoveryCommandError cleanly
    state_data = json.loads(state_file.read_text(encoding="utf-8"))
    state_data["state"] = "GATE"
    state_file.write_text(json.dumps(state_data), encoding="utf-8")
    with pytest.raises(RecoveryCommandError, match="already applied"):
        commands.proposal("P-GOOD", "reject")


def test_is_pytest_test_module_excludes_init_and_conftest() -> None:
    assert _is_pytest_test_module("tests/test_exceptions.py") is True
    assert _is_pytest_test_module("tests/unit/exceptions_test.py") is True
    assert _is_pytest_test_module("tests/__init__.py") is False
    assert _is_pytest_test_module("tests/conftest.py") is False
    assert _is_pytest_test_module("tests/helpers.py") is False


def test_tool_executor_errors_include_stage_recovery_guidance(
    tmp_path: Path,
) -> None:
    from gatekeep.tool_executor import ToolExecutionError, ToolExecutor

    red_executor = ToolExecutor(
        tmp_path,
        role="Implementer",
        state="RED",
        write_paths=("src/**", "tests/**"),
        test_paths=("tests/**",),
    )
    with pytest.raises(ToolExecutionError) as red_err:
        red_executor.execute(
            "write_file",
            {"path": "src/app.py", "content": "x = 1\n"},
        )
    assert "RED" in str(red_err.value)
    assert "submit_done" in str(red_err.value)
    assert "tests/**" in str(red_err.value)

    green_executor = ToolExecutor(
        tmp_path,
        role="Implementer",
        state="GREEN",
        write_paths=("src/**",),
        test_paths=("tests/**",),
        frozen_tests=("tests/test_app.py",),
    )
    with pytest.raises(ToolExecutionError) as frozen_err:
        green_executor.execute(
            "write_file",
            {"path": "tests/test_app.py", "content": "assert True\n"},
        )
    assert "frozen" in str(frozen_err.value)
    assert "object_to_test" in str(frozen_err.value)


def test_model_session_emits_repeated_error_and_turn_budget_hints(
    tmp_path: Path,
) -> None:
    from gatekeep.model_session import ModelSession, ModelSessionError
    from gatekeep.tool_executor import ToolExecutor

    executor = ToolExecutor(
        tmp_path,
        role="Implementer",
        state="RED",
        write_paths=("src/**", "tests/**"),
        test_paths=("tests/**",),
    )
    seen_payloads: list[dict[str, object]] = []

    def post(url: str, payload: dict[str, object]) -> object:
        del url
        seen_payloads.append(payload)
        return {
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {
                                "id": f"call-{len(seen_payloads)}",
                                "type": "function",
                                "function": {
                                    "name": "write_file",
                                    "arguments": json.dumps(
                                        {
                                            "path": "src/app.py",
                                            "content": "x = 1\n",
                                        }
                                    ),
                                },
                            }
                        ],
                    }
                }
            ]
        }

    session = ModelSession(
        endpoint="http://localhost:11434/v1",
        model="implementer",
        messages=({"role": "user", "content": "Write RED tests"},),
        tools=(
            {
                "type": "function",
                "function": {"name": "submit_done", "parameters": {}},
            },
        ),
        executor=executor,
        trace_file=tmp_path / "trace.jsonl",
        max_turns=3,
        timeout_s=10,
        post=post,
    )

    with pytest.raises(ModelSessionError, match="MAX_TURNS") as exc_info:
        session.run()

    assert exc_info.value.code == "MAX_TURNS"
    assert exc_info.value.recent_errors
    assert "outside RED test_paths" in exc_info.value.recent_errors[0]

    # Turn 2 saw turn 1's tool result with remaining-turns hint (3 - 1 = 2)
    turn2_tool_msg = seen_payloads[1]["messages"][-1]["content"]
    turn2_data = json.loads(turn2_tool_msg)
    assert "2 turn(s) remaining" in turn2_data["hint"]
    assert "submit_done" in turn2_data["hint"]

    # Turn 3 saw turn 2's tool result with BOTH repeated-error and 1-turn hint
    turn3_tool_msg = seen_payloads[2]["messages"][-1]["content"]
    turn3_data = json.loads(turn3_tool_msg)
    assert "repeated the same failing tool call" in turn3_data["hint"]
    assert "1 turn(s) remaining" in turn3_data["hint"]


def test_implementer_red_prompt_renders_with_import_error_example() -> None:
    from gatekeep.prompts import assemble_prompt

    prompt_dir = Path("src/gatekeep/prompts")
    rendered = assemble_prompt(
        prompt_dir / "implementer.md",
        prompt_dir / "implementer.red.md",
        "Context",
        "Task",
        {
            "project_alias": "demo",
            "stage": "RED",
            "task_id": "T001",
            "round": 1,
            "previous_failure": "",
        },
    )
    assert "try:" in rendered.parts[1]
    assert "except ImportError:" in rendered.parts[1]
    assert 'submit_done(stage="RED")' in rendered.parts[1]


def test_runtime_routes_red_max_turns_to_retry_then_blocked(
    tmp_path: Path,
) -> None:
    from gatekeep.config import load_config
    from gatekeep.engine import TaskState
    from gatekeep.model_session import ModelSessionError
    from gatekeep.paths import resolve_gatekeep_paths
    from gatekeep.projects import RegisteredProject
    from gatekeep.runtime import ProductionRuntime

    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(
        ["git", "init", "-b", "main"],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.email", "test@example.com"],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Test"],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    (repo / "README.md").write_text("demo\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-m", "init"],
        cwd=repo,
        check=True,
        capture_output=True,
    )

    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        "endpoint: http://127.0.0.1:11434/v1\n"
        "roles:\n"
        "  coordinator:\n"
        "    model: test\n"
        "  implementer:\n"
        "    model: test\n"
        "  reviewer:\n"
        "    model: test\n"
        "loops:\n"
        "  red_max: 2\n",
        encoding="utf-8",
    )
    config = load_config(config_path)
    paths = resolve_gatekeep_paths(tmp_path, tmp_path / "state")
    project = RegisteredProject(
        project_id="gk-test",
        alias="demo",
        path=str(repo),
        fingerprint="fp-test",
    )
    state_file = paths.projects_dir / project.project_id / "state.json"
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "state": "RED",
                "task_id": "T001",
                "phase": "Phase1",
                "round": 1,
                "criteria": ["AC-1"],
                "worktree": str(repo),
            }
        ),
        encoding="utf-8",
    )
    runtime = ProductionRuntime(
        project=project,
        paths=paths,
        config=config,
    )

    class _MaxTurnsSession:
        def run(self) -> object:
            raise ModelSessionError(
                "MAX_TURNS",
                code="MAX_TURNS",
                recent_errors=("path is outside RED test_paths: src/app.py",),
            )

    runtime._model_session = lambda **kwargs: _MaxTurnsSession()  # type: ignore[method-assign]

    first_action = runtime._red_handler(TaskState.RED)
    assert first_action == "red_retry"
    state_after_first = json.loads(runtime.state_file.read_text(encoding="utf-8"))
    assert "MAX_TURNS" in state_after_first["last_failure"]["error"]
    assert "outside RED test_paths" in state_after_first["last_failure"]["error"]

    second_action = runtime._red_handler(TaskState.RED)
    assert second_action == "red_blocked"
    state_after_second = json.loads(runtime.state_file.read_text(encoding="utf-8"))
    assert state_after_second["awaiting"] == "human resume"
    assert "MAX_TURNS" in state_after_second["blocked_deliverable"]["error"]


def test_green_execution_error_captures_failing_tests_and_pytest_output(
    tmp_path: Path,
) -> None:
    import hashlib
    import sys
    from gatekeep.green_execution import GreenExecutionError, GreenExecutor

    repo = tmp_path / "repo"
    (repo / "tests").mkdir(parents=True)
    test_file = repo / "tests" / "test_demo.py"
    test_file.write_text(
        "def test_fails_with_clear_reason():\n"
        "    assert 1 == 2, 'expected_mismatch_marker'\n",
        encoding="utf-8",
    )
    frozen_hash = hashlib.sha256(test_file.read_bytes()).hexdigest()
    executor = GreenExecutor(
        worktree=repo,
        test_command=(sys.executable, "-m", "pytest"),
        write_paths=("src/**",),
        frozen_hashes={"tests/test_demo.py": frozen_hash},
        timeout_s=30,
    )
    with pytest.raises(GreenExecutionError) as exc_info:
        executor.run(
            changed_paths=(),
            preexisting_tests=(),
            junit_xml=tmp_path / "green.xml",
        )
    assert "expected_mismatch_marker" in str(exc_info.value)
    assert exc_info.value.failing_tests == (
        "tests/test_demo.py::test_fails_with_clear_reason",
    )


def test_expand_package_init_paths_adds_sibling_init_within_scope() -> None:
    from gatekeep.runtime import _expand_package_init_paths

    expanded = _expand_package_init_paths(
        ["src/signalforge/exceptions.py", "tests/test_exceptions.py"],
        allowed_implementer_paths=["src/**", "tests/**"],
        test_paths=["tests/**"],
    )
    assert "src/signalforge/__init__.py" in expanded
    assert "tests/__init__.py" not in expanded
    assert expanded[0] == "src/signalforge/exceptions.py"


def test_red_executor_collects_class_based_tests_without_tests_init(
    tmp_path: Path,
) -> None:
    import sys
    from gatekeep.red_execution import RedExecutor

    repo = tmp_path / "repo"
    (repo / "tests").mkdir(parents=True)
    # Intentionally NO tests/__init__.py and class-based pytest tests
    (repo / "tests" / "test_exceptions.py").write_text(
        "class TestExceptions:\n"
        "    def test_vector_drift_error(self):\n"
        "        assert False, 'not implemented yet'\n",
        encoding="utf-8",
    )
    result = RedExecutor(
        worktree=repo,
        test_command=(sys.executable, "-m", "pytest"),
        test_paths=("tests/**",),
        packet_criteria=("AC-1",),
        timeout_s=30,
    ).run(
        changed_paths=("tests/test_exceptions.py",),
        new_tests=("tests/test_exceptions.py",),
        preexisting_tests_passed=True,
        criterion_tests={"AC-1": ("tests/test_exceptions.py",)},
        junit_xml=tmp_path / "red.xml",
    )
    assert result.passed is True
    assert result.failure_types == {"tests/test_exceptions.py": "assertion"}


def test_tool_executor_preflights_red_collection_and_adds_run_tests_hint(
    tmp_path: Path,
) -> None:
    import sys
    from gatekeep.tool_executor import ToolExecutionError, ToolExecutor

    (tmp_path / "tests").mkdir(parents=True)
    (tmp_path / "tests" / "test_missing.py").write_text(
        "from nonexistent_pkg import MissingError\n"
        "def test_it():\n"
        "    assert MissingError is not None\n",
        encoding="utf-8",
    )
    executor = ToolExecutor(
        tmp_path,
        role="Implementer",
        state="RED",
        write_paths=("tests/**",),
        test_paths=("tests/**",),
        test_command=(sys.executable, "-m", "pytest"),
    )

    run_result = executor.execute("run_tests", {})
    assert isinstance(run_result.result, dict)
    assert "RED CHECK FAILED" in str(run_result.result.get("hint", ""))
    assert "try: ... except ImportError" in str(run_result.result.get("hint", ""))

    with pytest.raises(ToolExecutionError, match="Cannot submit_done"):
        executor.execute("submit_done", {"stage": "RED"})

    # Once fixed with try/except ImportError, submit_done(stage='RED') succeeds
    (tmp_path / "tests" / "test_missing.py").write_text(
        "try:\n"
        "    from nonexistent_pkg import MissingError\n"
        "except ImportError:\n"
        "    MissingError = None\n"
        "def test_it():\n"
        "    assert MissingError is not None\n",
        encoding="utf-8",
    )
    done = executor.execute("submit_done", {"stage": "RED"})
    assert done.terminal is True


def test_reset_non_test_paths_restores_src_and_preserves_tests(
    tmp_path: Path,
) -> None:
    from gatekeep.config import load_config
    from gatekeep.paths import resolve_gatekeep_paths
    from gatekeep.projects import RegisteredProject
    from gatekeep.runtime import ProductionRuntime

    repo = tmp_path / "repo"
    (repo / "src" / "pkg").mkdir(parents=True)
    (repo / "tests").mkdir(parents=True)
    (repo / "src" / "pkg" / "__init__.py").write_text("# original\n", encoding="utf-8")
    subprocess.run(["git", "init", "-b", "main"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@e.com"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "T"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)

    # Simulate GREEN changes + RED test
    (repo / "src" / "pkg" / "__init__.py").write_text("from .exc import E\n", encoding="utf-8")
    (repo / "src" / "pkg" / "exc.py").write_text("class E(Exception): pass\n", encoding="utf-8")
    (repo / "tests" / "test_exc.py").write_text("def test_e(): assert False\n", encoding="utf-8")

    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        "endpoint: http://127.0.0.1:11434/v1\n"
        "roles:\n"
        "  coordinator:\n"
        "    model: test\n"
        "  implementer:\n"
        "    model: test\n"
        "  reviewer:\n"
        "    model: test\n",
        encoding="utf-8",
    )
    paths = resolve_gatekeep_paths(tmp_path, tmp_path / "state")
    project = RegisteredProject(
        project_id="gk-reset",
        alias="demo",
        path=str(repo),
        fingerprint="fp",
    )
    state_file = paths.projects_dir / project.project_id / "state.json"
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "state": "REVIEW_VALIDATE",
                "task_id": "T001",
                "phase": "Phase1",
                "round": 1,
                "criteria": ["AC-1"],
                "worktree": str(repo),
            }
        ),
        encoding="utf-8",
    )
    runtime = ProductionRuntime(
        project=project,
        paths=paths,
        config=load_config(config_path),
    )

    runtime._reset_non_test_paths(repo)

    assert (repo / "src" / "pkg" / "__init__.py").read_text(encoding="utf-8") == "# original\n"
    assert not (repo / "src" / "pkg" / "exc.py").exists()
    assert (repo / "tests" / "test_exc.py").is_file()
    assert runtime._changed_paths(repo) == ("tests/test_exc.py",)


@pytest.mark.criterion("AC-44")
def test_review_routing_accepts_valid_line_range_and_rejects_invalid_range() -> None:
    from gatekeep.review_routing import ReviewRoutingError, validate_and_route_review

    def _report(location: str) -> dict[str, object]:
        return {
            "task_id": "T001",
            "round": 1,
            "rubric": [
                {
                    "dimension": "code_quality",
                    "score": 0,
                    "justification": "Blocking quality issue",
                    "refs": ["F-1", location],
                }
            ],
            "overall_score": 60,
            "overall_justification": "Blocking quality issue",
            "overall_refs": ["AC-1", "src/signalforge/__init__.py"],
            "findings": [
                {
                    "id": "F-1",
                    "severity": "blocking",
                    "target": "code",
                    "criterion": "AC-1",
                    "location": location,
                    "description": "Avoid sys.modules hack",
                }
            ],
            "verdict": "fail",
        }

    routing = validate_and_route_review(
        report=_report("src/signalforge/__init__.py:22-32"),
        in_scope_criteria=("AC-1",),
        known_criteria=("AC-1",),
        known_files=("src/signalforge/__init__.py",),
        evidence={"tests_passed": True},
        review_attempt=1,
        review_max=2,
        min_score=80,
        spec_requirement_ids=("AC-1",),
    )
    assert routing.valid is True
    assert routing.routes == {"F-1": "GREEN"}

    for bad_location in (
        "src/signalforge/__init__.py:32-22",
        "src/signalforge/__init__.py:0-5",
        "src/signalforge/__init__.py:abc",
    ):
        with pytest.raises(ReviewRoutingError, match="nonexistent file or line"):
            validate_and_route_review(
                report=_report(bad_location),
                in_scope_criteria=("AC-1",),
                known_criteria=("AC-1",),
                known_files=("src/signalforge/__init__.py",),
                evidence={"tests_passed": True},
                review_attempt=1,
                review_max=2,
                min_score=80,
                spec_requirement_ids=("AC-1",),
            )


@pytest.mark.criterion("AC-29")
def test_expand_referenced_module_paths_adds_missing_module_without_spurious_pkg_file() -> None:
    from gatekeep.runtime import _expand_referenced_module_paths

    packet = {
        "tests_required": [
            {
                "criterion": "AC-1",
                "behaviour": (
                    "Verify VectorDriftError can be imported from "
                    "src.signalforge.exceptions and signalforge.validators "
                    "(i.e., e.g., not os.path)"
                ),
            }
        ],
        "done_conditions": [
            "VectorDriftError is importable from src.signalforge",
            "All tests in tests/test_exceptions.py pass",
            "External module outside.scope is never added",
        ],
        "write_paths": [
            "src/signalforge/__init__.py",
            "tests/test_exceptions.py",
        ],
    }

    expanded = _expand_referenced_module_paths(
        packet=packet,
        packet_paths=packet["write_paths"],
        allowed_implementer_paths=("src/**", "tests/**"),
        test_paths=("tests/**",),
    )

    assert "src/signalforge/exceptions.py" in expanded
    assert "src/signalforge/validators.py" in expanded
    assert "src/signalforge/__init__.py" in expanded
    assert "src/signalforge.py" not in expanded
    assert "outside/scope.py" not in expanded
    assert "src/i/e.py" not in expanded
    assert "src/i/__init__.py" not in expanded
    assert "src/e/g.py" not in expanded
    assert "src/os/path.py" not in expanded


@pytest.mark.criterion("AC-35")
def test_red_executor_reports_actionable_error_for_skipped_tests(
    tmp_path: Path,
) -> None:
    import sys

    from gatekeep.red_execution import RedExecutionError, RedExecutor

    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    test_file = tests_dir / "test_skipped.py"
    test_file.write_text(
        "import pytest\n\n"
        "def test_feature():\n"
        "    pytest.skip('not implemented yet')\n",
        encoding="utf-8",
    )

    executor = RedExecutor(
        worktree=tmp_path,
        test_command=(sys.executable, "-m", "pytest", "-q"),
        test_paths=("tests/**",),
        packet_criteria=("AC-1",),
        timeout_s=30,
    )

    with pytest.raises(RedExecutionError, match=r"skipped \(do not use pytest\.skip/xfail in RED"):
        executor.run(
            changed_paths=("tests/test_skipped.py",),
            new_tests=("tests/test_skipped.py",),
            preexisting_tests_passed=True,
            criterion_tests={"AC-1": ("tests/test_skipped.py",)},
            junit_xml=tmp_path / "red.xml",
        )


@pytest.mark.criterion("AC-25")
def test_model_session_merges_role_and_mode_into_single_system_message(
    tmp_path: Path,
) -> None:
    from gatekeep.config import load_config
    from gatekeep.engine import TaskState
    from gatekeep.paths import resolve_gatekeep_paths
    from gatekeep.projects import RegisteredProject
    from gatekeep.runtime import ProductionRuntime

    repo = tmp_path / "repo"
    repo.mkdir()
    for name in ("PRD.md", "SPEC.md", "TODO.md", "MEMORY.md"):
        (repo / name).write_text(f"# {name}\n", encoding="utf-8")
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "init")
    config_path = repo / ".gatekeep" / "config.yaml"
    config_path.parent.mkdir(parents=True)
    config_path.write_text(
        "endpoint: http://127.0.0.1:11434/v1\n"
        "roles:\n"
        "  coordinator:\n"
        "    model: coord-m\n"
        "  implementer:\n"
        "    model: impl-m\n"
        "  reviewer:\n"
        "    model: rev-m\n",
        encoding="utf-8",
    )
    paths = resolve_gatekeep_paths(tmp_path, tmp_path / "state")
    project = RegisteredProject(
        project_id="gk-testmsg",
        alias="testmsg",
        path=str(repo),
        fingerprint="fp",
    )
    state_file = paths.projects_dir / project.project_id / "state.json"
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "state": "RED",
                "task_id": "T001",
                "phase": "Phase1",
                "round": 1,
                "criteria": ["AC-1"],
                "worktree": str(repo),
                "last_failure": {
                    "stage": "RED",
                    "error": "skipped test failure marker",
                },
            }
        ),
        encoding="utf-8",
    )
    runtime = ProductionRuntime(
        project=project,
        paths=paths,
        config=load_config(config_path),
    )

    session = runtime._model_session(
        role="Implementer",
        state=TaskState.RED,
        mode="red",
    )

    assert [m["role"] for m in session.messages] == ["system", "user"]
    system_text = str(session.messages[0]["content"])
    assert "You are the Implementer in Gatekeep" in system_text
    assert "Stage: RED." in system_text
    assert "skipped test failure marker" in system_text

    reviewer_session = runtime._model_session(
        role="Reviewer",
        state=TaskState.REVIEW,
        mode="review",
    )
    assert [m["role"] for m in reviewer_session.messages] == ["system", "user"]
    reviewer_system = str(reviewer_session.messages[0]["content"])
    assert reviewer_system.count("You are the Reviewer in Gatekeep") == 1
