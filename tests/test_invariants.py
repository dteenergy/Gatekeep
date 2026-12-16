from pathlib import Path

import pytest

from gatekeep.acceptance import AcceptanceRecordError, tick_todo
from gatekeep.cli import GateSummaryError, accept_round, reject_round
from gatekeep.merge import MergeError, merge_fast_forward
from gatekeep.overrides import OverrideError, apply_override
from gatekeep.review import ReviewReportError, validate_review_report
from gatekeep.runner import TestRunner
from gatekeep.safety import PathSafetyError, reject_contract_write
from gatekeep.verifiers import VerificationError, verify_green, verify_red


@pytest.mark.criterion("AC-75")
def test_inv1_red_must_precede_implementation(tmp_path: Path) -> None:
    test_file = tmp_path / "tests" / "test_feature.py"
    test_file.parent.mkdir()
    test_file.write_text("def test_feature():\n    assert True\n", encoding="utf-8")

    with pytest.raises(VerificationError):
        verify_red(
            changed_paths=("src/feature.py",),
            test_paths=("tests/**",),
            new_tests=("tests/test_feature.py",),
            collected=True,
            failure_types={"tests/test_feature.py": "assertion"},
            preexisting_tests_passed=True,
            criterion_tests={"AC-37": ("tests/test_feature.py",)},
            packet_criteria=("AC-37",),
            touched_test_files=(test_file,),
        )


@pytest.mark.criterion("AC-75")
def test_inv2_model_claim_cannot_be_verdict_evidence() -> None:
    runner = TestRunner()
    claimed = runner.record_result(
        passed=True,
        junit_xml="claimed.xml",
        source="implementer",
    )

    assert runner.may_be_used_for_verdict(claimed) is False


@pytest.mark.criterion("AC-75")
def test_inv3_model_cannot_write_contract(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()

    with pytest.raises(PathSafetyError, match="contract"):
        reject_contract_write(repo, "SPEC.md")


@pytest.mark.criterion("AC-75")
def test_inv4_todo_and_memory_changes_require_accepting(tmp_path: Path) -> None:
    todo = tmp_path / "TODO.md"
    todo.write_text("- [ ] T045 Invariants — AC-75\n", encoding="utf-8")

    with pytest.raises(AcceptanceRecordError, match="ACCEPTING"):
        tick_todo(todo, "T045", "GREEN_VERIFY")


@pytest.mark.criterion("AC-75")
def test_inv5_commit_before_gate_and_trailer_are_rejected() -> None:
    with pytest.raises(GateSummaryError, match="GATE"):
        accept_round("app", "GREEN_VERIFY")


@pytest.mark.criterion("AC-75")
def test_inv6_non_fast_forward_or_conflict_is_rejected() -> None:
    with pytest.raises(MergeError, match="fast-forward"):
        merge_fast_forward("main", "feature/T045", False, False)
    with pytest.raises(MergeError, match="conflict"):
        merge_fast_forward("main", "feature/T045", True, True)


@pytest.mark.criterion("AC-75")
def test_inv7_override_without_note_or_history_deletion_is_rejected() -> None:
    with pytest.raises(OverrideError, match="note"):
        apply_override(command="restart", note="", branch="feature/T045", archive_tag="gatekeep/archive/T045/1")


@pytest.mark.criterion("AC-75")
def test_inv8_unjustified_score_is_rejected() -> None:
    with pytest.raises(ReviewReportError, match="justification"):
        validate_review_report(
            task_id="T045",
            round=1,
            rubric=(
                {
                    "dimension": "coverage",
                    "score": 90,
                    "justification": " ",
                    "refs": ("AC-75",),
                },
            ),
            overall_score=90,
            overall_justification="Justified",
            overall_refs=("AC-75",),
            findings=(),
            verdict="pass",
            min_score=80,
        )
