"""Three-role production runtime wired to the deterministic orchestrator."""

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import posixpath
import shlex
import shutil
import socket
import re
import signal
import subprocess
import sys
import threading
from typing import Callable, Iterable, Mapping

import httpx

from gatekeep.config import GatekeepConfig
from gatekeep.engine import TaskState
from gatekeep.evidence import EvidenceError, EvidenceRecord
from gatekeep.loops import LoopController, LoopStop
from gatekeep.green_execution import GreenExecutionError, GreenExecutor
from gatekeep.model_session import ModelSession, ModelSessionError
from gatekeep.orchestrator import (
    OrchestrationError,
    OrchestrationResult,
    Orchestrator,
)
from gatekeep.paths import GatekeepPaths
from gatekeep.persistence import TaskStateStore
from gatekeep.projects import RegisteredProject
from gatekeep.prompts import assemble_prompt, build_context_bundle
from gatekeep.red_execution import RedExecutionError, RedExecutor
from gatekeep.verifiers import _path_matches
from gatekeep.review_orchestration import orchestrate_review
from gatekeep.blocked_workflow import BlockedWorkflow
from gatekeep.tool_executor import ToolExecutor
from gatekeep.workspace import TaskWorkspace, WorkspaceError
from gatekeep.interruption import InterruptionController


class RuntimeError(Exception):
    """Raised when production task orchestration cannot continue."""


def resolve_test_command(command: str) -> tuple[str, ...]:
    """Split a configured test command and fall back to sys.executable's bin dir."""
    parts = tuple(shlex.split(command))
    if not parts:
        return ()
    executable, *rest = parts
    has_sep = os.sep in executable or (
        os.altsep is not None and os.altsep in executable
    )
    if not has_sep and shutil.which(executable) is None:
        candidate = Path(sys.executable).parent / executable
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return (str(candidate), *rest)
    return parts


@dataclass(frozen=True)
class RuntimeResult:
    """Final production stop state and persisted state."""

    orchestration: OrchestrationResult
    state: dict[str, object]


