"""Checkpoint ref creation and protection."""

from dataclasses import dataclass


class CheckpointError(Exception):
    """Raised when a checkpoint ref is invalid."""


@dataclass(frozen=True)
class CheckpointRef:
    """A Gatekeep-only checkpoint ref."""

    task_id: str
    round_number: int
    stage: str

    @property
    def ref_name(self) -> str:
        """Return the full refs/gatekeep checkpoint name."""
        return (
            f"refs/gatekeep/{self.task_id}/"
            f"r{self.round_number}/{self.stage}"
        )


CHECKPOINT_STAGES = {
    "INSTRUCT",
    "RED_VERIFY",
    "GREEN_VERIFY",
    "REVIEW_VALIDATE",
}


def validate_checkpoint(checkpoint: CheckpointRef) -> None:
    """Validate one checkpoint ref stage."""
    if checkpoint.stage not in CHECKPOINT_STAGES:
        raise CheckpointError(
            f"invalid checkpoint stage: {checkpoint.stage}"
        )
    if checkpoint.round_number < 1:
        raise CheckpointError(
            "checkpoint round_number must be positive"
        )


def create_checkpoint_record(
    checkpoint: CheckpointRef,
    commit_id: str,
    push: bool,
) -> dict[str, object]:
    """Create a no-history, no-push checkpoint record."""
    validate_checkpoint(checkpoint)
    if push:
        raise CheckpointError(
            "checkpoint refs cannot be pushed"
        )
    if not commit_id:
        raise CheckpointError(
            "checkpoint commit_id cannot be empty"
        )
    return {
        "ref": checkpoint.ref_name,
        "commit_id": commit_id,
        "branch_history": False,
        "pushed": False,
    }
