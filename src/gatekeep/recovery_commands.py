"""Production CLI recovery and proposal command execution."""

from dataclasses import dataclass
import json
from pathlib import Path
import subprocess

from gatekeep.persistence import TaskJournal, TaskStateStore
from gatekeep.projects import RegisteredProject
from gatekeep.rebaseline_orchestration import (
    RebaselineOrchestrationError,
    RebaselineOrchestrator,
)


class RecoveryCommandError(Exception):
    """Raised when a production recovery/proposal command fails."""


@dataclass(frozen=True)
class RecoveryCommandResult:
    """Observable result of one recovery or proposal command."""

    state: str
    branch: str
    commit: str | None


class RecoveryCommands:
    """Execute documented recovery and proposal CLI operations."""

    def __init__(
        self,
        project: RegisteredProject,
        state_file: Path,
        journal_file: Path,
    ) -> None:
        """Initialize one registered-project command service."""
        self.project = project
        self.state_file = Path(state_file)
        self.journal_file = Path(journal_file)

    def proposal(
        self,
        proposal_id: str,
        decision: str,
    ) -> RecoveryCommandResult:
        """Apply, reject, or defer one persisted proposal."""
        state = self._state()
        if state.get("state") != "GATE":
            raise RecoveryCommandError(
                "proposal decisions are allowed only in GATE"
            )
        if (
            not proposal_id
            or "/" in proposal_id
            or "\\" in proposal_id
            or ".." in proposal_id
        ):
            raise RecoveryCommandError(
                f"invalid proposal id: {proposal_id}"
            )
        proposals_dir = (
            self._worktree()
            / ".gatekeep"
            / str(state["task_id"])
            / f"round-{int(state['round'])}"
            / "proposals"
        )
        proposal = (proposals_dir / f"{proposal_id}.md").resolve()
        if not proposal.is_relative_to(proposals_dir.resolve()):
            raise RecoveryCommandError(
                f"invalid proposal id: {proposal_id}"
            )
        if not proposal.is_file():
            raise RecoveryCommandError(
                f"proposal not found: {proposal_id}"
            )
        if decision == "apply":
            from gatekeep.blocked_workflow import (
                BlockedWorkflow,
                BlockedWorkflowError,
            )

            try:
                author = self._git("config", "user.name") or "Human Reviewer"
            except RecoveryCommandError:
                author = "Human Reviewer"
            try:
                applied = BlockedWorkflow(
                    self._worktree(),
                    self.state_file,
                    self.journal_file,
                ).apply_proposal(proposal, author)
            except (
                BlockedWorkflowError,
                RebaselineOrchestrationError,
            ) as error:
                raise RecoveryCommandError(str(error)) from error
            result_state = applied.state
            commit = self._git("rev-parse", "HEAD")
        else:
            try:
                RebaselineOrchestrator(
                    self._worktree(),
                    self.state_file,
                    proposal.parent.parent.parent,
                ).decide_proposal(proposal, decision)
            except RebaselineOrchestrationError as error:
                raise RecoveryCommandError(str(error)) from error
            result_state = "GATE"
            commit = None
        self._journal(
            "proposal_decision",
            proposal_id=proposal_id,
            decision=decision,
        )
        return RecoveryCommandResult(
            state=result_state,
            branch=str(state.get("branch", "")),
            commit=commit,
        )

    def resume(
        self,
        note: str,
        checkpoint: str | None,
        dirty_action: str | None,
    ) -> RecoveryCommandResult:
        """Validate and resume a stopped task."""
        self._require_note("resume", note)
        state = self._state()
        chosen = checkpoint or str(state.get("checkpoint", ""))
        if not chosen:
            raise RecoveryCommandError("resume requires a checkpoint")
        self._journal(
            "override",
            command="resume",
            note=note,
            checkpoint=chosen,
            dirty_action=dirty_action,
        )
        TaskStateStore(self.state_file).write(
            {
                "state": chosen,
                "checkpoint": chosen,
                "resume_requested": True,
            }
        )
        return RecoveryCommandResult(
            state=chosen,
            branch=str(state.get("branch", "")),
            commit=None,
        )

    def rewind(
        self,
        note: str,
        round_number: int,
    ) -> RecoveryCommandResult:
        """Rewind to an earlier round."""
        self._require_note("rewind", note)
        state = self._state()
        current = int(state.get("round", 0))
        if round_number < 1 or round_number > current:
            raise RecoveryCommandError(
                f"round does not exist: {round_number}"
            )
        abandoned = list(range(round_number + 1, current + 1))
        self._journal(
            "override",
            command="rewind",
            note=note,
            round=round_number,
            abandoned_rounds=abandoned,
        )
        TaskStateStore(self.state_file).write(
            {
                "state": "INSTRUCT",
                "round": round_number,
                "resume_requested": True,
            },
            clear_keys=(
                "freeze_hashes",
                "red_result",
                "green_result",
                "review_report",
                "loop_counts",
                "loop_history",
                "last_failure",
                "blocked_deliverable",
                "evidence_hash",
                "packet",
            ),
        )
        return RecoveryCommandResult(
            state="INSTRUCT",
            branch=str(state.get("branch", "")),
            commit=None,
        )

    def restart(self, note: str) -> RecoveryCommandResult:
        """Archive and restart the task branch."""
        self._require_note("restart", note)
        state = self._state()
        branch = str(state.get("branch", ""))
        if not branch:
            raise RecoveryCommandError("restart requires an active branch")
        archive_index = 1
        while self._git(
            "tag",
            "--list",
            f"gatekeep/archive/{branch}/{archive_index}",
        ):
            archive_index += 1
        tag = f"gatekeep/archive/{branch}/{archive_index}"
        self._git("tag", tag, branch)
        self._journal(
            "override",
            command="restart",
            note=note,
            archive_tag=tag,
        )
        TaskStateStore(self.state_file).write(
            {
                "state": "SELECT",
                "archive_tag": tag,
                "round": 1,
                "resume_requested": True,
            },
            clear_keys=(
                "freeze_hashes",
                "red_result",
                "green_result",
                "review_report",
                "loop_counts",
                "loop_history",
                "last_failure",
                "blocked_deliverable",
                "evidence_hash",
                "packet",
                "commit",
            ),
        )
        return RecoveryCommandResult(
            state="SELECT",
            branch=branch,
            commit=self._git("rev-parse", branch),
        )

    def abandon(self, note: str) -> RecoveryCommandResult:
        """Commit an abandoned final attempt without merging."""
        self._require_note("abandon", note)
        state = self._state()
        if str(state.get("state")) in {
            "ACCEPTED",
            "ABANDONED",
            "SUPERSEDED",
        }:
            raise RecoveryCommandError("no active task to abandon")
        worktree = self._worktree()
        audit = (
            worktree
            / ".gatekeep"
            / str(state["task_id"])
            / f"round-{int(state.get('round', 1))}"
        )
        audit.mkdir(parents=True, exist_ok=True)
        (audit / "abandoned.md").write_text(
            f"ABANDONED\n\n{note.strip()}\n",
            encoding="utf-8",
        )
        self._git("add", "-A")
        self._git(
            "commit",
            "-m",
            f"{state['task_id']}: ABANDONED\n\n{note.strip()}",
        )
        commit = self._git("rev-parse", "HEAD")
        self._journal(
            "override",
            command="abandon",
            note=note,
            commit=commit,
            state="ABANDONED",
        )
        TaskStateStore(self.state_file).write(
            {
                "state": "ABANDONED",
                "commit": commit,
            }
        )
        return RecoveryCommandResult(
            state="ABANDONED",
            branch=str(state.get("branch", "")),
            commit=commit,
        )

    def _worktree(self) -> Path:
        """Return the persisted task worktree."""
        state = self._state()
        return Path(str(state.get("worktree", self.project.path)))

    def _state(self) -> dict[str, object]:
        """Read and validate the persisted state shape."""
        try:
            loaded = json.loads(
                self.state_file.read_text(encoding="utf-8")
            )
        except (OSError, json.JSONDecodeError) as error:
            raise RecoveryCommandError(
                f"cannot read active state: {error}"
            ) from error
        if not isinstance(loaded, dict):
            raise RecoveryCommandError("active state must be an object")
        return loaded

    def _journal(self, event: str, **details: object) -> None:
        """Append one command audit event."""
        payload = {"event": event, **details}
        TaskJournal(self.journal_file).append(payload)

    @staticmethod
    def _require_note(command: str, note: str) -> None:
        """Require a non-empty command note."""
        if not note.strip():
            raise RecoveryCommandError(
                f"{command} requires --note"
            )

    def _git(self, *arguments: str) -> str:
        """Run one deterministic Git command in the worktree."""
        try:
            completed = subprocess.run(
                ["git", "-C", str(self._worktree()), *arguments],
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
            raise RecoveryCommandError(
                f"git recovery command failed: {detail}"
            ) from error
        return completed.stdout.strip()
