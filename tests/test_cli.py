import pytest
from pathlib import Path
import subprocess

from gatekeep.cli import GateSummaryError, gate_summary, reject_round, accept_round
import gatekeep.cli as cli
from gatekeep.engine import TaskState
from gatekeep.orchestrator import OrchestrationResult
from gatekeep.runtime import RuntimeResult


def initialize_repo(repo: Path) -> None:
    """Create a committed git repository for CLI integration tests."""
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "config", "user.email", "test@example.invalid"],
        check=True,
    )
    subprocess.run(
        ["git", "-C", str(repo), "config", "user.name", "Test"],
        check=True,
    )
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "commit", "-qm", "init"],
        check=True,
    )
    subprocess.run(
        ["git", "-C", str(repo), "branch", "-M", "main"],
        check=True,
    )


@pytest.mark.criterion("AC-81")
def test_gate_summary_is_in_required_order_and_full_available() -> None:
    summary = gate_summary(
        task_id="T044",
        round_number=1,
        branch="feature/Phase6-T044-CliGateSummary",
        models_used=("coordinator", "implementer", "reviewer"),
        criteria=("AC-81", "AC-82", "AC-83"),
        red_green_results=("RED: pass", "GREEN: pass"),
        diff_summary={"files": 2, "added": 20, "removed": 3},
        review={"score": 90, "justification": "All criteria met", "findings": []},
        loop_counts={"red": 1, "green": 1, "review": 1},
        open_proposals=(),
        rebaseline=None,
    )

    text = str(summary)
    assert text.index("Task") < text.index("Criteria")
    assert text.index("Criteria") < text.index("Diff")
    assert text.index("Diff") < text.index("Review")
    assert text.index("Review") < text.index("Loop")
    assert text.index("Loop") < text.index("Proposals")
    assert "show --full" in summary.full_hint


@pytest.mark.criterion("AC-81")
def test_gate_summary_fits_standard_page_for_bounded_task() -> None:
    summary = gate_summary(
        task_id="T044",
        round_number=1,
        branch="feature/Phase6-T044-CliGateSummary",
        models_used=("coordinator", "implementer", "reviewer"),
        criteria=tuple(f"AC-{n}" for n in range(81, 86)),
        red_green_results=("RED: pass", "GREEN: pass"),
        diff_summary={"files": 5, "added": 100, "removed": 20},
        review={"score": 85, "justification": "Meets scope", "findings": []},
        loop_counts={"red": 1, "green": 1, "review": 1},
        open_proposals=(),
        rebaseline=None,
    )

    assert summary.line_count <= 24


@pytest.mark.criterion("AC-82")
def test_reject_without_note_is_refused() -> None:
    with pytest.raises(GateSummaryError, match="note"):
        reject_round(alias="app", state="GATE", note=None)


@pytest.mark.criterion("AC-83")
@pytest.mark.parametrize(
    ("command", "state"),
    [
        ("accept", "GREEN_VERIFY"),
        ("reject", "REVIEW"),
    ],
)
def test_accept_reject_requires_gate_state(command: str, state: str) -> None:
    with pytest.raises(GateSummaryError, match="GATE"):
        if command == "accept":
            accept_round(alias="app", state=state)
        else:
            reject_round(alias="app", state=state, note="Rework needed")


@pytest.mark.criterion("AC-81")
def test_main_renders_help_without_traceback(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["--help"])

    assert exit_info.value.code == 0
    assert "project" in capsys.readouterr().out


@pytest.mark.criterion("AC-76")
@pytest.mark.criterion("AC-77")
def test_cli_project_add_list_and_remove(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    gatekeep_home = tmp_path / "state"
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "README.md").write_text("test\n", encoding="utf-8")
    initialize_repo(repo)

    cli.main(
        [
            "--gatekeep-home",
            str(gatekeep_home),
            "project",
            "add",
            str(repo),
            "--alias",
            "app",
        ]
    )
    cli.main(
        ["--gatekeep-home", str(gatekeep_home), "project", "list"]
    )
    cli.main(
        [
            "--gatekeep-home",
            str(gatekeep_home),
            "project",
            "remove",
            "app",
        ]
    )

    output = capsys.readouterr().out
    assert "app" in output
    assert "removed" in output


@pytest.mark.criterion("AC-77")
def test_cli_run_selects_next_eligible_task(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    gatekeep_home = tmp_path / "state"
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "SPEC.md").write_text(
        "## AC-1\n\nA requirement.\n",
        encoding="utf-8",
    )
    (repo / "TODO.md").write_text(
        "# Phase1\n\n- [ ] T001 First — AC-1 — depends: none\n",
        encoding="utf-8",
    )
    (repo / ".gatekeep").mkdir()
    (repo / ".gatekeep" / "config.yaml").write_text(
        "target:\n"
        "  contracts:\n"
        "    prd: PRD.md\n"
        "    spec: SPEC.md\n"
        "    todo: TODO.md\n"
        "    memory: MEMORY.md\n",
        encoding="utf-8",
    )
    initialize_repo(repo)
    cli.main(
        [
            "--gatekeep-home",
            str(gatekeep_home),
            "project",
            "add",
            str(repo),
            "--alias",
            "app",
        ]
    )
    capsys.readouterr()
    monkeypatch.setattr(
        "gatekeep.runtime.ProductionRuntime.run",
        lambda runtime: RuntimeResult(
            OrchestrationResult(
                state=TaskState.GATE,
                steps=(TaskState.SELECT,),
            ),
            runtime._read_state(),
        ),
    )

    cli.main(
        ["--gatekeep-home", str(gatekeep_home), "run", "app"]
    )

    output = capsys.readouterr().out
    assert "selected T001" in output
    assert "reached GATE" in output
    state_files = list((gatekeep_home / "projects").glob("*/state.json"))
    assert len(state_files) == 1
    state = state_files[0].read_text(encoding="utf-8")
    assert '"state": "SELECT"' in state
    assert '"task_id": "T001"' in state
