import pytest

from gatekeep.rebaseline import ContractDiff, RebaselineError
import gatekeep.rebaseline as rebaseline


@pytest.mark.criterion("AC-59")
def test_contract_hash_change_enters_rebaseline() -> None:
    result = rebaseline.check_rebaseline(
        blocked=True,
        recorded_hashes={"PRD.md": "old", "SPEC.md": "old", "TODO.md": "old"},
        current_hashes={"PRD.md": "old", "SPEC.md": "new", "TODO.md": "old"},
        note=None,
    )

    assert result is True


@pytest.mark.criterion("AC-59")
def test_no_contract_change_and_no_note_refuses_resume() -> None:
    with pytest.raises(RebaselineError, match="resume.*note"):
        rebaseline.check_rebaseline(
            blocked=True,
            recorded_hashes={"PRD.md": "same"},
            current_hashes={"PRD.md": "same"},
            note=None,
        )


@pytest.mark.criterion("AC-59")
def test_no_contract_change_but_note_allows_resume() -> None:
    result = rebaseline.check_rebaseline(
        blocked=True,
        recorded_hashes={"PRD.md": "same"},
        current_hashes={"PRD.md": "same"},
        note="Continue from current checkpoint",
    )

    assert result is False


@pytest.mark.criterion("AC-60")
def test_human_contract_commit_uses_template_and_author() -> None:
    commit = rebaseline.human_contract_commit(
        task_id="T032",
        human_author="Developer",
        changed_contracts=("PRD.md", "SPEC.md"),
    )

    assert commit["author"] == "Developer"
    assert commit["message"] == "contracts: human revision for T032"
    assert commit["changed_contracts"] == ("PRD.md", "SPEC.md")


@pytest.mark.criterion("AC-61")
def test_contract_diff_classifies_added_changed_removed_unchanged() -> None:
    old = {
        "AC-31": "Old AC-31 text",
        "AC-32": "Old AC-32 text",
        "AC-33": "Removed criterion",
    }
    new = {
        "AC-31": "Old AC-31 text",
        "AC-32": "Changed AC-32 text",
        "AC-34": "Added criterion",
    }

    diff = rebaseline.compute_contract_diff(
        old_criteria=old,
        new_criteria=new,
        old_todo="- [ ] T032 Old task\n",
        new_todo="- [x] T032 Revised task\n",
        task_id="T032",
    )

    assert isinstance(diff, ContractDiff)
    assert diff.criteria["AC-31"]["status"] == "unchanged"
    assert diff.criteria["AC-32"]["status"] == "changed"
    assert diff.criteria["AC-33"]["status"] == "removed"
    assert diff.criteria["AC-34"]["status"] == "added"
    assert diff.criteria["AC-32"]["old_hash"] != diff.criteria["AC-32"]["new_hash"]
    assert diff.todo_changes["T032"]["changed"] is True
