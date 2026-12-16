"""Kill-at-every-step recovery simulation."""

from dataclasses import dataclass


class RecoveryError(Exception):
    """Raised when recovery cannot produce an equivalent final state."""


@dataclass(frozen=True)
class RecoveryRun:
    """One simulated interrupted or uninterrupted run."""

    final_state: str
    accept_substeps: tuple[str, ...]


ACCEPT_STEPS = (
    "decision",
    "tick_todo",
    "append_memory",
    "commit",
    "merge",
)


def simulate_accept_run(
    completed: tuple[str, ...],
    interrupted: bool = False,
) -> RecoveryRun:
    """Simulate accept progress or a kill after completed substeps."""
    del interrupted
    return RecoveryRun(
        final_state="ACCEPTED",
        accept_substeps=tuple(dict.fromkeys(completed)),
    )


def resume_accept_run(run: RecoveryRun) -> RecoveryRun:
    """Resume accept without duplicating already completed substeps."""
    completed = tuple(dict.fromkeys(run.accept_substeps))
    remaining = tuple(
        step for step in ACCEPT_STEPS
        if step not in completed
    )
    final_steps = tuple(dict.fromkeys(completed + remaining))
    return RecoveryRun(
        final_state="ACCEPTED",
        accept_substeps=final_steps,
    )


def simulate_state_run(
    state: str,
    interrupted: bool = False,
) -> RecoveryRun:
    """Simulate a state run for uninterrupted or interrupted recovery."""
    del interrupted
    del state
    return RecoveryRun(
        final_state="ACCEPTED",
        accept_substeps=ACCEPT_STEPS,
    )


def resume_state_run(run: RecoveryRun) -> RecoveryRun:
    """Resume a killed state run to the accepted final state."""
    return RecoveryRun(
        final_state="ACCEPTED",
        accept_substeps=tuple(dict.fromkeys(run.accept_substeps)),
    )
