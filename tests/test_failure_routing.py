from pathlib import Path

import pytest

from gatekeep.engine import TaskState
from gatekeep.runtime import ProductionRuntime


@pytest.mark.criterion("AC-100")
@pytest.mark.parametrize(
    ("stage", "attempt", "expected"),
    [
        ("RED", 1, "red_retry"),
        ("RED", 2, "red_blocked"),
        ("GREEN", 1, "green_retry"),
        ("GREEN", 3, "green_blocked"),
        ("REVIEW", 1, "retry_review"),
        ("REVIEW", 2, "review_to_blocked"),
    ],
)
def test_runtime_failure_routes_respect_limits(
    monkeypatch: pytest.MonkeyPatch,
    stage: str,
    attempt: int,
    expected: str,
) -> None:
    runtime = object.__new__(ProductionRuntime)
    runtime.state_file = Path("/tmp/unused-state.json")
    runtime.state = {
        "loop_counts": {
            "red": attempt if stage == "RED" else 0,
            "green": attempt if stage == "GREEN" else 0,
            "review": attempt if stage == "REVIEW" else 0,
        }
    }
    monkeypatch.setattr(runtime, "_persist", lambda values: runtime.state.update(values))

    if stage == "RED":
        runtime.config = type("C", (), {"loops": type("L", (), {"red_max": 2})()})()
        action = runtime._failure_action(
            TaskState.RED_VERIFY,
            diff_hash="same-red",
            failing_tests=("test_app.py::test_app",),
        )
    elif stage == "GREEN":
        runtime.config = type(
            "C",
            (),
            {"loops": type("L", (), {"green_max": 3})()},
        )()
        action = runtime._failure_action(
            TaskState.GREEN_VERIFY,
            diff_hash="same-green",
            failing_tests=("test_app.py::test_app",),
        )
    else:
        runtime.config = type(
            "C",
            (),
            {"loops": type("L", (), {"review_max": 2})()},
        )()
        action = runtime._failure_action(
            TaskState.REVIEW_VALIDATE,
            diff_hash="same-review",
            failing_tests=("invalid-review",),
        )

    assert action == expected


@pytest.mark.criterion("AC-100")
def test_runtime_no_progress_persists_blocked_evidence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime = object.__new__(ProductionRuntime)
    runtime.state_file = Path("/tmp/unused-state.json")
    runtime.state = {
        "loop_counts": {"red": 1, "green": 0, "review": 0},
        "loop_history": {
            "RED": {
                "diff_hash": "same-red",
                "failing_tests": ["test_app.py::test_app"],
            }
        },
    }
    runtime.config = type(
        "C",
        (),
        {"loops": type("L", (), {"red_max": 3})()},
    )()
    monkeypatch.setattr(
        runtime,
        "_persist",
        lambda values: runtime.state.update(values),
    )

    action = runtime._failure_action(
        TaskState.RED_VERIFY,
        diff_hash="same-red",
        failing_tests=("test_app.py::test_app",),
    )

    assert action == "red_blocked"
    assert runtime.state["blocked_deliverable"]["stage"] == "RED"
    assert "diff_hash" in runtime.state["blocked_deliverable"]
