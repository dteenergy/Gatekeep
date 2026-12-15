"""Acceptance mutations for TODO.md and MEMORY.md."""

from dataclasses import dataclass
from pathlib import Path
import re


class AcceptanceRecordError(Exception):
    """Raised when an acceptance mutation is invalid."""


@dataclass(frozen=True)
class TodoTickResult:
    """Result of ticking one TODO task line."""

    changed: bool
    original_text: str
    updated_text: str


def tick_todo(
    todo_file: Path,
    task_id: str,
    state: str,
) -> TodoTickResult:
    """Tick exactly one unchecked TODO task line in ACCEPTING."""
    if state != "ACCEPTING":
        raise AcceptanceRecordError(
            "TODO tick is allowed only in ACCEPTING"
        )

    todo_path = Path(todo_file)
    original_text = todo_path.read_text(encoding="utf-8")
    line_pattern = rf"^- \[ \] {re.escape(task_id)}(?:\s|$)"
    matches = [
        index
        for index, line in enumerate(original_text.splitlines(keepends=True))
        if re.match(line_pattern, line)
    ]
    if len(matches) != 1:
        raise AcceptanceRecordError(
            f"TODO tick requires exactly one matching task line for {task_id}"
        )

    lines = original_text.splitlines(keepends=True)
    line_index = matches[0]
    lines[line_index] = lines[line_index].replace("- [ ]", "- [x]", 1)
    updated_text = "".join(lines)
    todo_path.write_text(updated_text, encoding="utf-8")

    return TodoTickResult(
        changed=True,
        original_text=original_text,
        updated_text=updated_text,
    )


def append_memory_entry(
    memory_file: Path,
    state: str,
    entry: str,
    task_id: str,
    criterion_ids: tuple[str, ...],
    existing_commits: tuple[str, ...],
) -> None:
    """Append a validated accepted-task entry to MEMORY.md."""
    if state != "ACCEPTING":
        raise AcceptanceRecordError(
            "MEMORY append is allowed only in ACCEPTING"
        )

    if f"## {task_id}" not in entry:
        raise AcceptanceRecordError(
            f"MEMORY entry does not cite current task {task_id}"
        )

    imported_criteria = set(re.findall(r"AC-[0-9]+", entry))
    unknown_criteria = imported_criteria - set(criterion_ids)
    if unknown_criteria:
        raise AcceptanceRecordError(
            f"MEMORY entry cites unknown criterion: "
            f"{sorted(unknown_criteria)[0]}"
        )

    commit_tokens = set(re.findall(r"[0-9a-fA-F]{7,40}", entry))
    unknown_commits = commit_tokens - set(existing_commits)
    if unknown_commits:
        raise AcceptanceRecordError(
            f"MEMORY entry cites unknown commit: "
            f"{sorted(unknown_commits)[0]}"
        )

    memory_path = Path(memory_file)
    with memory_path.open("ab") as memory_stream:
        memory_stream.write(entry.encode("utf-8"))
