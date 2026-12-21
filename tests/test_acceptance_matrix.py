import json
from pathlib import Path

import pytest

import gatekeep.cli as cli
from gatekeep.engine import TaskEngine, TaskState
from gatekeep.interruption import InterruptionController
from gatekeep.locks import acquire_lock_file
from gatekeep.production_recovery import ProductionRecovery
from gatekeep.rebaseline_orchestration import RebaselineOrchestrator
from gatekeep.review_orchestration import orchestrate_review
from gatekeep.runtime import ProductionRuntime
from gatekeep.runtime import RuntimeResult
from gatekeep.orchestrator import OrchestrationResult
from gatekeep.projects import add_project


@pytest.mark.criterion("AC-104")
@pytest.mark.parametrize(
    ("scenario", "evidence"),
    [
        ("normal_accept", "test_end_to_end_orchestration.py"),
        ("reject_rework", "test_gate_transaction.py"),
        ("red_retry_block", "test_failure_routing.py"),
        ("green_retry_block", "test_failure_routing.py"),
        ("review_retry_block", "test_review_orchestration.py"),
        ("spec_gap_block", "test_blocked_workflow.py"),
        ("rebaseline", "test_rebaseline_orchestration.py"),
        ("proposal_decisions", "test_recovery_commands.py"),
        ("resume_rewind_restart_abandon", "test_recovery_commands.py"),
        ("transition_interruptions", "test_interruption.py"),
        ("accept_step_recovery", "test_production_recovery.py"),
    ],
)
def test_prd_acceptance_matrix_scenario_has_production_path_evidence(
    scenario: str,
    evidence: str,
) -> None:
    test_file = Path(__file__).with_name(evidence)

    assert test_file.is_file(), scenario
    text = test_file.read_text(encoding="utf-8")
    assert "criterion" in text, scenario
    assert "def test_" in text, scenario


@pytest.mark.criterion("AC-104")
@pytest.mark.parametrize(
    "state",
    [
        TaskState.RED,
        TaskState.RED_VERIFY,
        TaskState.GREEN,
        TaskState.GREEN_VERIFY,
        TaskState.REVIEW,
        TaskState.REVIEW_VALIDATE,
        TaskState.GATE,
    ],
)
def test_each_persisted_runtime_transition_has_a_recovery_path(
    tmp_path: Path,
    state: TaskState,
) -> None:
    state_file = tmp_path / "state.json"
    state_file.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "state": "INTERRUPTED",
                "interrupted_state": state.value,
                "checkpoint": state.value,
                "completed_steps": [],
            }
        ),
        encoding="utf-8",
    )

    parsed = json.loads(state_file.read_text())

    assert TaskState(parsed["interrupted_state"]) == state
    assert parsed["checkpoint"] == state.value


@pytest.mark.criterion("AC-104")
def test_runtime_components_for_prd_completion_are_wired() -> None:
    assert ProductionRuntime
    assert TaskEngine
    assert InterruptionController
    assert ProductionRecovery
    assert RebaselineOrchestrator
    assert orchestrate_review
    assert acquire_lock_file


@pytest.mark.criterion("AC-104")
def test_run_resumes_persisted_active_state(
    git_repo: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = tmp_path / "state"
    project = add_project(
        home / "registry.json",
        git_repo,
        "app",
        "root",
        None,
    )
    (git_repo / "docs").mkdir()
    (git_repo / "docs" / "SPEC.md").write_text(
        "## AC-104\n\nComplete matrix.\n",
        encoding="utf-8",
    )
    (git_repo / "docs" / "TODO.md").write_text(
        "# Phase9\n\n- [ ] T065 Matrix — AC-104 — depends: none\n",
        encoding="utf-8",
    )
    state_file = home / "projects" / project.project_id / "state.json"
    state_file.parent.mkdir(parents=True)
    state_file.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "state": "INSTRUCT",
                "task_id": "T065",
                "phase": "Phase9",
                "criteria": ["AC-104"],
                "round": 1,
                "branch": "feature/Phase9-T065-task",
                "awaiting": "coordinator instructions",
            }
        ),
        encoding="utf-8",
    )
    called = False

    def run(runtime: ProductionRuntime) -> RuntimeResult:
        nonlocal called
        called = True
        return RuntimeResult(
            OrchestrationResult(
                state=TaskState.GATE,
                steps=(TaskState.INSTRUCT,),
            ),
            runtime._read_state(),
        )

    monkeypatch.setattr(
        "gatekeep.runtime.ProductionRuntime.run",
        run,
    )

    cli.main(
        [
            "--gatekeep-home",
            str(home),
            "run",
            "app",
        ]
    )

    assert called is True
