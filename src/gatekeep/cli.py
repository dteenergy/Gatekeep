"""Gatekeep CLI gate summary and decision guards."""

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import socket
import subprocess

from gatekeep.config import ConfigError, load_config
from gatekeep.contracts import (
    ContractParseError,
    parse_spec_criteria,
    parse_todo_tasks,
    select_next_task,
)
from gatekeep.paths import GatekeepPaths, resolve_gatekeep_paths
from gatekeep.locks import (
    LockError,
    acquire_lock_file,
    check_active_run_limit,
)
from gatekeep.persistence import TaskStateStore
from gatekeep.runtime import (
    ProductionRuntime,
    RuntimeError as ProductionRuntimeError,
)
from gatekeep.recovery_commands import (
    RecoveryCommandError,
    RecoveryCommands,
)
from gatekeep.gate_transaction import (
    GateTransaction,
    GateTransactionError,
)
from gatekeep.state_validation import (
    StateValidationError,
    validate_persisted_path,
)
from gatekeep.projects import (
    ProjectRegistryError,
    RegisteredProject,
    add_project,
    list_projects,
    relink_project,
    remove_project,
    resolve_task_project,
)


class GateSummaryError(Exception):
    """Raised when gate summary or decision input is invalid."""


@dataclass(frozen=True)
class GateSummary:
    """Rendered gate summary."""

    text: str
    full_hint: str
    line_count: int

    def __str__(self) -> str:
        """Return the summary text."""
        return self.text


def gate_summary(
    task_id: str,
    round_number: int,
    branch: str,
    models_used: tuple[str, ...],
    criteria: tuple[str, ...],
    red_green_results: tuple[str, ...],
    diff_summary: dict[str, int],
    review: dict[str, object],
    loop_counts: dict[str, int],
    open_proposals: tuple[str, ...],
    rebaseline: dict[str, object] | None,
) -> GateSummary:
    """Build the one-screen gate summary in required order."""
    text = (
        f"Task: {task_id}  Round: {round_number}  Branch: {branch}\n"
        f"Models: {', '.join(models_used)}\n"
        f"Criteria: {', '.join(criteria)}\n"
        f"Tests: {'; '.join(red_green_results)}\n"
        f"Diff: {diff_summary['files']} files, "
        f"+{diff_summary['added']} -{diff_summary['removed']}\n"
        f"Review: score={review['score']}; "
        f"justification={review['justification']}\n"
        f"Loop: red={loop_counts['red']} green={loop_counts['green']} "
        f"review={loop_counts['review']}\n"
        f"Proposals: {', '.join(open_proposals) if open_proposals else 'none'}\n"
    )
    if rebaseline is not None:
        text += f"Rebaseline: {rebaseline}\n"

    line_count = len(text.splitlines())
    if line_count > 24:
        raise GateSummaryError(
            "gate summary exceeds standard terminal page"
        )
    return GateSummary(
        text=text,
        full_hint="show --full",
        line_count=line_count,
    )


def accept_round(alias: str, state: str) -> dict[str, str]:
    """Accept a round only when it is in GATE."""
    if state != "GATE":
        raise GateSummaryError("accept/reject allowed only in GATE")
    return {"alias": alias, "decision": "accept"}


def reject_round(
    alias: str,
    state: str,
    note: str | None,
) -> dict[str, str]:
    """Reject a round only in GATE and with a note."""
    if state != "GATE":
        raise GateSummaryError("accept/reject allowed only in GATE")
    if note is None or not note.strip():
        raise GateSummaryError("reject requires --note")
    return {"alias": alias, "decision": "reject", "note": note}


def _git(repo: Path, *arguments: str) -> str:
    """Return one git command's stripped stdout."""
    try:
        completed = subprocess.run(
            ["git", "-C", str(repo), *arguments],
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError) as error:
        detail = error.stderr.strip() if isinstance(
            error, subprocess.CalledProcessError
        ) else str(error)
        raise GateSummaryError(f"git command failed: {detail}") from error
    return completed.stdout.strip()


