import pytest

from gatekeep.cli import GateSummaryError, gate_summary, reject_round, accept_round


@pytest.mark.criterion("AC-81")
def test_gate_summary_is_in_required_order_and_full_available() -> None:
    summary = gate_summary(
        task_id="T044",
        round_number=1,
        branch="feature/Phase6-T044-CliGateSummary",
        models_used=("coordinator", "implementer", "reviewer"),
        criteria=("AC-81", "AC-82", "AC-83"),
        red_green_results=("RED: pass", "GREEN: pass"),
        diff_summary={"files": 2, "added": 20, "removed": 3},
        review={"score": 90, "justification": "All criteria met", "findings": []},
        loop_counts={"red": 1, "green": 1, "review": 1},
        open_proposals=(),
        rebaseline=None,
    )

    text = str(summary)
    assert text.index("Task") < text.index("Criteria")
    assert text.index("Criteria") < text.index("Diff")
    assert text.index("Diff") < text.index("Review")
    assert text.index("Review") < text.index("Loop")
    assert text.index("Loop") < text.index("Proposals")
    assert "show --full" in summary.full_hint


@pytest.mark.criterion("AC-81")
def test_gate_summary_fits_standard_page_for_bounded_task() -> None:
    summary = gate_summary(
        task_id="T044",
        round_number=1,
        branch="feature/Phase6-T044-CliGateSummary",
        models_used=("coordinator", "implementer", "reviewer"),
        criteria=tuple(f"AC-{n}" for n in range(81, 86)),
        red_green_results=("RED: pass", "GREEN: pass"),
        diff_summary={"files": 5, "added": 100, "removed": 20},
        review={"score": 85, "justification": "Meets scope", "findings": []},
        loop_counts={"red": 1, "green": 1, "review": 1},
        open_proposals=(),
        rebaseline=None,
    )

    assert summary.line_count <= 24


@pytest.mark.criterion("AC-82")
def test_reject_without_note_is_refused() -> None:
    with pytest.raises(GateSummaryError, match="note"):
        reject_round(alias="app", state="GATE", note=None)


@pytest.mark.criterion("AC-83")
@pytest.mark.parametrize(
    ("command", "state"),
    [
        ("accept", "GREEN_VERIFY"),
        ("reject", "REVIEW"),
    ],
)
def test_accept_reject_requires_gate_state(command: str, state: str) -> None:
    with pytest.raises(GateSummaryError, match="GATE"):
        if command == "accept":
            accept_round(alias="app", state=state)
        else:
            reject_round(alias="app", state=state, note="Rework needed")