class ProductionRuntime:
    """Compose Gatekeep's production components around one task."""

    def __init__(
        self,
        project: RegisteredProject,
        paths: GatekeepPaths,
        config: GatekeepConfig,
        post: Callable[[str, dict[str, object]], object] | None = None,
    ) -> None:
        """Initialize one task runtime."""
        self.project = project
        self.paths = paths
        self.config = config
        self.post = post
        self.repo = Path(project.path)
        self.state_file = (
            paths.projects_dir / project.project_id / "state.json"
        )
        self.task_dir = self.state_file.parent
        self.state = self._read_state()
        self.task_id = str(self.state["task_id"])
        self.round_number = int(self.state.get("round", 1))
        self.criteria = tuple(
            str(item) for item in self.state.get("criteria", ())
        )
        self.phase = str(self.state["phase"])
        self.workspace: TaskWorkspace | None = None
        self.packet: dict[str, object] = dict(
            self.state.get("packet", {})
        )
        self.red_result: Mapping[str, object] = dict(
            self.state.get("red_result", {})
        )
        self.review_report: Mapping[str, object] = dict(
            self.state.get("review_report", {})
        )
        persisted_counts = self.state.get("loop_counts", {})
        self.loop_controller = LoopController(
            red_max=getattr(self.config.loops, "red_max", 2),
            green_max=getattr(self.config.loops, "green_max", 3),
            review_max=getattr(self.config.loops, "review_max", 2),
        )
        if isinstance(persisted_counts, dict):
            for stage in self.loop_controller.attempts:
                key = stage.lower()
                self.loop_controller.attempts[stage] = int(
                    persisted_counts.get(key, 0)
                )
        persisted_history = self.state.get("loop_history", {})
        if isinstance(persisted_history, dict):
            for history_stage, previous in persisted_history.items():
                if not isinstance(previous, dict):
                    continue
                self.loop_controller.previous_attempt[history_stage] = (
                    str(previous.get("diff_hash", "")),
                    tuple(
                        sorted(
                            str(item)
                            for item in previous.get("failing_tests", ())
                        )
                    ),
                )
        self.preexisting_tests = tuple(
            self._git(
                self.repo,
                "ls-tree",
                "-r",
                "--name-only",
                self.config.git.base_branch,
                "--",
                "tests",
            ).splitlines()
        )

    def run(self) -> RuntimeResult:
        """Drive the task until GATE, BLOCKED, INTERRUPTED, or terminal."""
        handlers = {
            TaskState.SELECT: self._select_handler,
            TaskState.BRANCH: self._branch_handler,
            TaskState.INSTRUCT: self._instruct_handler,
            TaskState.RED: self._red_handler,
            TaskState.RED_VERIFY: self._red_verify_handler,
            TaskState.GREEN: self._green_handler,
            TaskState.GREEN_VERIFY: self._green_verify_handler,
            TaskState.REVIEW: self._review_handler,
            TaskState.REVIEW_VALIDATE: self._review_validate_handler,
        }
        previous_sigint = None
        installed_sigint = False
        try:
            orchestrator = Orchestrator.from_state_file(
                self.state_file,
                handlers,
            )
            interrupt_controller = InterruptionController(
                self.state_file,
                self.task_dir / "events.jsonl",
                None,
            )
            self._interrupt_controller = interrupt_controller
            initial_state = self._read_state()
            interrupt_controller.current_step = (
                initial_state.get("state", "SELECT")
            )
            interrupt_controller.checkpoint = str(
                initial_state.get("checkpoint", "")
            )
            if threading.current_thread() is threading.main_thread():
                previous_sigint = signal.getsignal(signal.SIGINT)
                signal.signal(signal.SIGINT, interrupt_controller.signal)
                installed_sigint = True
            try:
                result = orchestrator.run()
            except (
                EvidenceError,
                GreenExecutionError,
                ModelSessionError,
                OrchestrationError,
                RedExecutionError,
                WorkspaceError,
            ) as error:
                raise RuntimeError(str(error)) from error
            self.state = self._read_state()
            if result.state == TaskState.GATE:
                try:
                    self._persist_gate_fields()
                except (
                    EvidenceError,
                    KeyError,
                    TypeError,
                    ValueError,
                ) as error:
                    raise RuntimeError(
                        f"cannot persist GATE artifacts: {error}"
                    ) from error
                self.state = self._read_state()
            return RuntimeResult(result, self.state)
        finally:
            if self.workspace is not None:
                self.workspace.close()
            if installed_sigint:
                signal.signal(signal.SIGINT, previous_sigint)

    def _select_handler(self, state: TaskState) -> str:
        del state
        return "eligible"

    def _branch_handler(self, state: TaskState) -> str:
        self.workspace = TaskWorkspace(
            repo_root=self.repo,
            project_id=self.project.project_id,
            task_id=self.task_id,
            phase=self.phase,
            branch_pattern=self.config.conventions.branch,
            base_branch=self.config.git.base_branch,
            gatekeep_home=self.paths.state_dir,
            host=socket.gethostname(),
            round_number=self.round_number,
        )
        branch = f"feature/{self.phase}-{self.task_id}-task"
        prepared = self.workspace.prepare(branch)
        if hasattr(self, "_interrupt_controller"):
            self._interrupt_controller.lock = self.workspace._lock
            self._interrupt_controller.current_step = state.value
            self._interrupt_controller.checkpoint = state.value
        self._persist(
            {
                "branch": branch,
                "worktree": str(prepared.worktree),
                "base_commit": prepared.base_head,
                "awaiting": "coordinator instructions",
            }
        )
        return self.workspace.handler(state)

    def _instruct_handler(self, state: TaskState) -> str:
        try:
            result = self._model_session(
                role="Coordinator",
                state=state,
                mode="select",
            ).run()
        except ModelSessionError as error:
            if error.code == "MAX_TURNS":
                return self._session_failure_action(state, error)
            raise
        self.packet = dict(result.deliverable["arguments"])
        raw_write_paths = self.packet.get(
            "write_paths",
            self.config.target.write_paths.implementer,
        )
        effective_write_paths = _expand_referenced_module_paths(
            self.packet,
            raw_write_paths,
            self.config.target.write_paths.implementer,
            self.config.target.test_paths,
        )
        self.packet["write_paths"] = list(effective_write_paths)
        self._persist(
            {
                "packet": self.packet,
                "write_paths": list(effective_write_paths),
                "awaiting": "Implementer RED",
            }
        )
        return "packet"

    def _red_handler(self, state: TaskState) -> str:
        try:
            result = self._model_session(
                role="Implementer",
                state=state,
                mode="red",
            ).run()
        except ModelSessionError as error:
            if error.code == "MAX_TURNS":
                return self._session_failure_action(state, error)
            raise
        stage = str(result.deliverable["arguments"].get("stage", ""))
        if stage != "RED":
            raise RuntimeError("Implementer terminal stage is not RED")
        self._persist({"awaiting": "Gatekeep RED verification"})
        return "red_done"

    def _red_verify_handler(self, state: TaskState) -> str:
        del state
        worktree = self._worktree()
        changed = self._changed_paths(worktree)
        new_tests = tuple(
            path
            for path in changed
            if _is_pytest_test_module(path)
            and _path_matches(path, self.config.target.test_paths)
        )
        criterion_tests = {
            criterion: new_tests
            for criterion in self.criteria
        }
        round_dir = self.task_dir / "rounds" / str(self.round_number)
        try:
            red = RedExecutor(
                worktree,
                resolve_test_command(self.config.target.test_command),
                tuple(self.config.target.test_paths),
                self.criteria,
                self.config.roles.implementer.timeout_s,
            ).run(
                changed_paths=changed,
                new_tests=new_tests,
                preexisting_tests_passed=self._preexisting_tests_passed(
                    worktree,
                    round_dir,
                ),
                criterion_tests=criterion_tests,
                junit_xml=round_dir / "red.xml",
            )
        except RedExecutionError as error:
            return self._failure_action(
                TaskState.RED_VERIFY,
                diff_hash=self._diff_hash(worktree),
                failing_tests=new_tests,
                error=str(error),
            )
        self.red_result = {
            "passed": red.passed,
            "source": red.source,
            "returncode": red.returncode,
            "timed_out": red.timed_out,
            "failure_types": red.failure_types,
            "junit_xml": str(red.junit_xml),
        }
        self._persist(
            {
                "red_result": dict(self.red_result),
                "freeze_hashes": dict(red.freeze_hashes),
                "awaiting": "Implementer GREEN",
            }
        )
        if self.workspace is not None:
            self.workspace.checkpoint("RED_VERIFY")
        return "red_verified"

    def _green_handler(self, state: TaskState) -> str:
        try:
            result = self._model_session(
                role="Implementer",
                state=state,
                mode="green",
            ).run()
        except ModelSessionError as error:
            if error.code == "MAX_TURNS":
                return self._session_failure_action(state, error)
            raise
        stage = str(result.deliverable["arguments"].get("stage", ""))
        if stage != "GREEN":
            raise RuntimeError("Implementer terminal stage is not GREEN")
        self._persist({"awaiting": "Gatekeep GREEN verification"})
        return "green_done"

    def _green_verify_handler(self, state: TaskState) -> str:
        del state
        worktree = self._worktree()
        state = self._read_state()
        frozen = dict(state.get("freeze_hashes", {}))
        changed = self._changed_paths(worktree)
        round_dir = self.task_dir / "rounds" / str(self.round_number)
        try:
            green = GreenExecutor(
                worktree,
                resolve_test_command(self.config.target.test_command),
                tuple(state.get(
                    "write_paths",
                    self.config.target.write_paths.implementer,
                )),
                frozen,
                self.config.roles.implementer.timeout_s,
            ).run(
                changed_paths=changed,
                preexisting_tests=self.preexisting_tests,
                junit_xml=round_dir / "green.xml",
            )
        except GreenExecutionError as error:
            return self._failure_action(
                TaskState.GREEN_VERIFY,
                diff_hash=self._diff_hash(worktree),
                failing_tests=error.failing_tests or self.preexisting_tests,
                error=str(error),
            )
        green_result = {
            "passed": green.passed,
            "source": green.source,
            "returncode": green.returncode,
            "timed_out": green.timed_out,
            "junit_xml": str(green.junit_xml),
        }
        self._persist(
            {
                "green_result": green_result,
                "awaiting": "Reviewer",
            }
        )
        if self.workspace is not None:
            self.workspace.checkpoint("GREEN_VERIFY")
        return "green_verified"

    def _review_handler(self, state: TaskState) -> str:
        try:
            result = self._model_session(
                role="Reviewer",
                state=state,
                mode="review",
            ).run()
        except ModelSessionError as error:
            if error.code == "MAX_TURNS":
                return self._session_failure_action(state, error)
            raise
        self.review_report = dict(result.deliverable["arguments"])
        review_file = (
            self.task_dir
            / "rounds"
            / str(self.round_number)
            / "review.json"
        )
        review_file.parent.mkdir(parents=True, exist_ok=True)
        review_file.write_text(
            json.dumps(self.review_report, sort_keys=True, indent=2) + "\n",
            encoding="utf-8",
        )
        self._persist(
            {
                "review_report": self.review_report,
                "review_file": str(review_file),
                "awaiting": "Coordinator review validation",
            }
        )
        return "report"

    def _review_validate_handler(self, state: TaskState) -> str:
        self._model_session(
            role="Coordinator",
            state=state,
            mode="validate",
        ).run()
        current = self._read_state()
        changed = self._changed_paths(self._worktree())
        known_files = tuple(
            sorted(
                {
                    self.config.target.contracts.prd,
                    self.config.target.contracts.spec,
                    *changed,
                }
            )
        )
        raw_counts = current.get("loop_counts", {})
        review_attempt = (
            int(raw_counts.get("review", 0)) + 1
            if isinstance(raw_counts, dict)
            else 1
        )
        decision = orchestrate_review(
            report=dict(current["review_report"]),
            in_scope_criteria=self.criteria,
            known_criteria=self.criteria,
            known_files=known_files,
            evidence={"tests_passed": True},
            review_attempt=review_attempt,
            review_max=self.config.loops.review_max,
            min_score=self.config.review.min_score,
            spec_requirement_ids=self.criteria,
        )
        if decision.action != "review_valid":
            findings = current.get("review_report", {}).get("findings", [])
            finding_messages = tuple(
                f"{item.get('id', 'F')}: {item.get('description', '')}"
                for item in findings
                if isinstance(item, dict) and item.get("description")
            )
            failure_reasons = decision.reasons or finding_messages
            failure_error = (
                "; ".join(failure_reasons) if failure_reasons else None
            )
            if decision.action == "review_to_red":
                self._reset_non_test_paths(self._worktree())
            return self._failure_action(
                TaskState.REVIEW_VALIDATE,
                diff_hash=self._diff_hash(self._worktree()),
                failing_tests=failure_reasons,
                error=failure_error,
                action=decision.action,
            )
        self._persist({"review_routes": decision.routes})
        if self.workspace is not None:
            self.workspace.checkpoint("REVIEW_VALIDATE")
        return "review_valid"

    def _session_failure_action(
        self,
        state: TaskState,
        error: ModelSessionError,
    ) -> str:
        """Route a bounded model-session failure (e.g. MAX_TURNS) cleanly."""
        detail = (
            f"{error.code}: {'; '.join(error.recent_errors)}"
            if error.recent_errors
            else str(error)
        )
        if state == TaskState.INSTRUCT:
            self._persist(
                {
                    "last_failure": {
                        "stage": "INSTRUCT",
                        "error": detail,
                        "diff_hash": "",
                        "failing_tests": [detail],
                    },
                    "blocked_deliverable": {
                        "stage": "INSTRUCT",
                        "error": detail,
                        "recent_errors": list(error.recent_errors),
                    },
                    "awaiting": "human resume",
                }
            )
            return "instruct_blocked"
        worktree = self._worktree()
        return self._failure_action(
            state,
            diff_hash=self._diff_hash(worktree),
            failing_tests=(detail,),
            error=detail,
        )

    def _failure_action(
        self,
        state: TaskState,
        diff_hash: str,
        failing_tests: tuple[str, ...],
        *,
        error: str | None = None,
        action: str | None = None,
    ) -> str:
        """Persist and route one bounded verification failure."""
        stage = {
            TaskState.RED: "RED",
            TaskState.RED_VERIFY: "RED",
            TaskState.GREEN: "GREEN",
            TaskState.GREEN_VERIFY: "GREEN",
            TaskState.REVIEW: "REVIEW",
            TaskState.REVIEW_VALIDATE: "REVIEW",
        }[state]
        current = (
            self._read_state()
            if self.state_file.is_file()
            else self.state
        )
        counts = current.get("loop_counts", {})
        if not isinstance(counts, dict):
            counts = {}
        previous_attempts = int(counts.get(stage.lower(), 0))
        attempts = previous_attempts + 1
        try:
            if not hasattr(self, "loop_controller"):
                self.loop_controller = LoopController(
                    red_max=getattr(self.config.loops, "red_max", 2),
                    green_max=getattr(self.config.loops, "green_max", 3),
                    review_max=getattr(self.config.loops, "review_max", 2),
                )
                history = current.get("loop_history", {})
                if isinstance(history, dict):
                    for history_stage, previous in history.items():
                        if not isinstance(previous, dict):
                            continue
                        self.loop_controller.previous_attempt[
                            history_stage
                        ] = (
                            str(previous.get("diff_hash", "")),
                            tuple(sorted(str(item) for item in previous.get(
                                "failing_tests",
                                (),
                            ))),
                        )
            self.loop_controller.attempts[stage] = previous_attempts
            self.loop_controller.record_attempt(
                stage,
                diff_hash,
                failing_tests,
            )
        except LoopStop as stop:
            stop.evidence["error"] = error
            stop.evidence["stage"] = stage
            self._persist(
                {
                    "loop_counts": {
                        **counts,
                        stage.lower(): attempts,
                    },
                    "blocked_deliverable": stop.evidence,
                    "awaiting": "human resume",
                }
            )
            return (
                "review_to_blocked"
                if stage == "REVIEW"
                else f"{stage.lower()}_blocked"
            )

        existing_history = current.get("loop_history", {})
        if not isinstance(existing_history, dict):
            existing_history = {}
        self._persist(
            {
                "loop_counts": {
                    **counts,
                    stage.lower(): attempts,
                },
                "last_failure": {
                    "stage": stage,
                    "error": error,
                    "diff_hash": diff_hash,
                    "failing_tests": list(failing_tests),
                },
                "loop_history": {
                    **existing_history,
                    stage: {
                        "diff_hash": diff_hash,
                        "failing_tests": list(failing_tests),
                    },
                },
            }
        )
        if action:
            return action
        return {
            "RED": "red_retry",
            "GREEN": "green_retry",
            "REVIEW": "retry_review",
        }[stage]

    def _diff_hash(self, worktree: Path) -> str:
        """Hash current worktree paths and contents for progress checks."""
        digest = hashlib.sha256()
        for relative in self._changed_paths(worktree):
            digest.update(relative.encode("utf-8"))
            path = worktree / relative
            if path.is_file():
                digest.update(path.read_bytes())
        return digest.hexdigest()

    def _reset_non_test_paths(self, worktree: Path) -> None:
        """Restore non-test worktree changes to HEAD before routing back to RED."""
        tracked_output = subprocess.run(
            ["git", "-C", str(worktree), "ls-files"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout
        tracked = set(tracked_output.splitlines())
        for relative in self._changed_paths(worktree):
            if _path_matches(relative, self.config.target.test_paths):
                continue
            if relative in tracked:
                subprocess.run(
                    [
                        "git",
                        "-C",
                        str(worktree),
                        "checkout",
                        "HEAD",
                        "--",
                        relative,
                    ],
                    check=True,
                    capture_output=True,
                    text=True,
                )
            else:
                target = worktree / relative
                if target.is_file() or target.is_symlink():
                    target.unlink(missing_ok=True)

    def _model_session(
        self,
        role: str,
        state: TaskState,
        mode: str,
    ) -> ModelSession:
        role_name = role.lower()
        role_config = getattr(self.config.roles, role_name)
        prompt_dir = Path(__file__).with_name("prompts")
        role_file = prompt_dir / f"{role_name}.md"
        mode_file = prompt_dir / f"{role_name}.{mode}.md"
        if not mode_file.is_file():
            mode_file = prompt_dir / f"{role_name}.md"
        current_state = self._read_state()
        last_failure = current_state.get("last_failure")
        previous_failure = (
            json.dumps(last_failure, sort_keys=True)
            if isinstance(last_failure, dict) and last_failure
            else ""
        )
        placeholders = {
            "project_alias": self.project.alias,
            "task_id": self.task_id,
            "round": self.round_number,
            "stage": mode.upper(),
            "criterion_pattern": self.config.conventions.criterion_id,
            "branch_pattern": self.config.conventions.branch,
            "branch": str(current_state.get("branch", "")),
            "implementer_write_paths": list(
                self.config.target.write_paths.implementer
            ),
            "previous_failure": previous_failure,
            "frozen_tests": list(
                current_state.get("freeze_hashes", {})
            ),
            "rubric": self.config.review.rubric,
            "min_score": self.config.review.min_score,
        }
        raw_write_paths = tuple(
            str(path)
            for path in current_state.get(
                "write_paths",
                self.config.target.write_paths.implementer,
            )
        )
        frozen_tests = tuple(current_state.get("freeze_hashes", {}))
        if state == TaskState.RED:
            stage_write_files: tuple[str, ...] = tuple(
                path
                for path in raw_write_paths
                if _path_matches(path, self.config.target.test_paths)
            )
        elif state == TaskState.GREEN:
            stage_write_files = tuple(
                path
                for path in raw_write_paths
                if path not in frozen_tests
            )
        else:
            stage_write_files = ()
        context = build_context_bundle(
            role=role,
            mode=mode.upper(),
            packet=self.packet,
            spec_sections=(
                criterion
                for criterion in self.criteria
            ),
            write_files=stage_write_files,
            frozen_tests=frozen_tests,
            red_evidence=self.red_result,
        )
        prompt = assemble_prompt(
            role_file,
            mode_file,
            context,
            f"Complete {role} work for {self.task_id}.",
            placeholders,
        )
        existing_prompt_hashes = current_state.get("prompt_hashes", {})
        merged_prompt_hashes = (
            dict(existing_prompt_hashes)
            if isinstance(existing_prompt_hashes, dict)
            else {}
        )
        merged_prompt_hashes.update(prompt.prompt_hashes)
        self._persist({"prompt_hashes": merged_prompt_hashes})
        current_state["prompt_hashes"] = merged_prompt_hashes
        blocked = BlockedWorkflow(
            self.repo,
            self.state_file,
            (
                self.task_dir
                / "rounds"
                / str(self.round_number)
                / "events.jsonl"
            ),
        )
        system_content = (
            prompt.parts[0]
            if prompt.parts[1] == prompt.parts[0]
            else f"{prompt.parts[0]}\n\n{prompt.parts[1]}"
        )
        user_content = f"{prompt.parts[2]}\n\n{prompt.parts[3]}"
        return ModelSession(
            endpoint=self.config.role_endpoint(role_name),
            model=role_config.model,
            messages=(
                {"role": "system", "content": system_content},
                {"role": "user", "content": user_content},
            ),
            tools=_tool_definitions(role),
            executor=ToolExecutor(
                self._worktree(),
                role=role,
                state=state.value,
                write_paths=tuple(
                    current_state.get(
                        "write_paths",
                        self.config.target.write_paths.implementer,
                    )
                ),
                test_paths=tuple(self.config.target.test_paths),
                frozen_tests=tuple(
                    current_state.get("freeze_hashes", {})
                ),
                evidence=current_state,
                test_command=resolve_test_command(
                    self.config.target.test_command
                ),
                test_timeout_s=role_config.timeout_s,
                handlers={
                    "raise_spec_question": lambda arguments: (
                        self._blocked_result(
                            blocked.handle_tool(
                                role,
                                "raise_spec_question",
                                arguments,
                            )
                        )
                    ),
                    "object_to_test": lambda arguments: (
                        self._blocked_result(
                            blocked.handle_tool(
                                role,
                                "object_to_test",
                                arguments,
                            )
                        )
                    ),
                    "propose_contract_edit": lambda arguments: (
                        self._proposal_result(arguments)
                    ),
                },
            ),
            trace_file=(
                self.task_dir
                / "rounds"
                / str(self.round_number)
                / "trace.jsonl"
            ),
            max_turns=role_config.max_turns,
            timeout_s=role_config.timeout_s,
            post=self.post,
            num_ctx=role_config.num_ctx,
            temperature=role_config.temperature,
            request_timeout_s=min(
                self.config.request_timeout_s,
                role_config.timeout_s,
            ),
        )

    @staticmethod
    def _blocked_result(result: object) -> dict[str, object]:
        """Serialize a blocked-workflow result to tool output."""
        return {
            "state": result.state,
            "action": result.action,
            "released_tests": list(result.released_tests),
        }

    def _proposal_result(
        self,
        arguments: Mapping[str, object],
    ) -> dict[str, object]:
        """Store one valid proposal without changing contracts."""
        from gatekeep.proposals import propose_contract_edit, store_contract_proposal
        from gatekeep.safety import PathSafetyError, resolve_repo_path

        worktree = self._worktree()
        raw_file = str(arguments["file"])
        try:
            resolved = resolve_repo_path(worktree, raw_file)
        except PathSafetyError as error:
            raise ToolExecutionError(str(error)) from error

        proposal = propose_contract_edit(
            file=raw_file,
            diff=str(arguments["diff"]),
            reason=str(arguments["reason"]),
            criterion_ids=tuple(
                str(item) for item in arguments["criterion_ids"]
            ),
            known_criteria=self.criteria,
            current_text=resolved.read_text(encoding="utf-8"),
        )
        proposal_id = f"P-{len(tuple(self._proposal_files())) + 1:03d}"
        stored = store_contract_proposal(
            self._worktree() / self.config.git.audit_dir,
            self.task_id,
            self.round_number,
            proposal_id,
            proposal.file,
            proposal.diff,
            proposal.reason,
            proposal.criterion_ids,
        )
        return {
            "proposal_id": stored.proposal_id,
            "status": stored.status,
        }

    def _proposal_files(self) -> tuple[Path, ...]:
        """List this round's stored proposal files."""
        return tuple(
            (
                self._worktree()
                / self.config.git.audit_dir
                / self.task_id
                / f"round-{self.round_number}"
                / "proposals"
            ).glob("P-*.md")
        )

    def _persist_gate_fields(self) -> None:
        """Write GATE artifacts and gate transaction inputs."""
        current = self._read_state()
        round_dir = self.task_dir / "rounds" / str(self.round_number)
        raw_counts = current.get("loop_counts", {})
        if not isinstance(raw_counts, dict):
            raw_counts = {}
        loop_counts = {
            "red": max(1, int(raw_counts.get("red", 0))),
            "green": max(1, int(raw_counts.get("green", 0))),
            "review": max(1, int(raw_counts.get("review", 0))),
        }
        raw_flags = current.get("no_progress_flags", [])
        no_progress_flags = list(raw_flags) if isinstance(raw_flags, list) else []
        raw_prompt_hashes = current.get("prompt_hashes", {})
        prompt_hashes = (
            dict(raw_prompt_hashes)
            if isinstance(raw_prompt_hashes, dict)
            else {}
        )
        payload = {
            "schema_version": 1,
            "config_hash": hashlib.sha256(
                json.dumps(
                    self.config.model_dump(mode="json"),
                    sort_keys=True,
                ).encode("utf-8")
            ).hexdigest(),
            "contract_hashes": self._contract_hashes(),
            "prompt_hashes": prompt_hashes,
            "base_commit": str(current.get("base_commit", "")),
            "red_result": current["red_result"],
            "freeze_hashes": current["freeze_hashes"],
            "green_result": current["green_result"],
            "diff_stats": self._diff_stats(self._worktree()),
            "loop_counts": loop_counts,
            "no_progress_flags": no_progress_flags,
        }
        evidence_file = round_dir / "evidence.json"
        EvidenceRecord.write_gatekeep(
            evidence_file,
            self.state_file,
            payload,
        )
        review_file = Path(current["review_file"])
        accepted_date = datetime.now(timezone.utc).date().isoformat()
        memory_entry = (
            f"\n## {self.task_id} — {accepted_date} — Accepted\n"
            f"- Done: completed {', '.join(self.criteria)}\n"
            "- Decisions: none\n"
        )
        from gatekeep.cli import gate_summary

        summary = gate_summary(
            task_id=self.task_id,
            round_number=self.round_number,
            branch=str(current.get("branch", "")),
            models_used=(
                "coordinator",
                "implementer",
                "reviewer",
            ),
            criteria=self.criteria,
            red_green_results=("RED: pass", "GREEN: pass"),
            diff_summary=dict(payload["diff_stats"]),
            review={
                "score": self.review_report["overall_score"],
                "justification": self.review_report[
                    "overall_justification"
                ],
            },
            loop_counts=loop_counts,
            open_proposals=(),
            rebaseline=None,
        )
        self._persist(
            {
                "evidence_file": str(evidence_file),
                "review_file": str(review_file),
                "models_used": [
                    "coordinator",
                    "implementer",
                    "reviewer",
                ],
                "open_proposals": [],
                "memory_entry": memory_entry,
                "commit_message": (
                    f"{self.task_id}: complete task {self.task_id}\n\n"
                    f"{', '.join(self.criteria)}"
                ),
                "summary": str(summary),
                "awaiting": "human gate",
            }
        )

    def _worktree(self) -> Path:
        """Return the persisted task worktree."""
        if self.workspace is not None and self.workspace.worktree_path:
            return self.workspace.worktree_path
        return Path(str(self._read_state()["worktree"]))

    def _changed_paths(self, worktree: Path) -> tuple[str, ...]:
        """Return tracked and untracked paths changed since base."""
        return self._changed_paths_static(worktree)

    def _contract_hashes(self) -> dict[str, str]:
        """Hash configured target contracts."""
        paths = self.config.target.contracts
        return {
            path: hashlib.sha256(
                (self.repo / path).read_bytes()
            ).hexdigest()
            for path in (paths.prd, paths.spec, paths.todo, paths.memory)
            if (self.repo / path).is_file()
        }

    def _preexisting_tests_passed(
        self,
        worktree: Path,
        round_dir: Path,
    ) -> bool:
        """Run Gatekeep-owned pre-existing tests before RED verification."""
        if not self.preexisting_tests:
            return True
        completed = subprocess.run(
            [
                *resolve_test_command(self.config.target.test_command),
                *self.preexisting_tests,
                f"--junitxml={round_dir / 'preexisting-red.xml'}",
            ],
            cwd=worktree,
            check=False,
            capture_output=True,
            text=True,
            timeout=self.config.roles.implementer.timeout_s,
            shell=False,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        )
        return completed.returncode == 0

    @staticmethod
    def _diff_stats(worktree: Path) -> dict[str, int]:
        """Return numeric worktree diff statistics."""
        completed = subprocess.run(
            ["git", "-C", str(worktree), "diff", "--numstat"],
            check=True,
            capture_output=True,
            text=True,
        )
        added = 0
        removed = 0
        files = set()
        for line in completed.stdout.splitlines():
            columns = line.split("\t", 2)
            if len(columns) < 3:
                continue
            if columns[0].isdigit():
                added += int(columns[0])
            if columns[1].isdigit():
                removed += int(columns[1])
            files.add(columns[2])
        files.update(
            ProductionRuntime._changed_paths_static(worktree)
        )
        return {"files": len(files), "added": added, "removed": removed}

    @staticmethod
    def _changed_paths_static(worktree: Path) -> tuple[str, ...]:
        """Return all tracked and untracked changed paths."""
        status = subprocess.run(
            [
                "git",
                "-C",
                str(worktree),
                "status",
                "--porcelain",
                "--untracked-files=all",
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        paths: list[str] = []
        for line in status.stdout.splitlines():
            if not line:
                continue
            path = line[3:]
            if " -> " in path:
                path = path.split(" -> ", 1)[1]
            paths.append(path)
        return tuple(sorted(set(paths)))

    def _read_state(self) -> dict[str, object]:
        """Read persisted task state."""
        loaded = json.loads(
            self.state_file.read_text(encoding="utf-8")
        )
        if not isinstance(loaded, dict):
            raise RuntimeError("task state must be an object")
        return loaded

    def _persist(self, values: Mapping[str, object]) -> None:
        """Merge production runtime state."""
        TaskStateStore(self.state_file).write(values)
        if isinstance(getattr(self, "state", None), dict):
            self.state.update(values)

    @staticmethod
    def _git(repo: Path, *arguments: str) -> str:
        """Run one deterministic Git command."""
        completed = subprocess.run(
            ["git", "-C", str(repo), *arguments],
            check=True,
            capture_output=True,
            text=True,
        )
        return completed.stdout.strip()


_TOOL_SCHEMAS: dict[str, dict[str, object]] = {
    "read_file": {
        "description": "Read a UTF-8 file inside the repository.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Repository-relative file path.",
                },
            },
            "required": ["path"],
        },
    },
    "list_dir": {
        "description": "List sorted entries inside a repository directory.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Repository-relative directory path (use '.' for root).",
                },
            },
            "required": ["path"],
        },
    },
    "write_file": {
        "description": "Write UTF-8 content to a permitted repository file.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Repository-relative file path within allowed write_paths.",
                },
                "content": {
                    "type": "string",
                    "description": "Complete file contents to write.",
                },
            },
            "required": ["path", "content"],
        },
    },
    "run_tests": {
        "description": "Run the configured test command for informational feedback.",
        "parameters": {
            "type": "object",
            "properties": {
                "selection": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional repository-relative test paths to run.",
                },
            },
        },
    },
    "read_evidence": {
        "description": "Read deterministic Gatekeep evidence for the current round.",
        "parameters": {
            "type": "object",
            "properties": {},
        },
    },
    "submit_instructions": {
        "description": "Submit the instruction packet for the Implementer round.",
        "parameters": {
            "type": "object",
            "properties": {
                "task_id": {"type": "string"},
                "round": {"type": "integer"},
                "branch": {"type": "string"},
                "criteria": {
                    "type": "array",
                    "items": {"type": "string"},
                },
                "tests_required": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "criterion": {"type": "string"},
                            "behaviour": {"type": "string"},
                        },
                        "required": ["criterion", "behaviour"],
                    },
                },
                "write_paths": {
                    "type": "array",
                    "items": {"type": "string"},
                },
                "done_conditions": {
                    "type": "array",
                    "items": {"type": "string"},
                },
            },
            "required": [
                "task_id",
                "round",
                "branch",
                "criteria",
                "tests_required",
                "write_paths",
                "done_conditions",
            ],
        },
    },
    "validate_review": {
        "description": "Validate the Reviewer report and specify routing.",
        "parameters": {
            "type": "object",
            "properties": {
                "valid": {"type": "boolean"},
                "routes": {
                    "type": "object",
                    "properties": {},
                    "additionalProperties": {"type": "string"},
                },
                "reasons": {
                    "type": "array",
                    "items": {"type": "string"},
                },
            },
            "required": ["valid", "routes", "reasons"],
        },
    },
    "submit_done": {
        "description": "Signal completion of the current Implementer stage.",
        "parameters": {
            "type": "object",
            "properties": {
                "stage": {
                    "type": "string",
                    "enum": ["RED", "GREEN"],
                },
            },
            "required": ["stage"],
        },
    },
    "submit_report": {
        "description": "Submit the structured Reviewer report for this round.",
        "parameters": {
            "type": "object",
            "properties": {
                "task_id": {"type": "string"},
                "round": {"type": "integer"},
                "rubric": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "dimension": {"type": "string"},
                            "score": {"type": "integer"},
                            "justification": {"type": "string"},
                            "refs": {
                                "type": "array",
                                "description": (
                                    "Criterion IDs (e.g. 'AC-1'), repo-relative file paths "
                                    "(e.g. 'src/app.py' or 'src/app.py:10'), or finding IDs "
                                    "(e.g. 'F-1')."
                                ),
                                "items": {"type": "string"},
                            },
                        },
                        "required": [
                            "dimension",
                            "score",
                            "justification",
                            "refs",
                        ],
                    },
                },
                "overall_score": {"type": "integer"},
                "overall_justification": {"type": "string"},
                "overall_refs": {
                    "type": "array",
                    "description": (
                        "Criterion IDs (e.g. 'AC-1') and/or repo-relative file paths; "
                        "every in-scope criterion ID must appear in rubric[*].refs or overall_refs."
                    ),
                    "items": {"type": "string"},
                },
                "findings": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "id": {"type": "string"},
                            "severity": {
                                "type": "string",
                                "enum": ["blocking", "major", "minor"],
                            },
                            "target": {
                                "type": "string",
                                "enum": ["tests", "code", "spec"],
                            },
                            "criterion": {"type": "string"},
                            "location": {"type": "string"},
                            "description": {"type": "string"},
                        },
                        "required": [
                            "id",
                            "severity",
                            "target",
                            "criterion",
                            "location",
                            "description",
                        ],
                    },
                },
                "verdict": {
                    "type": "string",
                    "enum": ["pass", "fail"],
                },
            },
            "required": [
                "task_id",
                "round",
                "rubric",
                "overall_score",
                "overall_justification",
                "overall_refs",
                "findings",
                "verdict",
            ],
        },
    },
}