def _fingerprint(repo: Path) -> tuple[str, str | None]:
    """Compute a repository fingerprint and optional origin URL."""
    roots = _git(repo, "rev-list", "--max-parents=0", "HEAD").splitlines()
    if not roots:
        raise GateSummaryError("repository has no root commit")
    root_commit = roots[0]
    try:
        origin = _git(repo, "remote", "get-url", "origin")
    except GateSummaryError:
        origin = None
    return root_commit, origin


def _parser() -> argparse.ArgumentParser:
    """Build the public Gatekeep argument parser."""
    parser = argparse.ArgumentParser(
        prog="gatekeep",
        description="Spec-driven TDD loop for local models.",
    )
    parser.add_argument(
        "--gatekeep-home",
        type=Path,
        help="Override the Gatekeep state directory.",
    )
    subcommands = parser.add_subparsers(dest="command", required=True)

    project = subcommands.add_parser("project", help="Manage target projects.")
    project_commands = project.add_subparsers(
        dest="project_command",
        required=True,
    )
    project_add = project_commands.add_parser("add", help="Register a repository.")
    project_add.add_argument("path", type=Path)
    project_add.add_argument("--alias", required=True)
    project_commands.add_parser("list", help="List registered repositories.")
    project_remove = project_commands.add_parser(
        "remove",
        help="Remove a registered repository.",
    )
    project_remove.add_argument("alias")
    project_relink = project_commands.add_parser(
        "relink",
        help="Relink a moved repository.",
    )
    project_relink.add_argument("alias")
    project_relink.add_argument("path", type=Path)

    config = subcommands.add_parser("config", help="Validate configuration.")
    config_commands = config.add_subparsers(dest="config_command", required=True)
    config_validate = config_commands.add_parser(
        "validate",
        help="Validate resolved configuration.",
    )
    config_validate.add_argument("--user", type=Path)
    config_validate.add_argument("--project", type=Path)

    run = subcommands.add_parser(
        "run",
        help="Orchestrate the next eligible task until a stop state.",
    )
    run.add_argument("alias")

    status = subcommands.add_parser("status", help="Show project state.")
    status.add_argument("alias", nargs="?")
    status.add_argument("--all", action="store_true")

    show = subcommands.add_parser("show", help="Show gate details.")
    show.add_argument("alias")
    show.add_argument("--full", action="store_true")

    accept = subcommands.add_parser("accept", help="Accept a gated round.")
    accept.add_argument("alias")
    reject = subcommands.add_parser("reject", help="Reject a gated round.")
    reject.add_argument("alias")
    reject.add_argument("--note", required=False)

    proposal = subcommands.add_parser(
        "proposal",
        help="Decide a stored contract proposal.",
    )
    proposal.add_argument(
        "proposal_command",
        choices=("apply", "reject", "defer"),
    )
    proposal.add_argument("alias")
    proposal.add_argument("proposal_id")

    resume = subcommands.add_parser("resume", help="Resume a stopped task.")
    resume.add_argument("alias")
    resume.add_argument("--from", dest="checkpoint")
    resume.add_argument(
        "--dirty-action",
        choices=("keep", "discard"),
    )
    resume.add_argument("--note", required=True)

    rewind = subcommands.add_parser("rewind", help="Rewind to a prior round.")
    rewind.add_argument("alias")
    rewind.add_argument("--round", type=int, required=True)
    rewind.add_argument("--note", required=True)

    restart = subcommands.add_parser("restart", help="Restart a task.")
    restart.add_argument("alias")
    restart.add_argument("--note", required=True)

    abandon = subcommands.add_parser("abandon", help="Abandon a task.")
    abandon.add_argument("alias")
    abandon.add_argument("--note", required=True)

    trace = subcommands.add_parser("trace", help="Display a task trace.")
    trace.add_argument("alias")
    trace.add_argument("--task")
    trace.add_argument("--round", type=int)

    return parser


def _state_file(
    paths: GatekeepPaths,
    project: RegisteredProject,
) -> Path:
    """Resolve the current state file for a registered project."""
    return paths.projects_dir / project.project_id / "state.json"


