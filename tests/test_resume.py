import pytest

from gatekeep.resume import ResumeError, ResumeResult
import gatekeep.resume as resume_module


@pytest.mark.criterion("AC-70")
def test_resume_checks_fingerprint_first() -> None:
    with pytest.raises(ResumeError, match="fingerprint"):
        resume_module.validate_resume(
            fingerprint_matches=False,
            branch_head_matches=True,
            working_tree_dirty=False,
            contracts_changed=False,
            checkpoint="GREEN_VERIFY",
        )


@pytest.mark.criterion("AC-70")
def test_resume_checks_branch_head_second() -> None:
    with pytest.raises(ResumeError, match="branch head"):
        resume_module.validate_resume(
            fingerprint_matches=True,
            branch_head_matches=False,
            working_tree_dirty=False,
            contracts_changed=False,
            checkpoint="GREEN_VERIFY",
        )


@pytest.mark.criterion("AC-70")
@pytest.mark.parametrize("dirty_action", ["keep", "discard"])
def test_dirty_worktree_requires_human_choice(dirty_action: str) -> None:
    result = resume_module.validate_resume(
        fingerprint_matches=True,
        branch_head_matches=True,
        working_tree_dirty=True,
        dirty_action=dirty_action,
        contracts_changed=False,
        checkpoint="INSTRUCT",
    )

    assert isinstance(result, ResumeResult)
    assert result.dirty_action == dirty_action


@pytest.mark.criterion("AC-70")
def test_contract_change_enters_rebaseline() -> None:
    result = resume_module.validate_resume(
        fingerprint_matches=True,
        branch_head_matches=True,
        working_tree_dirty=False,
        contracts_changed=True,
        checkpoint="INSTRUCT",
    )

    assert result.rebaseline is True
    assert result.state == "REBASELINE"


@pytest.mark.criterion("AC-71")
def test_interrupted_model_step_reruns_and_discards_partial_output() -> None:
    result = resume_module.rerun_interrupted_step(
        checkpoint="GREEN_VERIFY",
        partial_output="partial malformed model response",
    )

    assert result["rerun"] is True
    assert result["partial_output_discarded"] is True
    assert result["shown_to_human"] == "partial malformed model response"
