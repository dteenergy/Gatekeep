"""Resume validation and interrupted-step rerun behavior."""

from dataclasses import dataclass


class ResumeError(Exception):
    """Raised when resume safety checks prevent continuation."""


@dataclass(frozen=True)
class ResumeResult:
    """Result of resume validation."""

    state: str
    checkpoint: str
    rebaseline: bool = False
    dirty_action: str | None = None


def validate_resume(
    fingerprint_matches: bool,
    branch_head_matches: bool,
    working_tree_dirty: bool,
    contracts_changed: bool,
    checkpoint: str,
    dirty_action: str | None = None,
) -> ResumeResult:
    """Apply resume safety checks in their required order."""
    if not fingerprint_matches:
        raise ResumeError(
            "resume refused: repository fingerprint mismatch"
        )
    if not branch_head_matches:
        raise ResumeError(
            "resume refused: branch head mismatch"
        )
    if working_tree_dirty:
        if dirty_action not in {"keep", "discard"}:
            raise ResumeError(
                "resume requires human choice for dirty working tree"
            )
    if contracts_changed:
        return ResumeResult(
            state="REBASELINE",
            checkpoint=checkpoint,
            rebaseline=True,
            dirty_action=dirty_action,
        )
    return ResumeResult(
        state="RESUME",
        checkpoint=checkpoint,
        rebaseline=False,
        dirty_action=dirty_action,
    )


def rerun_interrupted_step(
    checkpoint: str,
    partial_output: str,
) -> dict[str, object]:
    """Rerun from a checkpoint after discarding partial model output."""
    return {
        "checkpoint": checkpoint,
        "rerun": True,
        "partial_output_discarded": True,
        "shown_to_human": partial_output,
    }