def _read_state(state_file: Path) -> dict[str, object]:
    """Read a task state mapping or raise a clear CLI error."""
    if not state_file.is_file():
        raise GateSummaryError("no active task state")
    try:
        validate_persisted_path(state_file, "task_state")
    except StateValidationError as error:
        raise GateSummaryError(str(error)) from error
    with state_file.open("r", encoding="utf-8") as state_stream:
        state = json.load(state_stream)
    if not isinstance(state, dict):
        raise GateSummaryError("task state must be a JSON object")
    return state


def _project_config_paths(project_path: Path) -> tuple[Path | None, Path | None]:
    """Return the optional user and project configuration paths."""
    user = Path(__file__).resolve().parents[2] / "config.yaml"
    project = project_path / ".gatekeep" / "config.yaml"
    return (
        user if user.is_file() else None,
        project if project.is_file() else None,
    )


def _run_command(
    arguments: argparse.Namespace,
    paths: GatekeepPaths,
) -> None:
    """Run a registered project's next task-selection stage."""
    project = resolve_task_project(
        arguments.alias,
        paths.registry_file,
    )
    repo = Path(project.path)
    state_file = _state_file(paths, project)
    if state_file.is_file():
        state = _read_state(state_file)
        active_state = state.get("state")
        if active_state not in {
            "ACCEPTED",
            "SUPERSEDED",
            "ABANDONED",
        }:
            user_config, project_config = _project_config_paths(repo)
            config = load_config(user_config, project_config)
            if active_state not in {"SELECT", "BRANCH"}:
                lock = acquire_lock_file(repo, socket.gethostname())
                try:
                    result = ProductionRuntime(project, paths, config).run()
                finally:
                    lock.release()
            else:
                result = ProductionRuntime(project, paths, config).run()
            _print_runtime_result(project, result)
            return

    lock = acquire_lock_file(repo, socket.gethostname())
    try:
        _select_next_task(project, repo, paths)
    finally:
        lock.release()
    user_config, project_config = _project_config_paths(repo)
    config = load_config(user_config, project_config)
    result = ProductionRuntime(project, paths, config).run()
    _print_runtime_result(project, result)


def _print_runtime_result(
    project: RegisteredProject,
    result: object,
) -> None:
    """Print the production runtime stop state or gate summary."""
    if result.orchestration.state.value == "GATE":
        print(
            result.state.get("summary")
            or f"{project.alias}: reached GATE for "
            f"{result.state.get('task_id')}"
        )
    else:
        print(
            f"{project.alias}: {result.orchestration.state.value}; "
            f"awaiting={result.state.get('awaiting', '-')}"
        )


def _select_next_task(
    project: RegisteredProject,
    repo: Path,
    paths: GatekeepPaths,
) -> None:
    """Select and persist the next task while holding the repository lock."""
    target_project_file = repo / ".gatekeep" / "project.yaml"
    if target_project_file.is_file():
        try:
            validate_persisted_path(target_project_file, "project")
        except StateValidationError as error:
            raise GateSummaryError(str(error)) from error

    project_state_dir = paths.projects_dir / project.project_id
    for evidence_file in project_state_dir.rglob("evidence.json"):
        try:
            validate_persisted_path(evidence_file, "evidence")
        except StateValidationError as error:
            raise GateSummaryError(str(error)) from error
    for events_file in project_state_dir.rglob("events.jsonl"):
        try:
            validate_persisted_path(events_file, "events")
        except StateValidationError as error:
            raise GateSummaryError(str(error)) from error
    user_config, project_config = _project_config_paths(repo)
    config = load_config(user_config, project_config)
    spec = parse_spec_criteria(
        repo / config.target.contracts.spec,
        config.conventions.criterion_id,
    )
    tasks = parse_todo_tasks(
        repo / config.target.contracts.todo,
        spec,
        config.conventions.task_id,
        config.conventions.phase_id,
        config.conventions.criterion_id,
    )
    selection = select_next_task(tasks)
    if selection.task is None:
        raise GateSummaryError(selection.reason)

    active_runs: list[str] = []
    for registered in list_projects(paths.registry_file):
        registered_state = _state_file(paths, registered)
        if not registered_state.is_file():
            continue
        state_value = _read_state(registered_state).get("state")
        if state_value not in {"ACCEPTED", "SUPERSEDED", "ABANDONED"}:
            active_runs.append(registered.alias)
    check_active_run_limit(tuple(active_runs), config.max_active_runs)

    state_file = _state_file(paths, project)
    if state_file.is_file():
        state = _read_state(state_file)
        if state.get("state") not in {"ACCEPTED", "SUPERSEDED", "ABANDONED"}:
            raise GateSummaryError(
                f"project already has active state {state.get('state')}"
            )

    task = selection.task
    TaskStateStore(state_file).write(
        {
            "state": "SELECT",
            "project_id": project.project_id,
            "alias": project.alias,
            "task_id": task.task_id,
            "phase": task.phase,
            "criteria": list(task.criterion_ids),
            "round": 1,
            "awaiting": "branch creation",
        }
    )
    print(
        f"{project.alias}: selected {task.task_id} {task.title}; "
        "awaiting branch creation"
    )


