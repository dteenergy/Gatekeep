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
