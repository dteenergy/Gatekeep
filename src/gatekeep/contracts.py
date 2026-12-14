"""Contract parsing for Gatekeep target repositories."""

from pathlib import Path
import re
from dataclasses import dataclass


class ContractParseError(Exception):
    """Raised when a contract cannot be parsed."""


@dataclass(frozen=True)
class TodoTask:
    """One task parsed from TODO.md."""

    task_id: str
    phase: str
    title: str
    checked: bool
    criterion_ids: tuple[str, ...]
    dependencies: tuple[str, ...]
    eligible: bool = True


def parse_spec_criteria(
    spec_path: Path,
    criterion_pattern: str = r"AC-[0-9]+",
) -> dict[str, str]:
    """Extract acceptance criteria from a SPEC document."""
    if not spec_path.is_file():
        raise ContractParseError(f"SPEC file not found: {spec_path}")

    try:
        with spec_path.open("r", encoding="utf-8") as spec_file:
            text = spec_file.read()
    except OSError as error:
        raise ContractParseError(
            f"cannot read SPEC file {spec_path}: {error}"
        ) from error

    try:
        criterion_regex = re.compile(criterion_pattern)
    except re.error as error:
        raise ContractParseError(
            f"invalid criterion pattern {criterion_pattern!r}: {error}"
        ) from error

    matches = list(criterion_regex.finditer(text))
    criteria: dict[str, str] = {}

    for index, match in enumerate(matches):
        criterion_id = match.group(0)
        if criterion_id in criteria:
            raise ContractParseError(
                f"duplicate criterion ID: {criterion_id}"
            )

        line_start = text.rfind("\n", 0, match.start()) + 1
        start = line_start
        boundary = len(text)

        if index + 1 < len(matches):
            boundary = matches[index + 1].start()

        preceding_heading_level = 0
        for heading_match in re.finditer(
            r"(?m)^#{1,6}[ \t]+.*$",
            text[:start],
        ):
            heading_text = heading_match.group(0)
            preceding_heading_level = len(heading_text) - len(
                heading_text.lstrip("#")
            )

        if preceding_heading_level:
            for heading_match in re.finditer(
                r"(?m)^#{1,6}[ \t]+.*$",
                text[start:],
            ):
                heading_start = start + heading_match.start()
                heading_text = heading_match.group(0)
                heading_level = len(heading_text) - len(
                    heading_text.lstrip("#")
                )
                if heading_start > start and heading_level <= preceding_heading_level:
                    boundary = min(boundary, heading_start)
                    break

        criterion_text = text[start:boundary].strip()
        criteria[criterion_id] = criterion_text

    return criteria


def parse_todo_tasks(
    todo_path: Path,
    spec_criteria: dict[str, str],
    task_pattern: str = r"T[0-9]{3}",
    phase_pattern: str = r"Phase[0-9]+",
    criterion_pattern: str = r"AC-[0-9]+",
) -> list[TodoTask]:
    """Extract tasks from TODO.md and mark tasks with unknown criteria."""
    if not todo_path.is_file():
        raise ContractParseError(f"TODO file not found: {todo_path}")

    try:
        with todo_path.open("r", encoding="utf-8") as todo_file:
            text = todo_file.read()
    except OSError as error:
        raise ContractParseError(
            f"cannot read TODO file {todo_path}: {error}"
        ) from error

    try:
        task_regex = re.compile(task_pattern)
        phase_regex = re.compile(phase_pattern)
        criterion_regex = re.compile(criterion_pattern)
    except re.error as error:
        raise ContractParseError(
            f"invalid TODO parsing pattern: {error}"
        ) from error

    lines = text.splitlines()
    tasks: list[TodoTask] = []
    current_phase = ""
    current_task: TodoTask | None = None

    task_line_regex = re.compile(
        r"^-\s+\[([ xX])\]\s+(.*?)\s*$"
    )

    for line in lines:
        heading_match = re.search(r"^#{1,6}\s+(.+)$", line)
        if heading_match:
            phase_match = phase_regex.search(heading_match.group(1))
            if phase_match:
                current_phase = phase_match.group(0)
            continue

        task_match = task_line_regex.match(line)
        if task_match:
            task_line = task_match.group(2)
            task_id_match = task_regex.search(task_line)
            if task_id_match is None:
                current_task = None
                continue

            task_id = task_id_match.group(0)
            remainder = task_line[task_id_match.end():].strip()
            remainder = remainder.lstrip(" \t—:-")

            criterion_ids = tuple(
                dict.fromkeys(criterion_regex.findall(task_line))
            )

            dependency_ids: tuple[str, ...] = ()
            dependency_match = re.search(
                r"—\s*depends:\s*(.+?)\s*$",
                task_line,
            )
            if dependency_match:
                dependency_text = dependency_match.group(1).strip()
                if dependency_text.lower() != "none":
                    dependency_ids = tuple(
                        dict.fromkeys(task_regex.findall(dependency_text))
                    )

            title = remainder
            if " — " in remainder:
                title = remainder.split(" — ", 1)[0].strip()

            eligible = all(
                criterion_id in spec_criteria
                for criterion_id in criterion_ids
            )
            current_task = TodoTask(
                task_id=task_id,
                phase=current_phase,
                title=title,
                checked=task_match.group(1).lower() == "x",
                criterion_ids=criterion_ids,
                dependencies=dependency_ids,
                eligible=eligible,
            )
            tasks.append(current_task)
            continue

        if current_task is not None and line.startswith(("  ", "\t")):
            sub_line_ids = tuple(
                dict.fromkeys(criterion_regex.findall(line))
            )
            if sub_line_ids:
                all_ids = tuple(
                    dict.fromkeys(
                        current_task.criterion_ids + sub_line_ids
                    )
                )
                eligible = all(
                    criterion_id in spec_criteria
                    for criterion_id in all_ids
                )
                current_task = TodoTask(
                    task_id=current_task.task_id,
                    phase=current_task.phase,
                    title=current_task.title,
                    checked=current_task.checked,
                    criterion_ids=all_ids,
                    dependencies=current_task.dependencies,
                    eligible=eligible,
                )
                tasks[-1] = current_task

    return tasks


@dataclass(frozen=True)
class TaskSelection:
    """Result of selecting the next TODO task."""

    task: TodoTask | None
    reason: str


def select_next_task(tasks: list[TodoTask]) -> TaskSelection:
    """Select the first eligible unchecked task whose dependencies are checked."""
    checked_ids = {
        task.task_id
        for task in tasks
        if task.checked
    }

    for task in tasks:
        if task.checked or not task.eligible:
            continue
        if all(
            dependency_id in checked_ids
            for dependency_id in task.dependencies
        ):
            return TaskSelection(task=task, reason="")

    if tasks and all(task.checked for task in tasks):
        return TaskSelection(task=None, reason="all done")

    return TaskSelection(
        task=None,
        reason="no eligible task: blocked by dependencies",
    )
