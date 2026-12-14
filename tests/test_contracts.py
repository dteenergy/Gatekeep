from pathlib import Path

import pytest

from gatekeep.contracts import (
    ContractParseError,
    TodoTask,
    parse_spec_criteria,
    parse_todo_tasks,
    select_next_task,
)


@pytest.mark.criterion("AC-7")
def test_extracts_criterion_ids_and_text_to_next_heading(tmp_path: Path) -> None:
    spec_path = tmp_path / "SPEC.md"
    spec_path.write_text(
        "# Specification\n\n"
        "- **AC-1** First criterion text.\n"
        "  More detail.\n\n"
        "## Next section\n\n"
        "- **AC-2** Second criterion text.\n",
        encoding="utf-8",
    )

    criteria = parse_spec_criteria(spec_path)

    assert criteria["AC-1"].startswith("- **AC-1**")
    assert "More detail." in criteria["AC-1"]
    assert criteria["AC-2"].startswith("- **AC-2**")
    assert "Next section" not in criteria["AC-2"]


@pytest.mark.criterion("AC-7")
def test_supports_configurable_criterion_pattern(tmp_path: Path) -> None:
    spec_path = tmp_path / "SPEC.md"
    spec_path.write_text(
        "- **REQ-10** Custom criterion.\n\n"
        "- **REQ-11** Another criterion.\n",
        encoding="utf-8",
    )

    criteria = parse_spec_criteria(spec_path, r"REQ-[0-9]+")

    assert set(criteria) == {"REQ-10", "REQ-11"}
    assert "Custom criterion." in criteria["REQ-10"]


@pytest.mark.criterion("AC-7")
def test_duplicate_criterion_id_is_rejected(tmp_path: Path) -> None:
    spec_path = tmp_path / "SPEC.md"
    spec_path.write_text(
        "- **AC-8** First copy.\n\n"
        "- **AC-8** Second copy.\n",
        encoding="utf-8",
    )

    with pytest.raises(ContractParseError, match="duplicate.*AC-8"):
        parse_spec_criteria(spec_path)


@pytest.mark.criterion("AC-7")
def test_missing_spec_file_is_rejected(tmp_path: Path) -> None:
    spec_path = tmp_path / "missing-SPEC.md"

    with pytest.raises(ContractParseError, match="missing-SPEC.md"):
        parse_spec_criteria(spec_path)


@pytest.mark.criterion("AC-8")
def test_todo_parser_extracts_fields_phase_and_checkbox(tmp_path: Path) -> None:
    todo_path = tmp_path / "TODO.md"
    todo_path.write_text(
        "## Phase1 — Configuration\n\n"
        "- [ ] T012 Dashboard — AC-31, AC-32 — depends: T010, T011\n"
        "  - Extra detail AC-33\n"
        "- [x] T013 Complete — AC-34 — depends: none\n",
        encoding="utf-8",
    )

    tasks = parse_todo_tasks(
        todo_path,
        spec_criteria={"AC-31": "", "AC-32": "", "AC-33": "", "AC-34": ""},
    )

    assert len(tasks) == 2
    assert tasks[0].task_id == "T012"
    assert tasks[0].phase == "Phase1"
    assert tasks[0].title == "Dashboard"
    assert tasks[0].checked is False
    assert tasks[0].criterion_ids == ("AC-31", "AC-32", "AC-33")
    assert tasks[0].dependencies == ("T010", "T011")
    assert tasks[1].checked is True


@pytest.mark.criterion("AC-8")
def test_todo_parser_supports_custom_patterns(tmp_path: Path) -> None:
    todo_path = tmp_path / "TODO.md"
    todo_path.write_text(
        "## Stage2 — Work\n\n"
        "- [ ] TASK-12 Custom — REQ-7 — depends: TASK-10\n",
        encoding="utf-8",
    )

    tasks = parse_todo_tasks(
        todo_path,
        spec_criteria={"REQ-7": ""},
        task_pattern=r"TASK-[0-9]+",
        phase_pattern=r"Stage[0-9]+",
        criterion_pattern=r"REQ-[0-9]+",
    )

    assert tasks[0].task_id == "TASK-12"
    assert tasks[0].phase == "Stage2"
    assert tasks[0].criterion_ids == ("REQ-7",)
    assert tasks[0].dependencies == ("TASK-10",)


@pytest.mark.criterion("AC-9")
def test_task_with_unknown_criterion_is_ineligible(tmp_path: Path) -> None:
    todo_path = tmp_path / "TODO.md"
    todo_path.write_text(
        "## Phase1 — Work\n\n"
        "- [ ] T009 Unknown — AC-99 — depends: none\n",
        encoding="utf-8",
    )

    tasks = parse_todo_tasks(
        todo_path,
        spec_criteria={"AC-7": ""},
    )

    assert tasks[0].eligible is False
    assert tasks[0].criterion_ids == ("AC-99",)


@pytest.mark.criterion("AC-10")
def test_selects_first_unchecked_task_with_checked_dependencies() -> None:
    tasks = [
        TodoTask("T001", "Phase1", "Done", True, ("AC-1",), (), True),
        TodoTask("T002", "Phase1", "Done", True, ("AC-2",), ("T001",), True),
        TodoTask("T003", "Phase1", "Ready", False, ("AC-3",), ("T002",), True),
    ]

    selection = select_next_task(tasks)

    assert selection.task is not None
    assert selection.task.task_id == "T003"
    assert selection.reason == ""


@pytest.mark.criterion("AC-10")
def test_selects_first_eligible_task_in_file_order() -> None:
    tasks = [
        TodoTask("T001", "Phase1", "Ready", False, ("AC-1",), (), True),
        TodoTask("T002", "Phase1", "Later", False, ("AC-2",), (), True),
    ]

    selection = select_next_task(tasks)

    assert selection.task is not None
    assert selection.task.task_id == "T001"


@pytest.mark.criterion("AC-10")
def test_dependency_blocked_task_is_not_selected() -> None:
    tasks = [
        TodoTask("T001", "Phase1", "Unchecked dependency", False, ("AC-1",), (), True),
        TodoTask("T002", "Phase1", "Dependent", False, ("AC-2",), ("T001",), True),
    ]

    selection = select_next_task(tasks)

    assert selection.task.task_id == "T001"


@pytest.mark.criterion("AC-11")
def test_no_eligible_task_reports_all_done() -> None:
    tasks = [
        TodoTask("T001", "Phase1", "Done", True, ("AC-1",), (), True),
        TodoTask("T002", "Phase1", "Done too", True, ("AC-2",), (), True),
    ]

    selection = select_next_task(tasks)

    assert selection.task is None
    assert selection.reason == "all done"


@pytest.mark.criterion("AC-11")
def test_no_eligible_task_reports_dependencies() -> None:
    tasks = [
        TodoTask("T001", "Phase1", "Unknown criterion", False, ("AC-99",), (), False),
        TodoTask("T002", "Phase1", "Waiting", False, ("AC-2",), ("T001",), True),
    ]

    selection = select_next_task(tasks)

    assert selection.task is None
    assert "blocked by dependencies" in selection.reason
