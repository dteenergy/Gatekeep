"""Journaled accept/reject transactions for Gatekeep rounds."""

from dataclasses import dataclass
import json
from pathlib import Path
import subprocess

from gatekeep.acceptance import (
    AcceptanceRecordError,
    append_memory_entry,
    tick_todo,
)
from gatekeep.commits import CommitValidationError, CommitValidator
from gatekeep.merge import MergeError, perform_fast_forward_merge
from gatekeep.persistence import TaskJournal, TaskStateStore


class GateTransactionError(Exception):
    """Raised when a gate transaction cannot complete safely."""


@dataclass(frozen=True)
class GateTransactionResult:
    """Result of one completed gate transaction."""

    state: str
    completed_steps: tuple[str, ...]
    commit: str
    merged: bool


class GateTransaction:
    """Execute and persist complete accept/reject gate transactions."""

    def __init__(
        self,
        repo: Path,
        state_file: Path,
        journal_file: Path,
        task_id: str,
        criterion_ids: tuple[str, ...],
        round_number: int,
        branch: str,
        base_branch: str,
        audit_dir: str,
        todo_path: str,
        memory_path: str,
        worktree: Path | None = None,
    ) -> None:
        """Initialize one task-round gate transaction."""
        self.repo = Path(repo)
        self.state_file = Path(state_file)
        self.journal_file = Path(journal_file)
        self.task_id = task_id
        self.criterion_ids = tuple(criterion_ids)
        self.round_number = round_number
        self.branch = branch
        self.base_branch = base_branch
        self.audit_dir = audit_dir
        self.todo_path = todo_path
        self.memory_path = memory_path
        self.worktree = Path(worktree) if worktree is not None else self.repo

    def accept(
        self,
        state: str,
        memory_entry: str,
        commit_message: str,
    ) -> GateTransactionResult:
        """Accept, commit, and fast-forward merge one gated round."""
        persisted = self._read_state()
        if state == "ACCEPTED" or persisted.get("state") == "ACCEPTED":
            return GateTransactionResult(
                state="ACCEPTED",
                completed_steps=tuple(
                    str(step)
                    for step in persisted.get("completed_steps", ())
                ),
                commit=str(persisted.get("commit", "")),
                merged=True,
            )
        if state not in {"GATE", "ACCEPTING"}:
            self._require_gate(state)
        completed: list[str] = list(
            str(step)
            for step in persisted.get("completed_steps", ())
        )
        round_dir = self._round_dir()
        round_dir.mkdir(parents=True, exist_ok=True)
        decision_file = round_dir / "decision.md"

        if "decision" not in completed:
            self._write(decision_file, "accept\n")
            completed.append("decision")
            self._journal(completed, "decision")

        if "tick_todo" not in completed:
            try:
                tick_todo(
                    self.worktree / self.todo_path,
                    self.task_id,
                    "ACCEPTING",
                )
            except AcceptanceRecordError as error:
                raise GateTransactionError(str(error)) from error
            completed.append("tick_todo")
            self._journal(completed, "tick_todo")

        if "append_memory" not in completed:
            existing_commits = self._existing_commits()
            try:
                append_memory_entry(
                    self.worktree / self.memory_path,
                    "ACCEPTING",
                    memory_entry,
                    self.task_id,
                    self.criterion_ids,
                    existing_commits,
                )
            except AcceptanceRecordError as error:
                raise GateTransactionError(str(error)) from error
            completed.append("append_memory")
            self._journal(completed, "append_memory")

        if "commit" not in completed:
            staged_or_dirty = self._git("status", "--porcelain")
            if not staged_or_dirty and state == "ACCEPTING":
                commit_id = self._git("rev-parse", "HEAD")
            else:
                commit_id = self._commit(commit_message, "ACCEPTING")
            completed.append("commit")
            self._journal(
                completed,
                "commit",
                commit=commit_id,
            )
        else:
            commit_id = str(persisted.get("commit", ""))

        if "merge" not in completed:
            try:
                perform_fast_forward_merge(
                    self.repo,
                    self.base_branch,
                    self.branch,
                )
            except MergeError as error:
                raise GateTransactionError(str(error)) from error
            completed.append("merge")
            self._journal(
                completed,
                "merge",
                commit=commit_id,
                final_state="ACCEPTED",
            )

        self._persist_state(
            completed,
            state="ACCEPTED",
            commit=commit_id,
        )
        return GateTransactionResult(
            state="ACCEPTED",
            completed_steps=tuple(completed),
            commit=commit_id,
            merged=True,
        )

    def reject(
        self,
        state: str,
        note: str,
        commit_message: str,
        next_instructions: str,
    ) -> GateTransactionResult:
        """Reject and commit one gated round on the task branch."""
        self._require_gate(state)
        if not note.strip():
            raise GateTransactionError("reject requires a non-empty note")
        completed = ["decision"]
        round_dir = self._round_dir()
        round_dir.mkdir(parents=True, exist_ok=True)
        self._write(
            round_dir / "decision.md",
            f"reject\n\n{note.strip()}\n",
        )
        self._journal(completed, "decision", state="REJECTING")

        commit_id = self._commit(commit_message, "REJECTING")
        completed.append("commit_audit")
        self._journal(
            completed,
            "commit_audit",
            commit=commit_id,
            state="REJECTING",
        )

        self._write(round_dir / "next.md", next_instructions)
        self._git("add", str(round_dir / "next.md"))
        criteria_body = ", ".join(self.criterion_ids)
        next_message = (
            f"{self.task_id}: write next round instructions\n\n"
            f"{criteria_body}"
            if criteria_body
            else f"{self.task_id}: write next round instructions"
        )
        try:
            CommitValidator(
                self.task_id,
                self.criterion_ids,
            ).validate_commit(
                next_message,
                "REJECTING",
                human_contract_commit=False,
            )
        except CommitValidationError as error:
            raise GateTransactionError(str(error)) from error
        self._git("commit", "-m", next_message)
        commit_id = self._git("rev-parse", "HEAD")
        completed.append("next_instructions")
        self._journal(
            completed,
            "next_instructions",
            commit=commit_id,
            final_state="INSTRUCT",
        )
        self._persist_state(
            completed,
            state="INSTRUCT",
            commit=commit_id,
        )
        return GateTransactionResult(
            state="INSTRUCT",
            completed_steps=tuple(completed),
            commit=commit_id,
            merged=False,
        )

    def summary(self) -> object:
        """Render the gate summary from persisted evidence and review."""
        from gatekeep.cli import gate_summary
        state = self._read_state()
        if state.get("state") != "GATE":
            raise GateTransactionError(
                "gate summary is available only in GATE"
            )
        evidence_path = state.get("evidence_file")
        review_path = state.get("review_file")
        if not isinstance(evidence_path, str) or not isinstance(
            review_path,
            str,
        ):
            raise GateTransactionError(
                "GATE state lacks persisted evidence or review path"
            )
        try:
            evidence = json.loads(
                Path(evidence_path).read_text(encoding="utf-8")
            )
            review = json.loads(
                Path(review_path).read_text(encoding="utf-8")
            )
        except (OSError, json.JSONDecodeError) as error:
            raise GateTransactionError(
                f"cannot read persisted gate artifacts: {error}"
            ) from error
        if not isinstance(evidence, dict) or not isinstance(review, dict):
            raise GateTransactionError(
                "persisted gate artifacts must be JSON objects"
            )

        red = "pass" if evidence.get("red_result", {}).get(
            "passed"
        ) else "fail"
        green = "pass" if evidence.get("green_result", {}).get(
            "passed"
        ) else "fail"
        return gate_summary(
            task_id=self.task_id,
            round_number=int(state.get("round", self.round_number)),
            branch=str(state.get("branch", self.branch)),
            models_used=tuple(state.get("models_used", ())),
            criteria=tuple(state.get("criteria", self.criterion_ids)),
            red_green_results=(f"RED: {red}", f"GREEN: {green}"),
            diff_summary=dict(evidence["diff_stats"]),
            review={
                "score": review["overall_score"],
                "justification": review["overall_justification"],
                "findings": review.get("findings", ()),
            },
            loop_counts=dict(evidence["loop_counts"]),
            open_proposals=tuple(evidence.get("open_proposals", ())),
            rebaseline=evidence.get("rebaseline"),
        )

    def _require_gate(self, state: str) -> None:
        """Require a GATE state."""
        if state != "GATE":
            raise GateTransactionError(
                "accept/reject allowed only in GATE"
            )

    def _round_dir(self) -> Path:
        """Return the round audit directory."""
        return (
            self.worktree
            / self.audit_dir
            / self.task_id
            / f"round-{self.round_number}"
        )

    def _commit(self, message: str, state: str) -> str:
        """Validate and create one decision commit."""
        try:
            CommitValidator(
                self.task_id,
                self.criterion_ids,
            ).validate_commit(
                message,
                state,
                human_contract_commit=False,
            )
        except CommitValidationError as error:
            raise GateTransactionError(str(error)) from error
        self._git("add", "-A")
        try:
            self._git("commit", "-m", message)
        except GateTransactionError as error:
            if "nothing to commit" in str(error):
                existing = self._git(
                    "rev-parse",
                    "HEAD",
                )
                return existing
            raise
        return self._git("rev-parse", "HEAD")

    def _existing_commits(self) -> tuple[str, ...]:
        """Return commit IDs currently present on the branch."""
        output = self._git("rev-list", self.branch)
        return tuple(output.splitlines())

    def _write(self, path: Path, content: str) -> None:
        """Write one UTF-8 audit artifact."""
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    def _journal(
        self,
        completed: list[str],
        event: str,
        *,
        commit: str | None = None,
        final_state: str | None = None,
        state: str | None = None,
    ) -> None:
        """Journal one completed transaction step."""
        payload: dict[str, object] = {
            "event": event,
            "task_id": self.task_id,
            "round": self.round_number,
            "completed_steps": tuple(completed),
        }
        if commit:
            payload["commit"] = commit
        if final_state:
            payload["state"] = final_state
        TaskJournal(self.journal_file).append(payload)
        self._persist_state(
            completed,
            state=state or final_state or "ACCEPTING",
            commit=commit,
        )

    def _persist_state(
        self,
        completed: list[str],
        *,
        state: str,
        commit: str | None = None,
    ) -> None:
        """Persist idempotent gate progress."""
        payload: dict[str, object] = {
            "state": state,
            "completed_steps": list(completed),
            "task_id": self.task_id,
            "round": self.round_number,
        }
        if commit:
            payload["commit"] = commit
        TaskStateStore(self.state_file).write(payload)

    def _read_state(self) -> dict[str, object]:
        """Read persisted gate progress if present."""
        if not self.state_file.is_file():
            return {}
        try:
            loaded = json.loads(
                self.state_file.read_text(encoding="utf-8")
            )
        except (OSError, json.JSONDecodeError) as error:
            raise GateTransactionError(
                f"cannot read gate state: {error}"
            ) from error
        if not isinstance(loaded, dict):
            raise GateTransactionError("gate state must be an object")
        return loaded

    def _git(self, *arguments: str) -> str:
        """Run one deterministic Git command."""
        try:
            completed = subprocess.run(
                ["git", "-C", str(self.worktree), *arguments],
                check=True,
                capture_output=True,
                text=True,
            )
        except (OSError, subprocess.CalledProcessError) as error:
            detail = (
                error.stderr.strip() or error.stdout.strip()
                if isinstance(error, subprocess.CalledProcessError)
                else str(error)
            )
            raise GateTransactionError(
                f"git gate transaction failed: {detail}"
            ) from error
        return completed.stdout.strip()
