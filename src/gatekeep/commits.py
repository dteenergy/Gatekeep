"""Commit message validation and gate commit policy."""

from dataclasses import dataclass


class CommitValidationError(Exception):
    """Raised when a commit is invalid."""


@dataclass(frozen=True)
class CommitDecision:
    """Result of validating a commit message."""

    allowed: bool
    message: str


class CommitValidator:
    """Validate task commit messages and commit timing."""

    def __init__(
        self,
        task_id: str,
        criterion_ids: tuple[str, ...],
    ) -> None:
        """Initialize task commit validation context."""
        self.task_id = task_id
        self.criterion_ids = set(criterion_ids)

    def validate_commit(
        self,
        message: str,
        state: str,
        human_contract_commit: bool,
    ) -> CommitDecision:
        """Validate commit timing and commit message content."""
        if (
            state not in {"ACCEPTING", "REJECTING", "BLOCKED"}
            and not human_contract_commit
        ):
            raise CommitValidationError(
                f"commit is not allowed before the human gate in state {state}"
            )
        if human_contract_commit:
            if not message.startswith("contracts: human revision"):
                raise CommitValidationError(
                    "human contract commit message must use the contracts template"
                )
            return CommitDecision(allowed=True, message=message)

        subject = message.split("\n", 1)[0]
        if len(subject) > 72:
            raise CommitValidationError("commit subject exceeds 72 characters")
        if not subject.startswith(f"{self.task_id}:"):
            raise CommitValidationError(
                f"commit subject must start with {self.task_id}:"
            )
        if "Co-authored-by:" in message or "Signed-off-by:" in message:
            raise CommitValidationError("commit message may not contain git trailers")

        body = message.partition("\n\n")[2]
        imported_criteria = [
            item
            for item in body.replace(",", " ").replace(".", " ").split()
            if item.startswith("AC-")
        ]
        for criterion_id in imported_criteria:
            if criterion_id not in self.criterion_ids:
                raise CommitValidationError(
                    f"commit body references criterion not in task: {criterion_id}"
                )

        return CommitDecision(allowed=True, message=message)

    def template_after_failures(
        self,
        invalid_messages: tuple[str, ...],
    ) -> str:
        """Return the template commit subject after two validation failures."""
        if len(invalid_messages) >= 2:
            return f"{self.task_id}: complete task {self.task_id}"
        raise CommitValidationError(
            "template commit requires two validation failures"
        )

    def validate_identity(
        self,
        author: str,
        configured_identity: str,
    ) -> bool:
        """Require commits to use the configured human git identity."""
        if author != configured_identity:
            raise CommitValidationError(
                f"commit identity mismatch: author {author} != "
                f"configured identity {configured_identity}"
            )
        return True
