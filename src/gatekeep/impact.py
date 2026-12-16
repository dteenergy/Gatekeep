"""Rebaseline impact reports and selective freeze handling."""

from dataclasses import dataclass


class ImpactError(Exception):
    """Raised when an impact report or supersession result is invalid."""


@dataclass(frozen=True)
class ImpactReport:
    """Validated rebaseline impact report."""

    task_id: str
    in_scope: tuple[str, ...]
    restart_stage: str
    affected_accepted_tasks: tuple[str, ...]


@dataclass(frozen=True)
class UnfreezeResult:
    """Remaining and released frozen test sets."""

    remaining_frozen: tuple[str, ...]
    unfrozen: tuple[str, ...]


def build_impact_report(
    task_id: str,
    contract_diff: dict[str, dict[str, str]],
    new_spec_criteria: tuple[str, ...],
    restart_stage: str,
    affected_accepted_tasks: tuple[str, ...] = (),
    accounted_criteria: tuple[str, ...] | None = None,
    earliest_required_stage: str | None = None,
) -> ImpactReport:
    """Build a complete impact report and validate its restart stage."""
    diff_ids = set(contract_diff)
    accounted = (
        set(accounted_criteria)
        if accounted_criteria is not None
        else diff_ids
    )
    missing = diff_ids - accounted
    if missing:
        raise ImpactError(
            f"contract diff criterion not accounted for: "
            f"{sorted(missing)[0]}"
        )

    new_spec = set(new_spec_criteria)
    nonexistent = diff_ids - new_spec
    nonexistent = {
        criterion
        for criterion in nonexistent
        if contract_diff[criterion]["status"] not in {"removed"}
    }
    if nonexistent:
        raise ImpactError(
            f"impact report cites nonexistent criterion: "
            f"{sorted(nonexistent)[0]}"
        )

    if earliest_required_stage is not None and restart_stage != earliest_required_stage:
        raise ImpactError(
            f"restart_stage is not the earliest required stage"
        )
    if restart_stage not in {"RED", "GREEN", "INSTRUCT"}:
        raise ImpactError(f"invalid restart_stage: {restart_stage}")

    return ImpactReport(
        task_id=task_id,
        in_scope=tuple(sorted(diff_ids)),
        restart_stage=restart_stage,
        affected_accepted_tasks=tuple(affected_accepted_tasks),
    )


def apply_selective_unfreeze(
    frozen_tests: dict[str, dict[str, str]],
    contract_diff: dict[str, dict[str, str]],
) -> UnfreezeResult:
    """Release only tests tagged with changed or removed criteria."""
    affected = {
        criterion
        for criterion, change in contract_diff.items()
        if change["status"] in {"changed", "removed"}
    }
    remaining: list[str] = []
    unfrozen: list[str] = []
    for test_id, metadata in frozen_tests.items():
        if metadata["criterion"] in affected:
            unfrozen.append(test_id)
        else:
            remaining.append(test_id)
    return UnfreezeResult(
        remaining_frozen=tuple(sorted(remaining)),
        unfrozen=tuple(sorted(unfrozen)),
    )


def continue_rebaseline(
    contract_diff_present: bool,
    impact_report_present: bool,
    human_confirmation: bool,
) -> bool:
    """Continue rebaseline without a mid-task confirmation."""
    del human_confirmation
    return contract_diff_present and impact_report_present


def superseded_task(
    task_id: str,
    current_task_ids: tuple[str, ...],
) -> dict[str, object]:
    """Mark a task SUPERSEDED with a final commit and no merge."""
    return {
        "task_id": task_id,
        "state": "SUPERSEDED" if task_id not in current_task_ids else "ACTIVE",
        "final_commit": task_id not in current_task_ids,
        "merge": False,
    }
