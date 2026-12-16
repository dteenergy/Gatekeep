import pytest

from gatekeep.locks import LockError
import gatekeep.locks as locks


@pytest.mark.criterion("AC-80")
def test_start_allowed_below_active_run_limit() -> None:
    result = locks.check_active_run_capacity(
        active_runs=("app/T022",),
        max_active_runs=2,
    )

    assert result.allowed is True
    assert result.active_runs == ("app/T022",)


@pytest.mark.criterion("AC-80")
def test_start_refused_at_active_run_limit() -> None:
    with pytest.raises(LockError, match="app/T022.*other/T010"):
        locks.check_active_run_capacity(
            active_runs=("app/T022", "other/T010"),
            max_active_runs=2,
        )


@pytest.mark.criterion("AC-80")
def test_start_refused_above_active_run_limit() -> None:
    with pytest.raises(LockError, match="three/T030"):
        locks.check_active_run_capacity(
            active_runs=("app/T022", "other/T010", "three/T030"),
            max_active_runs=2,
        )
