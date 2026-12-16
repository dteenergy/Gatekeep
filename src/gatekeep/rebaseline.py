"""Contract rebaseline trigger, human commit, and criterion diff."""

from dataclasses import dataclass
import hashlib
from typing import Mapping


class RebaselineError(Exception):
    """Raised when contract rebaseline cannot proceed."""


@dataclass(frozen=True)
class ContractDiff:
    """Criterion-level contract differences."""

    criteria: dict[str, dict[str, str]]
    todo_changes: dict[str, dict[str, object]]


def _text_hash(text: str) -> str:
    """Hash criterion or TODO text deterministically."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def check_rebaseline(
    blocked: bool,
    recorded_hashes: Mapping[str, str],
    current_hashes: Mapping[str, str],
    note: str | None,
) -> bool:
    """Determine whether resume enters REBASELINE."""
    if not blocked:
        raise RebaselineError("rebaseline trigger requires a BLOCKED task")

    contract_changed = any(
        recorded_hashes.get(name) != current_hashes.get(name)
        for name in set(recorded_hashes) | set(current_hashes)
    )
    if contract_changed:
        return True
    if not note or not note.strip():
        raise RebaselineError(
            "resume requires --note when no contract changed"
        )
    return False


def human_contract_commit(
    task_id: str,
    human_author: str,
    changed_contracts: tuple[str, ...],
) -> dict[str, object]:
    """Build human-authored contract commit metadata."""
    if not human_author.strip():
        raise RebaselineError("human author is required")
    return {
        "author": human_author,
        "message": f"contracts: human revision for {task_id}",
        "changed_contracts": tuple(changed_contracts),
    }


def compute_contract_diff(
    old_criteria: Mapping[str, str],
    new_criteria: Mapping[str, str],
    old_todo: str,
    new_todo: str,
    task_id: str,
) -> ContractDiff:
    """Compute criterion and current-task TODO differences."""
    criteria: dict[str, dict[str, str]] = {}
    all_ids = set(old_criteria) | set(new_criteria)

    for criterion_id in sorted(all_ids):
        old_text = old_criteria.get(criterion_id)
        new_text = new_criteria.get(criterion_id)
        if old_text is None:
            status = "added"
        elif new_text is None:
            status = "removed"
        elif old_text == new_text:
            status = "unchanged"
        else:
            status = "changed"
        criteria[criterion_id] = {
            "status": status,
            "old_hash": _text_hash(old_text) if old_text is not None else "",
            "new_hash": _text_hash(new_text) if new_text is not None else "",
        }

    old_task_line = next(
        (
            line
            for line in old_todo.splitlines()
            if task_id in line
        ),
        "",
    )
    new_task_line = next(
        (
            line
            for line in new_todo.splitlines()
            if task_id in line
        ),
        "",
    )
    todo_changes = {
        task_id: {
            "changed": old_task_line != new_task_line,
            "old": old_task_line,
            "new": new_task_line,
        }
    }
    return ContractDiff(
        criteria=criteria,
        todo_changes=todo_changes,
    )
