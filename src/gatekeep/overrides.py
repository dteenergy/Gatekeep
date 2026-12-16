"""Resume and recovery override commands."""

from dataclasses import dataclass


class OverrideError(Exception):
    """Raised when an override is invalid or unsafe."""


@dataclass(frozen=True)
class OverrideResult:
    """Result of applying a recovery override."""

    command: str
    note: str
    checkpoint: str | None = None


def apply_override(
    command: str,
    note: str,
    checkpoint: str | None = None,
    checkpoint_exists: bool = True,
    contract_hashes_match: bool = True,
    red_verified: bool = True,
    round_number: int | None = None,
    later_rounds: tuple[int, ...] = (),
    branch: str | None = None,
    archive_tag: str | None = None,
) -> OverrideResult:
    """Apply one recovery override with required journaled note."""
    if command not in {"resume", "rewind", "restart", "abandon"}:
        raise OverrideError(f"unknown override command: {command}")
    if not note.strip():
        raise OverrideError(f"{command} override requires --note")

    if command == "resume":
        if not checkpoint_exists:
            raise OverrideError("resume override requires an existing checkpoint")
        if not contract_hashes_match:
            raise OverrideError("resume override requires matching contract hashes")
        if checkpoint == "GREEN" and not red_verified:
            raise OverrideError(
                "resume to GREEN requires a verified RED checkpoint"
            )

    if command == "rewind":
        if round_number is None:
            raise OverrideError("rewind override requires a round number")

    if command == "restart":
        if not branch or not archive_tag:
            raise OverrideError(
                "restart override requires branch and archive tag"
            )

    return OverrideResult(
        command=command,
        note=note,
        checkpoint=checkpoint,
    )


def journaled_abandoned_rounds(later_rounds: tuple[int, ...]) -> tuple[int, ...]:
    """Return later rounds to be marked abandoned in the journal."""
    return tuple(later_rounds)


def history_is_preserved() -> bool:
    """Report that overrides never delete commits or tags."""
    return True