def _dispatch(
    arguments: argparse.Namespace,
    paths: GatekeepPaths,
) -> None:
    """Dispatch one parsed CLI command."""
    if arguments.command == "project":
        registry = paths.registry_file
        if arguments.project_command == "add":
            root_commit, origin = _fingerprint(arguments.path)
            registered = add_project(
                registry,
                arguments.path,
                arguments.alias,
                root_commit,
                origin,
            )
            print(f"added {registered.alias}: {registered.project_id}")
        elif arguments.project_command == "list":
            for project in list_projects(registry):
                print(f"{project.alias}\t{project.project_id}\t{project.path}")
        elif arguments.project_command == "remove":
            removed = remove_project(registry, arguments.alias)
            print(f"removed {removed.alias}")
        elif arguments.project_command == "relink":
            root_commit, origin = _fingerprint(arguments.path)
            fingerprint = (
                f"{root_commit}|{origin}" if origin else root_commit
            )
            registered = relink_project(
                registry,
                arguments.alias,
                arguments.path,
                fingerprint,
            )
            print(f"relinked {registered.alias}: {registered.path}")
        return

    if arguments.command == "config":
        load_config(arguments.user, arguments.project)
        print("configuration valid")
        return

    if arguments.command == "run":
        _run_command(arguments, paths)
        return

    registry = paths.registry_file
    if arguments.command == "status":
        if arguments.all:
            projects = list_projects(registry)
        else:
            if not arguments.alias:
                raise GateSummaryError("status requires an alias or --all")
            projects = [resolve_task_project(arguments.alias, registry)]
        for project in projects:
            state_file = _state_file(paths, project)
            state = _read_state(state_file) if state_file.is_file() else {}
            print(
                f"{project.alias}: {state.get('state', 'NO_ACTIVE_TASK')}; "
                f"task={state.get('task_id', '-')}; "
                f"awaiting={state.get('awaiting', '-')}"
            )
        return

    project = resolve_task_project(arguments.alias, registry)
    state_file = _state_file(paths, project)
    state = _read_state(state_file)
    if arguments.command in {
        "proposal",
        "resume",
        "rewind",
        "restart",
        "abandon",
    }:
        lock = acquire_lock_file(Path(project.path), socket.gethostname())
        try:
            commands = RecoveryCommands(
                project,
                state_file,
                state_file.parent / "events.jsonl",
            )
            if arguments.command == "proposal":
                result = commands.proposal(
                    arguments.proposal_id,
                    arguments.proposal_command,
                )
            elif arguments.command == "resume":
                result = commands.resume(
                    arguments.note,
                    arguments.checkpoint,
                    arguments.dirty_action,
                )
            elif arguments.command == "rewind":
                result = commands.rewind(
                    arguments.note,
                    arguments.round,
                )
            elif arguments.command == "restart":
                result = commands.restart(arguments.note)
            else:
                result = commands.abandon(arguments.note)
        finally:
            lock.release()
        print(f"{project.alias}: {result.state}")
        return
    if arguments.command == "show":
        visible = state if arguments.full else state.get("summary", state)
        print(json.dumps(visible, indent=2))
    elif arguments.command == "trace":
        if arguments.task and arguments.task != state.get("task_id"):
            raise GateSummaryError(
                f"task {arguments.task} is not active for {project.alias}"
            )
        if arguments.round and arguments.round != state.get("round"):
            raise GateSummaryError(
                f"round {arguments.round} is not active for {project.alias}"
            )
        round_number = int(arguments.round or state.get("round", 1))
        round_trace = (
            state_file.parent / "rounds" / str(round_number) / "trace.jsonl"
        )
        legacy_trace = state_file.parent / "trace.jsonl"
        trace_file = round_trace if round_trace.is_file() else legacy_trace
        if not trace_file.is_file():
            raise GateSummaryError("no trace for this task")
        print(trace_file.read_text(encoding="utf-8"), end="")
    elif arguments.command == "accept":
        lock = acquire_lock_file(Path(project.path), socket.gethostname())
        try:
            state = _read_state(state_file)
            accept_round(project.alias, str(state.get("state")))
            result = _gate_transaction(
                project,
                state_file,
                state,
            ).accept(
                "GATE",
                str(state.get("memory_entry", "")),
                str(state.get("commit_message", "")),
            )
        finally:
            lock.release()
        print(f"accepted {project.alias}: {result.state}")
    elif arguments.command == "reject":
        lock = acquire_lock_file(Path(project.path), socket.gethostname())
        try:
            state = _read_state(state_file)
            decision = reject_round(
                project.alias,
                str(state.get("state")),
                arguments.note,
            )
            result = _gate_transaction(
                project,
                state_file,
                state,
            ).reject(
                "GATE",
                str(decision["note"]),
                str(state.get("commit_message", "")),
                str(state.get("next_instructions", "")),
            )
        finally:
            lock.release()
        print(f"rejected {project.alias}: {result.state}")


