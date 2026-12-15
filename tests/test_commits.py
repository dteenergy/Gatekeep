import pytest

from gatekeep.commits import CommitDecision, CommitValidationError, CommitValidator


@pytest.mark.criterion("AC-49")
def test_commit_before_gate_is_rejected_except_contract_commit() -> None:
    validator = CommitValidator(task_id="T023", criterion_ids=("AC-49", "AC-50", "AC-51"))

    with pytest.raises(CommitValidationError, match="gate"):
        validator.validate_commit(
            message="T023: add commit rules",
            state="GREEN_VERIFY",
            human_contract_commit=False,
        )

    contract = validator.validate_commit(
        message="contracts: human revision for T023",
        state="BLOCKED",
        human_contract_commit=True,
    )
    assert isinstance(contract, CommitDecision)


@pytest.mark.criterion("AC-50")
def test_valid_commit_subject_and_body_are_accepted() -> None:
    validator = CommitValidator(task_id="T023", criterion_ids=("AC-49", "AC-50"))

    result = validator.validate_commit(
        message="T023: add commit rules\n\nImplement AC-49 and AC-50.",
        state="ACCEPTING",
        human_contract_commit=False,
    )

    assert result.allowed is True
    assert result.message.startswith("T023:")


@pytest.mark.criterion("AC-50")
@pytest.mark.parametrize(
    "message",
    [
        "Add commit rules",
        "T023: " + ("x" * 80),
        "T023: add rules\n\nCo-authored-by: Someone <someone@example.com>",
        "T023: add rules\n\nReferences AC-99.",
    ],
)
def test_invalid_commit_message_is_rejected(message: str) -> None:
    validator = CommitValidator(task_id="T023", criterion_ids=("AC-49", "AC-50"))

    with pytest.raises(CommitValidationError):
        validator.validate_commit(
            message=message,
            state="ACCEPTING",
            human_contract_commit=False,
        )


@pytest.mark.criterion("AC-50")
def test_two_validation_failures_use_template_message() -> None:
    validator = CommitValidator(task_id="T023", criterion_ids=("AC-49", "AC-50"))

    assert validator.template_after_failures(
        invalid_messages=("bad one", "bad two")
    ) == "T023: complete task T023"


@pytest.mark.criterion("AC-51")
def test_commit_identity_must_be_user_git_identity() -> None:
    validator = CommitValidator(task_id="T023", criterion_ids=("AC-51",))

    assert validator.validate_identity(
        author="Developer",
        configured_identity="Developer",
    ) is True

    with pytest.raises(CommitValidationError, match="identity"):
        validator.validate_identity(
            author="Model",
            configured_identity="Developer",
        )
