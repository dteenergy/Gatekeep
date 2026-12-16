import pytest

from gatekeep.task_consistency import (
    TaskConsistency,
    TaskConsistencyError,
)
import gatekeep.task_consistency as task_consistency


@pytest.mark.criterion("AC-12")
def test_confirmed_task_matches_spec_prd_and_memory() -> None:
    result = task_consistency.confirm_task_consistency(
        eligible_task_id="T039",
        task_criterion_ids=("AC-12",),
        spec_criterion_ids=("AC-12",),
        prd_requirement_ids=("FR-3",),
        task_references_prd=("FR-3",),
        accepted_memory=("T038",),
    )

    assert isinstance(result, TaskConsistency)
    assert result.task_id == "T039"
    assert result.confirmed is True


@pytest.mark.criterion("AC-12")
def test_missing_spec_criterion_rejects_task() -> None:
    with pytest.raises(TaskConsistencyError, match="AC-99"):
        task_consistency.confirm_task_consistency(
            eligible_task_id="T039",
            task_criterion_ids=("AC-99",),
            spec_criterion_ids=("AC-12",),
            prd_requirement_ids=("FR-3",),
            task_references_prd=("FR-3",),
            accepted_memory=(),
        )


@pytest.mark.criterion("AC-12")
def test_prd_contradiction_rejects_task() -> None:
    with pytest.raises(TaskConsistencyError, match="FR-3"):
        task_consistency.confirm_task_consistency(
            eligible_task_id="T039",
            task_criterion_ids=("AC-12",),
            spec_criterion_ids=("AC-12",),
            prd_requirement_ids=("FR-3",),
            task_references_prd=("FR-99",),
            accepted_memory=(),
        )


@pytest.mark.criterion("AC-12")
def test_accepted_memory_conflict_rejects_task() -> None:
    with pytest.raises(TaskConsistencyError, match="MEMORY"):
        task_consistency.confirm_task_consistency(
            eligible_task_id="T039",
            task_criterion_ids=("AC-12",),
            spec_criterion_ids=("AC-12",),
            prd_requirement_ids=("FR-3",),
            task_references_prd=("FR-3",),
            accepted_memory=("T039",),
        )


@pytest.mark.criterion("AC-12")
def test_confirmation_never_selects_a_different_task() -> None:
    result = task_consistency.confirm_task_consistency(
        eligible_task_id="T039",
        task_criterion_ids=("AC-12",),
        spec_criterion_ids=("AC-12",),
        prd_requirement_ids=("FR-3",),
        task_references_prd=("FR-3",),
        accepted_memory=("T038",),
    )

    assert result.task_id == "T039"