def _gate_transaction(
    project: RegisteredProject,
    state_file: Path,
    state: dict[str, object],
) -> GateTransaction:
    """Construct a complete gate transaction from persisted GATE state."""
    repo = Path(project.path)
    user_config, project_config = _project_config_paths(repo)
    config = load_config(user_config, project_config)
    required = (
        "task_id",
        "criteria",
        "round",
        "branch",
        "commit_message",
    )
    missing = [name for name in required if not state.get(name)]
    if missing:
        raise GateSummaryError(
            f"GATE state lacks transaction field: {missing[0]}"
        )
    return GateTransaction(
        repo=repo,
        worktree=Path(str(state.get("worktree", project.path))),
        state_file=state_file,
        journal_file=state_file.parent / "events.jsonl",
        task_id=str(state["task_id"]),
        criterion_ids=tuple(str(item) for item in state["criteria"]),
        round_number=int(state["round"]),
        branch=str(state["branch"]),
        base_branch=config.git.base_branch,
        audit_dir=config.git.audit_dir,
        todo_path=config.target.contracts.todo,
        memory_path=config.target.contracts.memory,
    )


def main(argv: list[str] | None = None) -> None:
    """Run the Gatekeep command-line interface."""
    parser = _parser()
    arguments = parser.parse_args(argv)
    install_dir = Path(__file__).resolve().parents[2]
    paths = resolve_gatekeep_paths(install_dir, arguments.gatekeep_home)
    try:
        _dispatch(arguments, paths)
    except (
        ConfigError,
        ContractParseError,
        GateSummaryError,
        GateTransactionError,
        RecoveryCommandError,
        ProductionRuntimeError,
        LockError,
        ProjectRegistryError,
        OSError,
        ValueError,
        json.JSONDecodeError,
    ) as error:
        parser.exit(2, f"gatekeep: error: {error}\n")
