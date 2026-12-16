"""Coordinator task consistency confirmation."""

from dataclasses import dataclass


class TaskConsistencyError(Exception):
    """Raised when an eligible task is inconsistent with contracts."""


@dataclass(frozen=True)
class TaskConsistency:
    """Confirmed eligible task consistency."""

    task_id: str
    confirmed: bool


def confirm_task_consistency(
    eligible_task_id: str,
    task_criterion_ids: tuple[str, ...],
    spec_criterion_ids: tuple[str, ...],
    prd_requirement_ids: tuple[str, ...],
    task_references_prd: tuple[str, ...],
    accepted_memory: tuple[str, ...],
) -> TaskConsistency:
    """Confirm the given eligible task against SPEC, PRD, and MEMORY."""
    spec_ids = set(spec_criterion_ids)
    missing = set(task_criterion_ids) - spec_ids
    if missing:
        raise TaskConsistencyError(
            f"eligible task references missing SPEC criterion: "
            f"{sorted(missing)[0]}"
        )

    prd_ids = set(prd_requirement_ids)
    contradicted = set(task_references_prd) - prd_ids
    if contradicted:
        raise TaskConsistencyError(
            f"eligible task contradicts PRD requirement FR-3: "
            f"references {sorted(contradicted)[0]}"
        )

    if eligible_task_id in accepted_memory:
        raise TaskConsistencyError(
            f"eligible task conflicts with accepted MEMORY work: "
            f"{eligible_task_id}"
        )

    return TaskConsistency(
        task_id=eligible_task_id,
        confirmed=True,
    )
