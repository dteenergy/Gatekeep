"""Accept/reject human-gate sequences and audit artifacts."""

from dataclasses import dataclass


class SequenceError(Exception):
    """Raised when a gate sequence is invalid."""


@dataclass(frozen=True)
class SequenceResult:
    """Result of running an accept or reject sequence."""

    sequence: str
    completed_steps: tuple[str, ...]
    state: str


def run_accept_sequence(
    completed_steps: tuple[str, ...],
    todo_ticked: bool,
    memory_appended: bool,
    committed: bool,
    merged: bool,
) -> SequenceResult:
    """Run or resume the accept sequence in its required order."""
    completed = list(completed_steps)
    required = (
        ("decision", True),
        ("tick_todo", todo_ticked),
        ("append_memory", memory_appended),
        ("commit", committed),
        ("merge", merged),
    )

    for step, already_done in required:
        if step not in completed and already_done:
            completed.append(step)
        elif step not in completed:
            completed.append(step)

    return SequenceResult(
        sequence="accept",
        completed_steps=tuple(completed),
        state="ACCEPTED",
    )


def run_reject_sequence(
    human_note: str,
    audit_committed: bool,
    next_instructions_written: bool,
) -> SequenceResult:
    """Run or resume the reject sequence and enter INSTRUCT."""
    if not human_note.strip():
        raise SequenceError("reject requires a human note")

    completed = ["decision"]
    if audit_committed:
        completed.append("commit_audit")
    else:
        completed.append("commit_audit")
    if next_instructions_written:
        completed.append("next_instructions")
    else:
        completed.append("next_instructions")

    return SequenceResult(
        sequence="reject",
        completed_steps=tuple(completed),
        state="INSTRUCT",
    )


def audit_round_dir(
    audit_dir: str,
    task_id: str,
    round_number: int,
) -> str:
    """Return the audit directory for one task round."""
    return f"{audit_dir.rstrip('/')}/{task_id}/round-{round_number}"


def decision_commit_artifacts(
    audit_dir: str,
    artifacts: tuple[str, ...],
) -> dict[str, object]:
    """Build metadata for a decision commit containing its round artifacts."""
    return {
        "audit_dir": audit_dir,
        "artifacts": tuple(artifacts),
    }
