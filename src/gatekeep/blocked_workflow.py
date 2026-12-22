"""Production BLOCKED, objection, proposal, and rebaseline workflow."""

from dataclasses import dataclass
import json
from pathlib import Path
import re
import subprocess
from typing import Mapping

from gatekeep.objections import TestObjectionError, TestObjectionHandler
from gatekeep.persistence import TaskJournal, TaskStateStore
from gatekeep.rebaseline_orchestration import (
    RebaselineOrchestrationError,
    RebaselineOrchestrator,
)


class BlockedWorkflowError(Exception):
    """Raised when a blocked/rebaseline workflow cannot continue."""


@dataclass(frozen=True)
class BlockedWorkflowResult:
    """Result of one production blocked-workflow action."""

    state: str
    action: str
    released_tests: tuple[str, ...] = ()


class BlockedWorkflow:
    """Connect model questions, objections, proposals, and rebaseline."""

    def __init__(
        self,
        repo: Path,
        state_file: Path,
        journal_file: Path,
    ) -> None:
        """Initialize one blocked-workflow service."""
        self.repo = Path(repo)
        self.state_file = Path(state_file)
        self.journal_file = Path(journal_file)

    def handle_tool(
        self,
        role: str,
        tool_name: str,
        arguments: Mapping[str, object],
    ) -> BlockedWorkflowResult:
        """Handle one production blocking/objection tool."""
        state = self._state()
        if tool_name == "raise_spec_question":
            deliverable = {
                "source": role,
                "criterion_ids": list(arguments.get("criterion_ids", ())),
                "question": str(arguments.get("question", "")),
                "evidence": str(arguments.get("evidence", "")),
                "proposals": list(arguments.get("proposals", ())),
            }
            if not deliverable["question"] or not deliverable["evidence"]:
                raise BlockedWorkflowError(
                    "spec question and evidence are required"
                )
            self._persist(
                {
                    "state": "BLOCKED",
                    "blocked_deliverable": deliverable,
                    "awaiting": "human resume",
                }
            )
            self._journal("blocked", deliverable=deliverable)
            return BlockedWorkflowResult(
                state="BLOCKED",
                action="blocked",
            )

        if tool_name == "object_to_test":
            frozen = {
                str(test): str(hash_value)
                for test, hash_value in state.get(
                    "freeze_hashes",
                    {},
                ).items()
            }
            criterion_tests = {
                str(criterion): tuple(str(test) for test in tests)
                for criterion, tests in state.get(
                    "criterion_tests",
                    {},
                ).items()
            }
            try:
                outcome = TestObjectionHandler(
                    frozen,
                    criterion_tests,
                ).decide(
                    test_id=str(arguments.get("test_id", "")),
                    criterion_id=str(arguments.get("criterion_id", "")),
                    spec_support=bool(
                        state.get("spec_supported", False)
                    ),
                )
            except TestObjectionError as error:
                raise BlockedWorkflowError(str(error)) from error
            self._persist(
                {
                    "state": outcome.state.value,
                    "freeze_hashes": dict(
                        outcome.remaining_frozen_tests
                    ),
                    "awaiting": (
                        "Implementer RED"
                        if outcome.state.value == "RED"
                        else "human resume"
                    ),
                }
            )
            self._journal(
                "test_objection",
                result=outcome.state.value,
                test_id=arguments.get("test_id"),
                criterion_id=arguments.get("criterion_id"),
            )
            return BlockedWorkflowResult(
                state=outcome.state.value,
                action=(
                    "red_retry"
                    if outcome.state.value == "RED"
                    else "blocked"
                ),
                released_tests=outcome.released_tests,
            )

        raise BlockedWorkflowError(
            f"unsupported blocked workflow tool: {tool_name}"
        )

    def resume(
        self,
        note: str,
        dirty_action: str | None = None,
    ) -> BlockedWorkflowResult:
        """Resume BLOCKED into rebaseline or its original stage."""
        if not note.strip():
            raise BlockedWorkflowError("resume requires a note")
        state = self._state()
        if state.get("state") != "BLOCKED":
            raise BlockedWorkflowError(
                "resume is allowed only from BLOCKED"
            )
        recorded = dict(state.get("recorded_contract_hashes", {}))
        current = dict(state.get("current_contract_hashes", {}))
        contracts_changed = recorded != current
        self._journal(
            "blocked_resume",
            note=note,
            dirty_action=dirty_action,
            contracts_changed=contracts_changed,
        )
        if not contracts_changed:
            restart = str(state.get("resume_state", "INSTRUCT"))
            self._persist(
                {
                    "state": restart,
                    "awaiting": restart,
                }
            )
            return BlockedWorkflowResult(
                state=restart,
                action=f"resume_{restart.lower()}",
            )

        rebaseline = RebaselineOrchestrator(
            self.repo,
            self.state_file,
            self.repo
            / ".gatekeep"
            / str(state["task_id"])
            / "rebaseline",
        )
        result = rebaseline.run(
            task_id=str(state["task_id"]),
            human_author=str(state.get("human_author", "Human Developer")),
            recorded_hashes=recorded,
            current_hashes=current,
            old_criteria=dict(state.get("old_criteria", {})),
            new_criteria=dict(state.get("new_criteria", {})),
            old_todo=str(state.get("old_todo", "")),
            new_todo=str(state.get("new_todo", "")),
            frozen_tests=dict(state.get("frozen_tests", {})),
            accounted_criteria=tuple(
                state.get(
                    "accounted_criteria",
                    state.get("new_criteria", {}).keys(),
                )
            ),
            restart_stage=str(
                state.get("earliest_required_stage", "RED")
            ),
            earliest_required_stage=str(
                state.get("earliest_required_stage", "RED")
            ),
            current_task_ids=tuple(state.get("current_task_ids", ())),
        )
        return BlockedWorkflowResult(
            state=result.state,
            action="rebaseline",
            released_tests=result.unfrozen,
        )

    def apply_proposal(
        self,
        proposal_file: Path,
        human_author: str,
    ) -> BlockedWorkflowResult:
        """Apply a proposal as a separate human-authored contract commit."""
        if not human_author.strip():
            raise BlockedWorkflowError("human author is required")
        proposal = Path(proposal_file)
        try:
            proposal_text = proposal.read_text(encoding="utf-8")
        except OSError as error:
            raise BlockedWorkflowError(
                f"cannot read proposal {proposal}: {error}"
            ) from error
        status_match = re.search(
            r"^status: (open|applied|rejected)\s*$",
            proposal_text,
            flags=re.MULTILINE,
        )
        if status_match is None:
            raise BlockedWorkflowError(f"proposal lacks status: {proposal}")
        if status_match.group(1) != "open":
            raise BlockedWorkflowError(
                f"proposal {proposal.stem} is already {status_match.group(1)}"
            )
        metadata = self._parse_proposal(proposal)
        from gatekeep.safety import PathSafetyError, resolve_repo_path

        try:
            target = resolve_repo_path(self.repo, str(metadata["file"]))
        except PathSafetyError as error:
            raise BlockedWorkflowError(str(error)) from error
        diff = str(metadata["diff"])
        try:
            current_text = target.read_text(encoding="utf-8")
        except OSError as error:
            raise BlockedWorkflowError(
                f"cannot read target {target}: {error}"
            ) from error
        updated = self._apply_unified_diff(current_text, diff)
        target.write_text(updated, encoding="utf-8")
        email = (
            re.sub(
                r"[^a-z0-9]+",
                ".",
                human_author.lower(),
            ).strip(".")
            or "human"
        ) + "@localhost"
        self._git("add", "--", str(metadata["file"]))
        self._git(
            "-c",
            f"user.name={human_author}",
            "-c",
            f"user.email={email}",
            "commit",
            "-m",
            "contracts: human revision for "
            f"{self._state().get('task_id', 'task')}",
        )
        orchestrator = RebaselineOrchestrator(
            self.repo,
            self.state_file,
            proposal.parent.parent.parent,
        )
        orchestrator.decide_proposal(proposal, "apply")
        self._persist(
            {
                "state": "BLOCKED",
                "proposal_commit": self._git("rev-parse", "HEAD"),
                "rebaseline": True,
            }
        )
        return BlockedWorkflowResult(
            state="BLOCKED",
            action="rebaseline",
        )

    def _state(self) -> dict[str, object]:
        """Read persisted task state."""
        try:
            loaded = json.loads(
                self.state_file.read_text(encoding="utf-8")
            )
        except (OSError, json.JSONDecodeError) as error:
            raise BlockedWorkflowError(
                f"cannot read blocked workflow state: {error}"
            ) from error
        if not isinstance(loaded, dict):
            raise BlockedWorkflowError("blocked workflow state must be object")
        return loaded

    def _persist(self, values: Mapping[str, object]) -> None:
        """Merge workflow state."""
        TaskStateStore(self.state_file).write(values)

    def _journal(self, event: str, **details: object) -> None:
        """Append one workflow event."""
        TaskJournal(self.journal_file).append(
            {"event": event, **details}
        )

    @staticmethod
    def _parse_proposal(path: Path) -> dict[str, str]:
        """Read proposal file and diff metadata."""
        text = path.read_text(encoding="utf-8")
        file_match = re.search(
            r"^file: (.+)$",
            text,
            flags=re.MULTILINE,
        )
        diff_match = re.search(
            r"```diff\n(.*?)\n```",
            text,
            flags=re.DOTALL,
        )
        if file_match is None or diff_match is None:
            raise BlockedWorkflowError("proposal metadata is incomplete")
        return {
            "file": file_match.group(1).strip(),
            "diff": diff_match.group(1),
        }

    @staticmethod
    def _apply_unified_diff(original: str, diff: str) -> str:
        """Apply the simple one-hunk line replacement used by proposals."""
        removals = []
        additions = []
        for line in diff.splitlines():
            if line.startswith("---") or line.startswith("+++") or line.startswith("@@"):
                continue
            if line.startswith("-"):
                removals.append(line[1:])
            elif line.startswith("+"):
                additions.append(line[1:])
        if len(removals) != 1 or not additions:
            raise BlockedWorkflowError(
                "proposal diff is not a supported line replacement"
            )
        removed = removals[0]
        lines = original.splitlines(keepends=True)
        for index, line in enumerate(lines):
            stripped = line.rstrip("\r\n")
            if stripped == removed:
                ending = line[len(stripped):] or "\n"
                replacement = "\n".join(additions) + ending
                return "".join(
                    [*lines[:index], replacement, *lines[index + 1:]]
                )
        raise BlockedWorkflowError(
            f"proposal diff no longer applies: {removed}"
        )

    def _git(self, *arguments: str) -> str:
        """Run one deterministic Git command."""
        try:
            completed = subprocess.run(
                ["git", "-C", str(self.repo), *arguments],
                check=True,
                capture_output=True,
                text=True,
            )
        except (OSError, subprocess.CalledProcessError) as error:
            detail = (
                error.stderr.strip()
                if isinstance(error, subprocess.CalledProcessError)
                else str(error)
            )
            raise BlockedWorkflowError(
                f"git blocked workflow failed: {detail}"
            ) from error
        return completed.stdout.strip()
