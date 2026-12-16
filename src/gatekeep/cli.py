"""Gatekeep CLI gate summary and decision guards."""

from dataclasses import dataclass


class GateSummaryError(Exception):
    """Raised when gate summary or decision input is invalid."""


@dataclass(frozen=True)
class GateSummary:
    """Rendered gate summary."""

    text: str
    full_hint: str
    line_count: int

    def __str__(self) -> str:
        """Return the summary text."""
        return self.text


def gate_summary(
    task_id: str,
    round_number: int,
    branch: str,
    models_used: tuple[str, ...],
    criteria: tuple[str, ...],
    red_green_results: tuple[str, ...],
    diff_summary: dict[str, int],
    review: dict[str, object],
    loop_counts: dict[str, int],
    open_proposals: tuple[str, ...],
    rebaseline: dict[str, object] | None,
) -> GateSummary:
    """Build the one-screen gate summary in required order."""
    text = (
        f"Task: {task_id}  Round: {round_number}  Branch: {branch}\n"
        f"Models: {', '.join(models_used)}\n"
        f"Criteria: {', '.join(criteria)}\n"
        f"Tests: {'; '.join(red_green_results)}\n"
        f"Diff: {diff_summary['files']} files, "
        f"+{diff_summary['added']} -{diff_summary['removed']}\n"
        f"Review: score={review['score']}; "
        f"justification={review['justification']}\n"
        f"Loop: red={loop_counts['red']} green={loop_counts['green']} "
        f"review={loop_counts['review']}\n"
        f"Proposals: {', '.join(open_proposals) if open_proposals else 'none'}\n"
    )
    if rebaseline is not None:
        text += f"Rebaseline: {rebaseline}\n"

    line_count = len(text.splitlines())
    if line_count > 24:
        raise GateSummaryError(
            "gate summary exceeds standard terminal page"
        )
    return GateSummary(
        text=text,
        full_hint="show --full",
        line_count=line_count,
    )


def accept_round(alias: str, state: str) -> dict[str, str]:
    """Accept a round only when it is in GATE."""
    if state != "GATE":
        raise GateSummaryError("accept/reject allowed only in GATE")
    return {"alias": alias, "decision": "accept"}


def reject_round(
    alias: str,
    state: str,
    note: str | None,
) -> dict[str, str]:
    """Reject a round only in GATE and with a note."""
    if state != "GATE":
        raise GateSummaryError("accept/reject allowed only in GATE")
    if note is None or not note.strip():
        raise GateSummaryError("reject requires --note")
    return {"alias": alias, "decision": "reject", "note": note}


def main() -> None:
    """Run the Gatekeep command-line interface."""
    raise NotImplementedError
