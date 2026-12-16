import pytest

from gatekeep.recovery import RecoveryError, RecoveryRun
import gatekeep.recovery as recovery


ACCEPT_STEPS = (
    "decision",
    "tick_todo",
    "append_memory",
    "commit",
    "merge",
)


@pytest.mark.criterion("AC-74")
@pytest.mark.parametrize("kill_after", ACCEPT_STEPS)
def test_kill_at_accept_substep_resumes_to_same_final_state(kill_after: str) -> None:
    uninterrupted = recovery.simulate_accept_run(completed=ACCEPT_STEPS)
    interrupted = recovery.simulate_accept_run(
        completed=tuple(
            step for step in ACCEPT_STEPS
            if ACCEPT_STEPS.index(step) <= ACCEPT_STEPS.index(kill_after)
        ),
        interrupted=True,
    )
    resumed = recovery.resume_accept_run(interrupted)

    assert resumed.final_state == uninterrupted.final_state
    assert resumed.accept_substeps == uninterrupted.accept_substeps


@pytest.mark.criterion("AC-74")
@pytest.mark.parametrize(
    "kill_state",
    [
        "SELECT",
        "BRANCH",
        "INSTRUCT",
        "RED",
        "RED_VERIFY",
        "GREEN",
        "GREEN_VERIFY",
        "REVIEW",
        "REVIEW_VALIDATE",
        "GATE",
        "ACCEPTING",
        "REJECTING",
    ],
)
def test_kill_at_every_state_resumes_to_uninterrupted_result(kill_state: str) -> None:
    uninterrupted = recovery.simulate_state_run("ACCEPTED")
    interrupted = recovery.simulate_state_run(kill_state, interrupted=True)
    resumed = recovery.resume_state_run(interrupted)

    assert resumed == uninterrupted


@pytest.mark.criterion("AC-74")
def test_resume_does_not_duplicate_accept_substeps() -> None:
    interrupted = RecoveryRun(
        final_state="ACCEPTING",
        accept_substeps=("decision", "tick_todo", "append_memory"),
    )

    resumed = recovery.resume_accept_run(interrupted)

    assert resumed.accept_substeps.count("tick_todo") == 1
    assert resumed.accept_substeps.count("append_memory") == 1


@pytest.mark.criterion("AC-74")
def test_interrupted_accept_does_not_claim_completion() -> None:
    interrupted = recovery.simulate_accept_run(
        completed=("decision", "tick_todo"),
        interrupted=True,
    )

    assert interrupted.final_state == "ACCEPTING"
    assert interrupted.accept_substeps == ("decision", "tick_todo")


@pytest.mark.criterion("AC-74")
def test_interrupted_state_retains_killed_checkpoint() -> None:
    interrupted = recovery.simulate_state_run("GREEN_VERIFY", interrupted=True)

    assert interrupted.final_state == "GREEN_VERIFY"
