import json
from pathlib import Path
import subprocess

import pytest

import gatekeep.cli as cli
from gatekeep.projects import add_project


def git(repo: Path, *arguments: str) -> str:
    """Run Git and return stdout."""
    return subprocess.run(
        ["git", "-C", str(repo), *arguments],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


@pytest.fixture
def command_project(
    git_repo: Path,
    tmp_path: Path,
) -> tuple[Path, Path, str]:
    """Register a project with active state and one proposal."""
    branch = "feature/Phase9-T062-Commands"
    git(git_repo, "switch", "-c", branch)
    (git_repo / "TODO.md").write_text(
        "- [ ] T062 Commands — AC-101\n",
        encoding="utf-8",
    )
    (git_repo / "MEMORY.md").write_text("# Memory\n", encoding="utf-8")
    (git_repo / "SPEC.md").write_text(
        "## AC-101\n\nCommands work.\n",
        encoding="utf-8",
    )
    git(git_repo, "add", ".")
    git(git_repo, "commit", "-qm", "task state")
    home = tmp_path / "state"
    registry = home / "registry.json"
    project = add_project(
        registry,
        git_repo,
        "app",
        git(git_repo, "rev-list", "--max-parents=0", "HEAD"),
        None,
    )
    state = home / "projects" / project.project_id / "state.json"
    state.parent.mkdir(parents=True)
    state.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "state": "GATE",
                "task_id": "T062",
                "round": 2,
                "branch": branch,
                "worktree": str(git_repo),
                "checkpoint": "REVIEW_VALIDATE",
                "branch_head": git(git_repo, "rev-parse", "HEAD"),
                "fingerprint": project.fingerprint,
                "contract_hashes": {},
                "completed_steps": [],
                "commit_message": "T062: commands\n\nAC-101",
            }
        ),
        encoding="utf-8",
    )
    proposal = (
        git_repo
        / ".gatekeep"
        / "T062"
        / "round-2"
        / "proposals"
        / "P-001.md"
    )
    proposal.parent.mkdir(parents=True, exist_ok=True)
    proposal.write_text(
        "# Contract Proposal P-001\n\n"
        "status: open\n"
        "file: SPEC.md\n"
        "reason: Clarify command behavior\n"
        "criterion_ids: AC-101\n\n"
        "```diff\n"
        "@@ -1 +1 @@\n"
        "-## AC-101\n"
        "+## AC-101 Revised\n"
        "```\n",
        encoding="utf-8",
    )
    return home, state, branch


@pytest.mark.criterion("AC-101")
def test_proposal_command_persists_gate_decision(
    command_project: tuple[Path, Path, str],
    git_repo: Path,
) -> None:
    home, _, _ = command_project

    cli.main(
        [
            "--gatekeep-home",
            str(home),
            "proposal",
            "defer",
            "app",
            "P-001",
        ]
    )

    proposal = (
        git_repo
        / ".gatekeep"
        / "T062"
        / "round-2"
        / "proposals"
        / "P-001.md"
    )
    assert "status: open" in proposal.read_text()


@pytest.mark.criterion("AC-101")
def test_resume_command_journals_note_and_selects_checkpoint(
    command_project: tuple[Path, Path, str],
) -> None:
    home, state, _ = command_project
    state_payload = json.loads(state.read_text())
    state_payload["state"] = "INTERRUPTED"
    state.write_text(json.dumps(state_payload), encoding="utf-8")

    cli.main(
        [
            "--gatekeep-home",
            str(home),
            "resume",
            "app",
            "--from",
            "GREEN_VERIFY",
            "--note",
            "Resume from verified checkpoint",
        ]
    )

    persisted = json.loads(state.read_text())
    events = [
        json.loads(line)
        for line in (state.parent / "events.jsonl").read_text().splitlines()
    ]
    assert persisted["checkpoint"] == "GREEN_VERIFY"
    assert persisted["state"] == "GREEN_VERIFY"
    assert events[-1]["note"] == "Resume from verified checkpoint"


@pytest.mark.criterion("AC-101")
def test_rewind_command_marks_later_rounds_and_restores_state(
    command_project: tuple[Path, Path, str],
) -> None:
    home, state, _ = command_project

    cli.main(
        [
            "--gatekeep-home",
            str(home),
            "rewind",
            "app",
            "--round",
            "1",
            "--note",
            "Return to first round",
        ]
    )

    persisted = json.loads(state.read_text())
    assert persisted["state"] == "INSTRUCT"
    assert persisted["round"] == 1
    assert json.loads(
        (state.parent / "events.jsonl").read_text().splitlines()[-1]
    )["abandoned_rounds"] == [2]


@pytest.mark.criterion("AC-101")
def test_restart_archives_branch_and_recreates_from_base(
    command_project: tuple[Path, Path, str],
    git_repo: Path,
) -> None:
    home, state, branch = command_project

    cli.main(
        [
            "--gatekeep-home",
            str(home),
            "restart",
            "app",
            "--note",
            "Restart task cleanly",
        ]
    )

    persisted = json.loads(state.read_text())
    assert persisted["state"] == "SELECT"
    assert git(git_repo, "tag", "--list", f"gatekeep/archive/{branch}/*")


@pytest.mark.criterion("AC-101")
def test_abandon_commits_final_attempt_without_todo_change(
    command_project: tuple[Path, Path, str],
    git_repo: Path,
) -> None:
    home, state, _ = command_project
    before_todo = (git_repo / "TODO.md").read_text()

    cli.main(
        [
            "--gatekeep-home",
            str(home),
            "abandon",
            "app",
            "--note",
            "Task is no longer required",
        ]
    )

    assert json.loads(state.read_text())["state"] == "ABANDONED"
    assert (git_repo / "TODO.md").read_text() == before_todo
    assert "ABANDONED" in git(git_repo, "log", "-1", "--pretty=%B")


@pytest.mark.criterion("AC-101")
@pytest.mark.parametrize("command", ["resume", "rewind", "restart", "abandon"])
def test_recovery_commands_require_note(
    command_project: tuple[Path, Path, str],
    command: str,
) -> None:
    home, _, _ = command_project
    arguments = [
        "--gatekeep-home",
        str(home),
        command,
        "app",
    ]
    if command == "rewind":
        arguments.extend(["--round", "1"])
    with pytest.raises(SystemExit) as error:
        cli.main(arguments)

    assert error.value.code == 2
