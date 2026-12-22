"""Production contract proposal and rebaseline orchestration."""

from dataclasses import dataclass
import json
from pathlib import Path
import re
import subprocess
from typing import Mapping

from gatekeep.impact import (
    ImpactError,
    apply_selective_unfreeze,
    build_impact_report,
    superseded_task,
)
from gatekeep.persistence import TaskStateStore
from gatekeep.proposals import (
    ContractProposal,
    ProposalError,
    decide_contract_proposal,
)
from gatekeep.rebaseline import (
    RebaselineError,
    check_rebaseline,
    compute_contract_diff,
    human_contract_commit,
)


class RebaselineOrchestrationError(Exception):
    """Raised when contract rebaseline cannot be completed safely."""


@dataclass(frozen=True)
class RebaselineResult:
    """Persisted result of one production rebaseline."""

    state: str
    restart_stage: str
    remaining_frozen: tuple[str, ...]
    unfrozen: tuple[str, ...]
    contract_commit: str
    superseded: bool


class RebaselineOrchestrator:
    """Detect, commit, diff, and continue from contract changes."""

    def __init__(
        self,
        repo: Path,
        state_file: Path,
        audit_dir: Path,
    ) -> None:
        """Initialize one task rebaseline context."""
        self.repo = Path(repo)
        self.state_file = Path(state_file)
        self.audit_dir = Path(audit_dir)

    def run(
        self,
        task_id: str,
        human_author: str,
        recorded_hashes: Mapping[str, str],
        current_hashes: Mapping[str, str],
        old_criteria: Mapping[str, str],
        new_criteria: Mapping[str, str],
        old_todo: str,
        new_todo: str,
        frozen_tests: Mapping[str, Mapping[str, str]],
        accounted_criteria: tuple[str, ...],
        restart_stage: str,
        earliest_required_stage: str,
        current_task_ids: tuple[str, ...],
    ) -> RebaselineResult:
        """Execute one complete human-authored rebaseline."""
        try:
            should_rebaseline = check_rebaseline(
                blocked=True,
                recorded_hashes=recorded_hashes,
                current_hashes=current_hashes,
                note="contract revision",
            )
        except RebaselineError as error:
            raise RebaselineOrchestrationError(str(error)) from error
        if not should_rebaseline:
            raise RebaselineOrchestrationError(
                "no contract change requires rebaseline"
            )

        changed_contracts = tuple(
            name
            for name in current_hashes
            if recorded_hashes.get(name) != current_hashes.get(name)
        )
        contract = human_contract_commit(
            task_id,
            human_author,
            changed_contracts,
        )
        try:
            diff = compute_contract_diff(
                old_criteria,
                new_criteria,
                old_todo,
                new_todo,
                task_id,
            )
            impact = build_impact_report(
                task_id,
                diff.criteria,
                tuple(new_criteria),
                restart_stage,
                accounted_criteria=accounted_criteria,
                earliest_required_stage=earliest_required_stage,
            )
        except (ImpactError, RebaselineError) as error:
            raise RebaselineOrchestrationError(str(error)) from error

        freeze = apply_selective_unfreeze(
            {
                test: dict(metadata)
                for test, metadata in frozen_tests.items()
            },
            diff.criteria,
        )
        superseded = superseded_task(task_id, current_task_ids)

        self._git("add", "--", *changed_contracts)
        self._git(
            "-c",
            f"user.name={contract['author']}",
            "-c",
            f"user.email={_safe_email(str(contract['author']))}",
            "commit",
            "-m",
            str(contract["message"]),
        )
        contract_commit = self._git("rev-parse", "HEAD")

        self.audit_dir.mkdir(parents=True, exist_ok=True)
        self._write_json(
            self.audit_dir / "contract_diff.json",
            {
                "criteria": diff.criteria,
                "todo_changes": diff.todo_changes,
            },
        )
        self._write_json(
            self.audit_dir / "impact.json",
            {
                "task_id": impact.task_id,
                "in_scope": list(impact.in_scope),
                "restart_stage": impact.restart_stage,
                "affected_accepted_tasks": list(
                    impact.affected_accepted_tasks
                ),
                "remaining_frozen": list(freeze.remaining_frozen),
                "unfrozen": list(freeze.unfrozen),
            },
        )
        TaskStateStore(self.state_file).write(
            {
                "state": str(superseded["state"])
                if superseded["state"] == "SUPERSEDED"
                else restart_stage,
                "contract_commit": contract_commit,
                "remaining_frozen": list(freeze.remaining_frozen),
                "unfrozen": list(freeze.unfrozen),
                "rebaseline": True,
            }
        )

        return RebaselineResult(
            state=(
                "SUPERSEDED"
                if superseded["state"] == "SUPERSEDED"
                else restart_stage
            ),
            restart_stage=impact.restart_stage,
            remaining_frozen=freeze.remaining_frozen,
            unfrozen=freeze.unfrozen,
            contract_commit=contract_commit,
            superseded=superseded["state"] == "SUPERSEDED",
        )

    def decide_proposal(
        self,
        proposal_file: Path,
        decision: str,
    ) -> str:
        """Persist and apply/reject/defer a stored proposal decision."""
        path = Path(proposal_file)
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as error:
            raise RebaselineOrchestrationError(
                f"cannot read proposal {path}: {error}"
            ) from error
        match = re.search(
            r"^status: (open|applied|rejected)\s*$",
            text,
            flags=re.MULTILINE,
        )
        if match is None:
            raise RebaselineOrchestrationError(
                f"proposal lacks status: {path}"
            )
        proposal = ContractProposal(
            proposal_id=path.stem,
            file=self._extract_line(text, "file"),
            diff=self._extract_diff(text),
            reason=self._extract_line(text, "reason"),
            criterion_ids=tuple(
                item.strip()
                for item in self._extract_line(
                    text,
                    "criterion_ids",
                ).split(",")
                if item.strip()
            ),
            status=match.group(1),
        )
        if proposal.status != "open":
            raise RebaselineOrchestrationError(
                f"proposal {proposal.proposal_id} is already {proposal.status}"
            )
        try:
            decided = decide_contract_proposal(proposal, decision)
        except ProposalError as error:
            raise RebaselineOrchestrationError(str(error)) from error
        updated = re.sub(
            r"^status: .+$",
            f"status: {decided.status}",
            text,
            count=1,
            flags=re.MULTILINE,
        )
        path.write_text(updated, encoding="utf-8")
        return decided.status

    @staticmethod
    def _extract_line(text: str, key: str) -> str:
        """Extract one proposal metadata line."""
        match = re.search(
            rf"^{re.escape(key)}: (.+)$",
            text,
            flags=re.MULTILINE,
        )
        if match is None:
            raise RebaselineOrchestrationError(
                f"proposal lacks {key}"
            )
        return match.group(1).strip()

    @staticmethod
    def _extract_diff(text: str) -> str:
        """Extract a proposal unified diff block."""
        match = re.search(
            r"```diff\n(.*?)\n```",
            text,
            flags=re.DOTALL,
        )
        if match is None:
            raise RebaselineOrchestrationError(
                "proposal lacks diff block"
            )
        return match.group(1)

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
            raise RebaselineOrchestrationError(
                f"git rebaseline operation failed: {detail}"
            ) from error
        return completed.stdout.strip()

    @staticmethod
    def _write_json(path: Path, payload: object) -> None:
        """Write one deterministic JSON audit artifact."""
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(payload, sort_keys=True, indent=2) + "\n",
            encoding="utf-8",
        )


def _safe_email(author: str) -> str:
    """Create a deterministic non-authenticating Git email."""
    normalized = re.sub(
        r"[^a-z0-9]+",
        ".",
        author.lower(),
    ).strip(".")
    return f"{normalized or 'human'}@localhost"
