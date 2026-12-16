import pytest

from gatekeep.impact import ImpactError, ImpactReport
import gatekeep.impact as impact


@pytest.mark.criterion("AC-62")
def test_valid_impact_report_accounts_for_every_diff_criterion() -> None:
    report = impact.build_impact_report(
        task_id="T033",
        contract_diff={
            "AC-31": {"status": "unchanged"},
            "AC-32": {"status": "changed"},
            "AC-33": {"status": "removed"},
        },
        new_spec_criteria=("AC-31", "AC-32"),
        restart_stage="RED",
        affected_accepted_tasks=("T009",),
    )

    assert isinstance(report, ImpactReport)
    assert report.task_id == "T033"
    assert set(report.in_scope) == {"AC-31", "AC-32", "AC-33"}


@pytest.mark.criterion("AC-62")
def test_missing_diff_criterion_makes_report_invalid() -> None:
    with pytest.raises(ImpactError, match="AC-33"):
        impact.build_impact_report(
            task_id="T033",
            contract_diff={
                "AC-31": {"status": "unchanged"},
                "AC-32": {"status": "changed"},
                "AC-33": {"status": "removed"},
            },
            accounted_criteria=("AC-31", "AC-32"),
            new_spec_criteria=("AC-31", "AC-32"),
            restart_stage="RED",
        )


@pytest.mark.criterion("AC-62")
def test_restart_stage_must_be_earliest_required_stage() -> None:
    with pytest.raises(ImpactError, match="earliest"):
        impact.build_impact_report(
            task_id="T033",
            contract_diff={"AC-31": {"status": "changed"}},
            new_spec_criteria=("AC-31",),
            restart_stage="GREEN",
            earliest_required_stage="RED",
        )


@pytest.mark.criterion("AC-63")
def test_selective_unfreeze_releases_changed_or_removed_only() -> None:
    frozen = {
        "tests/test_a.py": {"criterion": "AC-31", "hash": "a"},
        "tests/test_b.py": {"criterion": "AC-32", "hash": "b"},
        "tests/test_c.py": {"criterion": "AC-33", "hash": "c"},
    }
    contract_diff = {
        "AC-31": {"status": "unchanged"},
        "AC-32": {"status": "changed"},
        "AC-33": {"status": "removed"},
    }

    result = impact.apply_selective_unfreeze(frozen, contract_diff)

    assert "tests/test_a.py" in result.remaining_frozen
    assert "tests/test_b.py" in result.unfrozen
    assert "tests/test_c.py" in result.unfrozen


@pytest.mark.criterion("AC-64")
def test_rebaseline_continues_without_confirmation() -> None:
    result = impact.continue_rebaseline(
        contract_diff_present=True,
        impact_report_present=True,
        human_confirmation=False,
    )

    assert result is True


@pytest.mark.criterion("AC-65")
def test_missing_current_task_id_marks_superseded_and_no_merge() -> None:
    result = impact.superseded_task(
        task_id="T033",
        current_task_ids=("T009", "T012"),
    )

    assert result["state"] == "SUPERSEDED"
    assert result["final_commit"] is True
    assert result["merge"] is False
