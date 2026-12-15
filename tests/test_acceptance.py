from pathlib import Path

import pytest

from gatekeep.acceptance import (
    AcceptanceRecordError,
    TodoTickResult,
    append_memory_entry,
    tick_todo,
)


@pytest.mark.criterion("AC-52")
def test_tick_changes_exactly_one_todo_line_only_in_accepting(tmp_path: Path) -> None:
    todo_file = tmp_path / "TODO.md"
    todo_file.write_text(
        "- [ ] T023 Commit rules — AC-49, AC-50 — depends: T022\n"
        "- [ ] T024 Next task — AC-52 — depends: T023\n",
        encoding="utf-8",
    )

    result = tick_todo(
        todo_file=todo_file,
        task_id="T023",
        state="ACCEPTING",
    )

    assert isinstance(result, TodoTickResult)
    assert result.changed is True
    assert todo_file.read_text(encoding="utf-8") == (
        "- [x] T023 Commit rules — AC-49, AC-50 — depends: T022\n"
        "- [ ] T024 Next task — AC-52 — depends: T023\n"
    )


@pytest.mark.criterion("AC-52")
def test_tick_is_rejected_outside_accepting(tmp_path: Path) -> None:
    todo_file = tmp_path / "TODO.md"
    todo_file.write_text("- [ ] T023 Commit rules — AC-49\n", encoding="utf-8")

    with pytest.raises(AcceptanceRecordError, match="ACCEPTING"):
        tick_todo(todo_file, "T023", "GREEN_VERIFY")


@pytest.mark.criterion("AC-52")
def test_tick_requires_exactly_one_matching_task_line(tmp_path: Path) -> None:
    todo_file = tmp_path / "TODO.md"
    todo_file.write_text(
        "- [ ] T023 First\n- [ ] T023 Second\n",
        encoding="utf-8",
    )

    with pytest.raises(AcceptanceRecordError, match="exactly one"):
        tick_todo(todo_file, "T023", "ACCEPTING")


@pytest.mark.criterion("AC-53")
def test_memory_entry_appends_and_preserves_existing_bytes(tmp_path: Path) -> None:
    memory_file = tmp_path / "MEMORY.md"
    original = b"# Memory\n\n<!-- Existing entry -->\n"
    memory_file.write_bytes(original)
    entry = (
        "## T023 — 2026-12-15 — Accepted\n"
        "- Done: Added commit rules (AC-49, AC-50, AC-51).\n"
        "- Decisions: none\n"
        "- Commits: 1234567\n"
    )

    append_memory_entry(
        memory_file=memory_file,
        state="ACCEPTING",
        entry=entry,
        task_id="T023",
        criterion_ids=("AC-49", "AC-50", "AC-51"),
        existing_commits=("1234567",),
    )

    content = memory_file.read_bytes()
    assert content.startswith(original)
    assert content.endswith(entry.encode("utf-8"))


@pytest.mark.criterion("AC-53")
def test_memory_append_is_rejected_outside_accepting(tmp_path: Path) -> None:
    memory_file = tmp_path / "MEMORY.md"
    memory_file.write_text("# Memory\n", encoding="utf-8")

    with pytest.raises(AcceptanceRecordError, match="ACCEPTING"):
        append_memory_entry(
            memory_file,
            "REJECTING",
            "## T023 — 2026-12-15 — Accepted\n",
            "T023",
            ("AC-49",),
            ("1234567",),
        )


@pytest.mark.criterion("AC-54")
def test_memory_entry_rejects_unknown_task_criterion_or_commit(tmp_path: Path) -> None:
    memory_file = tmp_path / "MEMORY.md"
    memory_file.write_text("# Memory\n", encoding="utf-8")

    with pytest.raises(AcceptanceRecordError, match="AC-99"):
        append_memory_entry(
            memory_file,
            "ACCEPTING",
            "## T023 — 2026-12-15 — Accepted\n"
            "- Done: Added behavior (AC-99).\n"
            "- Decisions: none\n"
            "- Commits: 1234567\n",
            "T023",
            ("AC-49", "AC-50"),
            ("1234567",),
        )
