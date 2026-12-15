import pytest

from gatekeep.engine import EngineError, ScriptedFakeModel, TaskEngine, TaskState


@pytest.mark.criterion("AC-34")
@pytest.mark.parametrize("source", ["Coordinator", "Implementer", "Reviewer"])
def test_spec_question_moves_to_blocked(tmp_path, source: str) -> None:
    engine = TaskEngine(
        state_file=tmp_path / "state.json",
        model=ScriptedFakeModel([]),
        state=TaskState.RED,
    )

    engine.raise_spec_question(
        source=source,
        criterion_ids=("AC-31",),
        question="Does empty input return an error?",
        evidence="SPEC.md has no empty-input rule",
        proposals=(),
    )

    assert engine.state == TaskState.BLOCKED
    assert engine.blocked_deliverable["question"] == "Does empty input return an error?"
    assert engine.blocked_deliverable["evidence"].startswith("SPEC.md")


@pytest.mark.criterion("AC-34")
def test_blocked_deliverable_includes_proposals(tmp_path) -> None:
    engine = TaskEngine(
        state_file=tmp_path / "state.json",
        model=ScriptedFakeModel([]),
        state=TaskState.GREEN,
    )

    engine.raise_spec_question(
        source="Reviewer",
        criterion_ids=("AC-32",),
        question="Clarify behavior",
        evidence="Review evidence",
        proposals=("Add AC-33",),
    )

    assert engine.blocked_deliverable["proposals"] == ("Add AC-33",)


@pytest.mark.criterion("AC-35")
def test_blocked_task_cannot_advance_without_resume(tmp_path) -> None:
    engine = TaskEngine(
        state_file=tmp_path / "state.json",
        model=ScriptedFakeModel([]),
        state=TaskState.BLOCKED,
    )

    with pytest.raises(EngineError, match="resume"):
        engine.advance("resume")

    assert engine.state == TaskState.BLOCKED


@pytest.mark.criterion("AC-35")
def test_resume_from_blocked_moves_to_await_contracts(tmp_path) -> None:
    engine = TaskEngine(
        state_file=tmp_path / "state.json",
        model=ScriptedFakeModel([]),
        state=TaskState.BLOCKED,
    )

    engine.resume()

    assert engine.state == TaskState.AWAIT_CONTRACTS
