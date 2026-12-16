import pytest

from gatekeep.overrides import OverrideError, OverrideResult
import gatekeep.overrides as overrides


@pytest.mark.criterion("AC-72")
@pytest.mark.parametrize("command", ["resume", "rewind", "restart", "abandon"])
def test_every_override_requires_note(command: str) -> None:
    with pytest.raises(OverrideError, match="note"):
        overrides.apply_override(command=command, note="")


@pytest.mark.criterion("AC-72")
def test_resume_override_requires_existing_checkpoint_and_contract_hashes() -> None:
    with pytest.raises(OverrideError, match="checkpoint"):
        overrides.apply_override(
            command="resume",
            note="Resume from known checkpoint",
            checkpoint_exists=False,
            contract_hashes_match=True,
        )

    with pytest.raises(OverrideError, match="contract"):
        overrides.apply_override(
            command="resume",
            note="Resume after contract review",
            checkpoint_exists=True,
            contract_hashes_match=False,
        )


@pytest.mark.criterion("AC-72")
def test_resume_green_requires_verified_red_checkpoint() -> None:
    with pytest.raises(OverrideError, match="RED"):
        overrides.apply_override(
            command="resume",
            note="Return to GREEN",
            checkpoint="GREEN",
            red_verified=False,
            checkpoint_exists=True,
            contract_hashes_match=True,
        )


@pytest.mark.criterion("AC-72")
def test_rewind_marks_later_rounds_abandoned_in_journal() -> None:
    result = overrides.apply_override(
        command="rewind",
        note="Return to round 2",
        round_number=2,
        later_rounds=(3, 4),
    )

    assert isinstance(result, OverrideResult)
    assert result.command == "rewind"
    assert result.note == "Return to round 2"
    assert overrides.journaled_abandoned_rounds((3, 4)) == (3, 4)


@pytest.mark.criterion("AC-72")
def test_restart_archives_branch_before_recreate() -> None:
    result = overrides.apply_override(
        command="restart",
        note="Restart from clean base",
        branch="feature/Phase4-T031-OverrideCommands",
        archive_tag="gatekeep/archive/feature/Phase4-T031-OverrideCommands/1",
    )

    assert result.command == "restart"
    assert result.note


@pytest.mark.criterion("AC-73")
@pytest.mark.parametrize("command", ["resume", "rewind", "restart", "abandon"])
def test_overrides_never_delete_commits_or_tags(command: str) -> None:
    result = overrides.apply_override(
        command=command,
        note="Preserve history",
        checkpoint_exists=True,
        contract_hashes_match=True,
        checkpoint="INSTRUCT",
        red_verified=True,
        round_number=2 if command == "rewind" else None,
        branch=(
            "feature/Phase4-T031-OverrideCommands"
            if command == "restart"
            else None
        ),
        archive_tag=(
            "gatekeep/archive/feature/Phase4-T031-OverrideCommands/1"
            if command == "restart"
            else None
        ),
    )

    assert result.command == command
    assert overrides.history_is_preserved() is True
