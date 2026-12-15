import pytest

from gatekeep.checkpoints import CheckpointError, CheckpointRef
import gatekeep.checkpoints as checkpoints


@pytest.mark.criterion("AC-67")
@pytest.mark.parametrize(
    "stage",
    ["INSTRUCT", "RED_VERIFY", "GREEN_VERIFY", "REVIEW_VALIDATE"],
)
def test_checkpoint_ref_has_exact_gatekeep_format(stage: str) -> None:
    checkpoint = CheckpointRef(task_id="T028", round_number=2, stage=stage)

    assert checkpoint.ref_name == f"refs/gatekeep/T028/r2/{stage}"


@pytest.mark.criterion("AC-67")
def test_invalid_checkpoint_stage_is_rejected() -> None:
    checkpoint = CheckpointRef(task_id="T028", round_number=1, stage="RED")

    with pytest.raises(CheckpointError, match="stage"):
        checkpoints.validate_checkpoint(checkpoint)


@pytest.mark.criterion("AC-67")
def test_checkpoint_ref_does_not_enter_branch_history() -> None:
    checkpoint = CheckpointRef(
        task_id="T028",
        round_number=1,
        stage="INSTRUCT",
    )

    record = checkpoints.create_checkpoint_record(
        checkpoint=checkpoint,
        commit_id="abc123",
        push=False,
    )

    assert record["branch_history"] is False
    assert record["pushed"] is False


@pytest.mark.criterion("AC-67")
def test_checkpoint_ref_cannot_be_pushed() -> None:
    checkpoint = CheckpointRef(
        task_id="T028",
        round_number=1,
        stage="GREEN_VERIFY",
    )

    with pytest.raises(CheckpointError, match="push"):
        checkpoints.create_checkpoint_record(
            checkpoint=checkpoint,
            commit_id="abc123",
            push=True,
        )
