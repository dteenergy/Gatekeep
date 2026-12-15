import pytest

from gatekeep.engine import TaskState
from gatekeep.merge import MergeError, MergeResult
import gatekeep.merge as merge_module


@pytest.mark.criterion("AC-55")
def test_fast_forward_merge_succeeds() -> None:
    result = merge_module.merge_fast_forward(
        base_branch="main",
        task_branch="feature/Phase3-T025-FastForwardMerge",
        fast_forward_possible=True,
        conflict=False,
    )

    assert isinstance(result, MergeResult)
    assert result.fast_forward_only is True
    assert result.pushed is False


@pytest.mark.criterion("AC-55")
def test_non_fast_forward_merge_maps_to_blocked() -> None:
    with pytest.raises(MergeError, match="fast-forward"):
        merge_module.merge_fast_forward(
            base_branch="main",
            task_branch="feature/Phase3-T025-FastForwardMerge",
            fast_forward_possible=False,
            conflict=False,
        )


@pytest.mark.criterion("AC-55")
def test_merge_conflict_maps_to_blocked() -> None:
    with pytest.raises(MergeError, match="conflict"):
        merge_module.merge_fast_forward(
            base_branch="main",
            task_branch="feature/Phase3-T025-FastForwardMerge",
            fast_forward_possible=True,
            conflict=True,
        )


@pytest.mark.criterion("AC-56")
def test_gatekeep_merge_never_pushes() -> None:
    result = merge_module.merge_fast_forward(
        base_branch="main",
        task_branch="feature/Phase3-T025-FastForwardMerge",
        fast_forward_possible=True,
        conflict=False,
        push_requested=True,
    )

    assert result.pushed is False
