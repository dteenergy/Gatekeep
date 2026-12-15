from pathlib import Path

import pytest

from gatekeep.proposals import ContractProposal, ProposalError
import gatekeep.proposals as proposals


@pytest.mark.criterion("AC-14")
def test_accepts_clean_diff_and_existing_or_added_criterion(tmp_path: Path) -> None:
    contract = tmp_path / "SPEC.md"
    contract.write_text("- **AC-31** Existing behavior.\n", encoding="utf-8")
    diff = "@@ -1 +1,2 @@\n - **AC-31** Existing behavior.\n+ - **AC-31** Revised behavior.\n+ - **AC-33** Added behavior.\n"

    proposal = proposals.propose_contract_edit(
        file=str(contract),
        diff=diff,
        reason="Clarify empty input",
        criterion_ids=("AC-31", "AC-33"),
        known_criteria=("AC-31",),
    )

    assert isinstance(proposal, ContractProposal)
    assert proposal.status == "open"


@pytest.mark.criterion("AC-14")
def test_rejects_diff_that_does_not_apply() -> None:
    with pytest.raises(ProposalError, match="diff"):
        proposals.propose_contract_edit(
            file="SPEC.md",
            diff="@@ -1 +1 @@\n-Missing original\n+Replacement\n",
            reason="Invalid replacement",
            criterion_ids=("AC-31",),
            known_criteria=("AC-31",),
            current_text="- **AC-31** Existing behavior.\n",
        )


@pytest.mark.criterion("AC-14")
def test_rejects_unknown_existing_criterion() -> None:
    with pytest.raises(ProposalError, match="AC-99"):
        proposals.propose_contract_edit(
            file="SPEC.md",
            diff="+ - **AC-99** Unknown\n",
            reason="Unknown criterion",
            criterion_ids=("AC-99",),
            known_criteria=("AC-31",),
            current_text="- **AC-31** Existing behavior.\n",
        )


@pytest.mark.criterion("AC-15")
def test_accepted_proposal_is_stored_open(tmp_path: Path) -> None:
    audit_dir = tmp_path / ".gatekeep"
    proposal = proposals.store_contract_proposal(
        audit_dir=audit_dir,
        task_id="T012",
        round_number=1,
        proposal_id="P-001",
        file="SPEC.md",
        diff="@@ -1 +1 @@\n-old\n+new\n",
        reason="Clarify behavior",
        criterion_ids=("AC-31",),
    )

    stored = audit_dir / "T012" / "round-1" / "proposals" / "P-001.md"
    assert stored.is_file()
    assert proposal.status == "open"
    assert "status: open" in stored.read_text(encoding="utf-8")


@pytest.mark.criterion("AC-16")
@pytest.mark.parametrize(
    ("decision", "expected_status"),
    [
        ("apply", "applied"),
        ("reject", "rejected"),
        ("defer", "open"),
    ],
)
def test_human_gate_decision_updates_status(
    decision: str,
    expected_status: str,
) -> None:
    proposal = ContractProposal(
        proposal_id="P-001",
        file="SPEC.md",
        diff="@@ -1 +1 @@\n-old\n+new\n",
        reason="Clarify behavior",
        criterion_ids=("AC-31",),
    )

    result = proposals.decide_contract_proposal(proposal, decision)

    assert result.status == expected_status


@pytest.mark.criterion("AC-16")
def test_apply_requires_separate_contract_commit_metadata() -> None:
    result = proposals.apply_contract_proposal(
        proposal_id="P-001",
        file="SPEC.md",
        diff="@@ -1 +1 @@\n-old\n+new\n",
        human_author="Human Developer",
    )

    assert result["separate_contract_commit"] is True
    assert result["author"] == "Human Developer"
