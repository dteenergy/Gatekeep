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


@pytest.mark.criterion("AC-96")
def test_review_validate_passes_persisted_review_attempt(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    import gatekeep.runtime as runtime_mod
    from gatekeep.config import GatekeepConfig

    runtime = object.__new__(ProductionRuntime)
    runtime.config = GatekeepConfig()
    runtime.criteria = ("AC-96",)
    runtime.state = {
        "loop_counts": {"red": 0, "green": 0, "review": 1},
        "review_report": {"verdict": "pass"},
    }
    runtime.workspace = type("W", (), {"checkpoint": lambda self, _s: None})()
    monkeypatch.setattr(runtime, "_read_state", lambda: dict(runtime.state))
    monkeypatch.setattr(runtime, "_persist", lambda values: runtime.state.update(values))
    monkeypatch.setattr(runtime, "_worktree", lambda: tmp_path)
    monkeypatch.setattr(runtime, "_changed_paths", lambda _w: ("src/a.py",))
    monkeypatch.setattr(
        runtime,
        "_model_session",
        lambda **_kwargs: type("S", (), {"run": lambda self: None})(),
    )

    seen_attempts: list[int] = []

    def fake_orchestrate_review(**kwargs: object) -> object:
        seen_attempts.append(int(kwargs["review_attempt"]))
        return type("D", (), {"action": "review_valid", "routes": {}, "reasons": ()})()

    monkeypatch.setattr(runtime_mod, "orchestrate_review", fake_orchestrate_review)

    action = runtime._review_validate_handler(TaskState.REVIEW_VALIDATE)

    assert action == "review_valid"
    assert seen_attempts == [2]


@pytest.mark.criterion("AC-87")
def test_model_session_injects_previous_failure_and_tracks_prompt_hashes(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from gatekeep.config import GatekeepConfig

    runtime = object.__new__(ProductionRuntime)
    runtime.config = GatekeepConfig()
    runtime.project = type("P", (), {"alias": "app"})()
    runtime.repo = tmp_path
    runtime.state_file = tmp_path / "state.json"
    runtime.task_dir = tmp_path / "tasks" / "T071"
    runtime.task_id = "T071"
    runtime.round_number = 1
    runtime.criteria = ("AC-87",)
    runtime.packet = {"task_id": "T071"}
    runtime.red_result = None
    runtime.post = None
    runtime.state = {
        "branch": "feature/Phase10-T071-test",
        "last_failure": {
            "stage": "RED",
            "error": "assertion failed in red",
            "failing_tests": ["tests/test_x.py"],
        },
    }
    monkeypatch.setattr(runtime, "_read_state", lambda: dict(runtime.state))
    monkeypatch.setattr(runtime, "_persist", lambda values: runtime.state.update(values))
    monkeypatch.setattr(runtime, "_worktree", lambda: tmp_path)

    session = runtime._model_session(
        role="Implementer",
        state=TaskState.RED,
        mode="red",
    )

    combined = "\n".join(str(m.get("content", "")) for m in session.messages)
    assert "assertion failed in red" in combined
    assert "tests/test_x.py" in combined
    assert runtime.state.get("prompt_hashes")
    assert all(len(h) == 64 for h in runtime.state["prompt_hashes"].values())


@pytest.mark.criterion("AC-87")
def test_persist_gate_fields_records_real_loop_counts_and_prompt_hashes(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    import json
    from gatekeep.config import GatekeepConfig
    from gatekeep.persistence import TaskStateStore

    repo = tmp_path / "repo"
    repo.mkdir()
    state_file = tmp_path / "state.json"
    task_dir = tmp_path / "tasks" / "T071"
    review_file = task_dir / "rounds" / "1" / "review.json"
    review_file.parent.mkdir(parents=True, exist_ok=True)
    review_file.write_text("{}", encoding="utf-8")

    initial_state = {
        "schema_version": 1,
        "state": "REVIEW_VALIDATE",
        "task_id": "T071",
        "round": 1,
        "branch": "feature/Phase10-T071-test",
        "base_commit": "abc123",
        "red_result": {"passed": True},
        "freeze_hashes": {"tests/test_x.py": "deadbeef"},
        "green_result": {"passed": True},
        "review_file": str(review_file),
        "loop_counts": {"red": 2, "green": 3, "review": 1},
        "prompt_hashes": {"implementer.md": "a" * 64},
    }
    TaskStateStore(state_file).write(initial_state)

    runtime = object.__new__(ProductionRuntime)
    runtime.config = GatekeepConfig()
    runtime.repo = repo
    runtime.state_file = state_file
    runtime.task_dir = task_dir
    runtime.task_id = "T071"
    runtime.round_number = 1
    runtime.criteria = ("AC-87",)
    runtime.state = dict(initial_state)
    runtime.review_report = {
        "overall_score": 95,
        "overall_justification": "solid",
    }
    monkeypatch.setattr(runtime, "_worktree", lambda: repo)
    monkeypatch.setattr(
        runtime,
        "_diff_stats",
        lambda _w: {"files": 1, "added": 5, "removed": 0},
    )

    runtime._persist_gate_fields()

    evidence = json.loads(
        (task_dir / "rounds" / "1" / "evidence.json").read_text(encoding="utf-8")
    )
    persisted = json.loads(state_file.read_text(encoding="utf-8"))

    assert evidence["loop_counts"] == {"red": 2, "green": 3, "review": 1}
    assert evidence["prompt_hashes"] == {"implementer.md": "a" * 64}
    assert "red=2 green=3 review=1" in str(persisted["summary"])
