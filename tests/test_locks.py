import pytest

from gatekeep.engine import TaskState
from gatekeep.locks import LockError, RepoLock
import gatekeep.locks as locks


@pytest.mark.criterion("AC-79")
def test_second_run_on_repo_with_live_lock_is_refused() -> None:
    lock = RepoLock(pid=1234, host="shared-host", start_time="2026-12-15T15:00:00")

    with pytest.raises(LockError, match="lock"):
        locks.acquire_repo_lock(
            existing_lock=lock,
            current_host="shared-host",
            pid_alive=lambda pid: pid == 1234,
        )


@pytest.mark.criterion("AC-69")
def test_stale_lock_is_treated_as_interrupted_and_reusable() -> None:
    lock = RepoLock(pid=9999, host="shared-host", start_time="2026-12-15T15:00:00")

    result = locks.acquire_repo_lock(
        existing_lock=lock,
        current_host="shared-host",
        pid_alive=lambda pid: False,
    )

    assert result.state == TaskState.INTERRUPTED
    assert result.acquired is True


@pytest.mark.criterion("AC-68")
def test_first_sigint_is_interrupt_and_second_is_immediate() -> None:
    handler = locks.SigintHandler()

    first = handler.handle()
    second = handler.handle()

    assert first == "INTERRUPTED"
    assert second == "EXIT_IMMEDIATELY"
    assert handler.sigint_count == 2


@pytest.mark.criterion("AC-68")
def test_first_sigint_marks_current_step_and_releases_lock() -> None:
    handler = locks.SigintHandler()
    outcome = handler.interrupt(
        current_step="GREEN",
        lock_held=True,
    )

    assert outcome["state"] == "INTERRUPTED"
    assert outcome["current_step"] == "GREEN"
    assert outcome["lock_released"] is True


@pytest.mark.criterion("AC-80")
def test_active_run_limit_returns_list_of_active_runs() -> None:
    active = ("app/T022", "other/T010")

    with pytest.raises(LockError, match="app/T022.*other/T010"):
        locks.check_active_run_limit(active_runs=active, max_active_runs=2)
