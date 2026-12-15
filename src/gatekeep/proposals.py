"""Contract proposal validation and gate decisions."""

from dataclasses import dataclass
from pathlib import Path
import re


class ProposalError(Exception):
    """Raised when a contract proposal is invalid."""


@dataclass(frozen=True)
class ContractProposal:
    """A stored contract edit proposal."""

    proposal_id: str
    file: str
    diff: str
    reason: str
    criterion_ids: tuple[str, ...]
    status: str = "open"


def propose_contract_edit(
    file: str,
    diff: str,
    reason: str,
    criterion_ids: tuple[str, ...],
    known_criteria: tuple[str, ...],
    current_text: str | None = None,
) -> ContractProposal:
    """Validate a proposal against clean diff and criterion rules."""
    if not diff.strip():
        raise ProposalError("diff cannot be empty")

    if "@@" not in diff:
        mentioned = re.findall(r"AC-[0-9]+", diff)
        if mentioned:
            raise ProposalError(
                f"diff does not apply cleanly; criterion {mentioned[0]} "
                "is missing a unified-diff hunk"
            )
        raise ProposalError("diff does not apply cleanly; missing unified-diff hunk")

    contract_path = Path(file)
    if contract_path.name not in {"PRD.md", "SPEC.md"}:
        raise ProposalError(f"proposal file must be PRD.md or SPEC.md: {file}")

    if current_text is None:
        if contract_path.is_file():
            current_text = contract_path.read_text(encoding="utf-8")
        else:
            current_text = ""

    unchanged_markers = re.findall(r"^[ ]([^+-].*)$", diff, flags=re.MULTILINE)
    removal_markers = re.findall(r"^-(?!-)(.*)$", diff, flags=re.MULTILINE)
    if removal_markers:
        for removed_line in removal_markers:
            removed_text = removed_line.lstrip(" ")
            if removed_text and removed_text not in current_text:
                raise ProposalError(
                    f"diff does not apply cleanly; missing original line: "
                    f"{removed_text}"
                )
    elif unchanged_markers:
        for unchanged_line in unchanged_markers:
            if unchanged_line and unchanged_line not in current_text:
                raise ProposalError(
                    f"diff does not apply cleanly; missing context: "
                    f"{unchanged_line}"
                )

    known = set(known_criteria)
    added_criterion_matches = set()
    added_lines = re.findall(r"^\+(?!\+\+)(.*)$", diff, flags=re.MULTILINE)
    for added_line in added_lines:
        added_criterion_matches.update(
            re.findall(r"AC-[0-9]+", added_line)
        )
    for criterion_id in criterion_ids:
        if criterion_id not in known and criterion_id not in added_criterion_matches:
            raise ProposalError(
                f"criterion ID not found or not added by diff: {criterion_id}"
            )

    if not criterion_ids:
        raise ProposalError("proposal must cite at least one criterion ID")

    return ContractProposal(
        proposal_id="P-000",
        file=file,
        diff=diff,
        reason=reason,
        criterion_ids=tuple(criterion_ids),
        status="open",
    )


def store_contract_proposal(
    audit_dir: Path,
    task_id: str,
    round_number: int,
    proposal_id: str,
    file: str,
    diff: str,
    reason: str,
    criterion_ids: tuple[str, ...],
) -> ContractProposal:
    """Store an accepted proposal in the round audit directory."""
    proposal_dir = (
        Path(audit_dir)
        / task_id
        / f"round-{round_number}"
        / "proposals"
    )
    proposal_dir.mkdir(parents=True, exist_ok=True)
    proposal_file = proposal_dir / f"{proposal_id}.md"
    content = (
        f"# Contract Proposal {proposal_id}\n\n"
        f"status: open\n"
        f"file: {file}\n"
        f"reason: {reason}\n"
        f"criterion_ids: {', '.join(criterion_ids)}\n\n"
        f"```diff\n{diff}\n```\n"
    )
    with proposal_file.open("w", encoding="utf-8") as stored_file:
        stored_file.write(content)

    return ContractProposal(
        proposal_id=proposal_id,
        file=file,
        diff=diff,
        reason=reason,
        criterion_ids=criterion_ids,
        status="open",
    )


def decide_contract_proposal(
    proposal: ContractProposal,
    decision: str,
) -> ContractProposal:
    """Update a proposal status according to the human gate decision."""
    if decision not in {"apply", "reject", "defer"}:
        raise ProposalError(f"unknown proposal decision: {decision}")
    status = {
        "apply": "applied",
        "reject": "rejected",
        "defer": "open",
    }[decision]
    return ContractProposal(
        proposal_id=proposal.proposal_id,
        file=proposal.file,
        diff=proposal.diff,
        reason=proposal.reason,
        criterion_ids=proposal.criterion_ids,
        status=status,
    )


def apply_contract_proposal(
    proposal_id: str,
    file: str,
    diff: str,
    human_author: str,
) -> dict[str, object]:
    """Return metadata for a separate human-authored contract commit."""
    if not human_author.strip():
        raise ProposalError("human author is required")
    return {
        "proposal_id": proposal_id,
        "file": file,
        "diff": diff,
        "author": human_author,
        "separate_contract_commit": True,
    }
