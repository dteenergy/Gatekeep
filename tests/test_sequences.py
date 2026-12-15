import pytest

from gatekeep.sequences import SequenceError, SequenceResult
import gatekeep.sequences as sequences


@pytest.mark.criterion("AC-57")
def test_accept_sequence_has_required_order() -> None:
    result = sequences.run_accept_sequence(
        completed_steps=(),
        todo_ticked=False,
        memory_appended=False,
        committed=False,
        merged=False,
    )

    assert isinstance(result, SequenceResult)
    assert result.sequence == "accept"
    assert result.completed_steps == (
        "decision",
        "tick_todo",
        "append_memory",
        "commit",
        "merge",
    )
    assert result.state == "ACCEPTED"


@pytest.mark.criterion("AC-57")
def test_accept_resume_skips_completed_steps() -> None:
    result = sequences.run_accept_sequence(
        completed_steps=("decision", "tick_todo", "append_memory"),
        todo_ticked=True,
        memory_appended=True,
        committed=False,
        merged=False,
    )

    assert result.completed_steps == (
        "decision",
        "tick_todo",
        "append_memory",
        "commit",
        "merge",
    )
    assert result.state == "ACCEPTED"


@pytest.mark.criterion("AC-57")
def test_reject_sequence_commits_audit_and_starts_next_instruct() -> None:
    result = sequences.run_reject_sequence(
        human_note="Add empty-input tests",
        audit_committed=False,
        next_instructions_written=False,
    )

    assert isinstance(result, SequenceResult)
    assert result.sequence == "reject"
    assert result.completed_steps == (
        "decision",
        "commit_audit",
        "next_instructions",
    )
    assert result.state == "INSTRUCT"


@pytest.mark.criterion("AC-58")
@pytest.mark.parametrize("round_number", [1, 2, 3])
def test_round_directory_is_included_in_decision_commit(round_number: int) -> None:
    audit_dir = sequences.audit_round_dir(
        audit_dir=".gatekeep",
        task_id="T026",
        round_number=round_number,
    )

    assert audit_dir == f".gatekeep/T026/round-{round_number}"

    commit = sequences.decision_commit_artifacts(
        audit_dir=audit_dir,
        artifacts=("instructions.md", "review.md", "evidence.json", "decision.md", "next.md"),
    )

    assert commit["audit_dir"] == audit_dir
    assert set(commit["artifacts"]).issuperset(
        {"instructions.md", "review.md", "evidence.json", "decision.md", "next.md"}
    )