def _is_pytest_test_module(path: str) -> bool:
    """Return whether a repo-relative path is a pytest-collectible test module."""
    name = Path(path).name
    return name.endswith(".py") and (
        name.startswith("test_") or name.endswith("_test.py")
    )


def _tool_definitions(role: str) -> tuple[dict[str, object], ...]:
    """Return OpenAI-compatible tool schemas for one role."""
    if role == "Coordinator":
        names = (
            "read_file",
            "list_dir",
            "read_evidence",
            "submit_instructions",
            "validate_review",
        )
    elif role == "Implementer":
        names = (
            "read_file",
            "list_dir",
            "write_file",
            "run_tests",
            "submit_done",
        )
    else:
        names = ("read_file", "list_dir", "read_evidence", "submit_report")
    return tuple(
        {
            "type": "function",
            "function": {
                "name": name,
                **_TOOL_SCHEMAS[name],
            },
        }
        for name in names
    )


def _http_post(
    url: str,
    payload: dict[str, object],
    timeout_s: float = 600.0,
) -> object:
    """Send one loopback OpenAI-compatible HTTP request."""
    from gatekeep.model_client import HttpModelTransport

    with HttpModelTransport(timeout_s=timeout_s) as transport:
        return transport(url, payload)


_DOTTED_MODULE_RE = re.compile(
    r"\b([a-z_][a-z0-9_]*(?:\.[a-z_][a-z0-9_]*)+)\b"
)
_EXPLICIT_PY_PATH_RE = re.compile(r"\b([A-Za-z0-9_./-]+\.py)\b")


def _expand_referenced_module_paths(
    packet: Mapping[str, object],
    packet_paths: Iterable[object],
    allowed_implementer_paths: Iterable[str],
    test_paths: Iterable[str],
) -> tuple[str, ...]:
    """Include production .py paths referenced in packet requirements within allowed scope."""
    allowed = tuple(str(item) for item in allowed_implementer_paths)
    tests = tuple(str(item) for item in test_paths)
    expanded: list[str] = []
    seen: set[str] = set()
    package_dirs: set[str] = set()
    package_roots: dict[str, str] = {}

    for raw in packet_paths:
        path = str(raw).replace("\\", "/")
        if path not in seen:
            expanded.append(path)
            seen.add(path)
        parent = posixpath.dirname(path)
        if parent and parent != "." and not _path_matches(path, tests):
            package_dirs.add(parent)
            pkg_name = posixpath.basename(parent)
            if pkg_name and pkg_name not in package_roots:
                package_roots[pkg_name] = parent

    texts: list[str] = []
    raw_tests = packet.get("tests_required", ())
    if isinstance(raw_tests, Iterable) and not isinstance(raw_tests, (str, bytes)):
        for item in raw_tests:
            if isinstance(item, Mapping):
                behaviour = item.get("behaviour")
                if isinstance(behaviour, str):
                    texts.append(behaviour)
    raw_done = packet.get("done_conditions", ())
    if isinstance(raw_done, Iterable) and not isinstance(raw_done, (str, bytes)):
        for item in raw_done:
            if isinstance(item, str):
                texts.append(item)

    candidates: list[str] = []
    for text in texts:
        for match in _EXPLICIT_PY_PATH_RE.findall(text):
            candidates.append(match.lstrip("./"))
        for match in _DOTTED_MODULE_RE.findall(text):
            if match.endswith(".py"):
                continue
            rel = match.replace(".", "/")
            if any(rel.startswith(f"{pkg_dir}/") for pkg_dir in package_dirs):
                candidates.append(f"{rel}.py")
            else:
                head, _, tail = rel.partition("/")
                if head in package_roots and tail:
                    candidates.append(f"{package_roots[head]}/{tail}.py")

    for candidate in candidates:
        stem = candidate[:-3] if candidate.endswith(".py") else candidate
        if (
            candidate in seen
            or stem in package_dirs
            or f"{stem}/__init__.py" in seen
            or _path_matches(candidate, tests)
            or not _path_matches(candidate, allowed)
        ):
            continue
        expanded.append(candidate)
        seen.add(candidate)

    return _expand_package_init_paths(expanded, allowed, tests)


def _expand_package_init_paths(
    packet_paths: Iterable[object],
    allowed_implementer_paths: Iterable[str],
    test_paths: Iterable[str],
) -> tuple[str, ...]:
    """Include sibling package __init__.py files within allowed implementer scope."""
    allowed = tuple(str(item) for item in allowed_implementer_paths)
    tests = tuple(str(item) for item in test_paths)
    expanded: list[str] = []
    seen: set[str] = set()
    for raw in packet_paths:
        path = str(raw).replace("\\", "/")
        if path not in seen:
            expanded.append(path)
            seen.add(path)
        if any(char in path for char in ("*", "?", "[")):
            continue
        if not path.endswith(".py") or _path_matches(path, tests):
            continue
        parent = posixpath.dirname(path)
        if not parent or parent == ".":
            continue
        init_path = f"{parent}/__init__.py"
        if init_path not in seen and _path_matches(init_path, allowed):
            expanded.append(init_path)
            seen.add(init_path)
    return tuple(expanded)
