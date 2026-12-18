"""Production review submission, validation, and routing."""

from dataclasses import dataclass
from typing import Iterable, Mapping

from gatekeep.review_routing import (
    ReviewRoutingError,
    validate_and_route_review,
)


class ReviewOrchestrationError(Exception):
    """Raised when production review orchestration cannot continue."""


@dataclass(frozen=True)
class ReviewDecision:
    """Independent result of validating one review report."""

    action: str
    valid: bool
    routes: dict[str, str]
    reasons: tuple[str, ...]
    attempts: int


def orchestrate_review(
    report: Mapping[str, object],
    in_scope_criteria: Iterable[str],
    known_criteria: Iterable[str],
    known_files: Iterable[str],
    evidence: Mapping[str, object],
    review_attempt: int,
    review_max: int,
    min_score: int,
    spec_requirement_ids: Iterable[str] = (),
) -> ReviewDecision:
    """Validate a production review and choose the next action."""
    if review_attempt < 1:
        raise ReviewOrchestrationError(
            "review attempt must be positive"
        )
    if review_max < 1:
        raise ReviewOrchestrationError(
            "review_max must be positive"
        )

    try:
        routing = validate_and_route_review(
            report=report,
            in_scope_criteria=in_scope_criteria,
            known_criteria=known_criteria,
            known_files=known_files,
            evidence=evidence,
            review_attempt=review_attempt,
            review_max=review_max,
            spec_requirement_ids=spec_requirement_ids,
            min_score=min_score,
        )
    except ReviewRoutingError as error:
        return ReviewDecision(
            action=(
                "review_to_blocked"
                if review_attempt >= review_max
                else "retry_review"
            ),
            valid=False,
            routes={},
            reasons=(f"invalid review: {error}",),
            attempts=review_attempt,
        )

    if not routing.valid:
        return ReviewDecision(
            action=(
                "review_to_blocked"
                if review_attempt >= review_max
                else "retry_review"
            ),
            valid=False,
            routes={},
            reasons=routing.reasons,
            attempts=review_attempt,
        )

    route_values = set(routing.routes.values())
    if "BLOCKED" in route_values:
        action = "review_to_blocked"
    elif "RED" in route_values and "GREEN" in route_values:
        action = "review_to_blocked"
        reasons = (
            *routing.reasons,
            "review findings require conflicting RED and GREEN routes",
        )
        return ReviewDecision(
            action=action,
            valid=False,
            routes=dict(routing.routes),
            reasons=reasons,
            attempts=review_attempt,
        )
    elif "RED" in route_values:
        action = "review_to_red"
    elif "GREEN" in route_values:
        action = "review_to_green"
    else:
        action = "review_valid"

    return ReviewDecision(
        action=action,
        valid=True,
        routes=dict(routing.routes),
        reasons=routing.reasons,
        attempts=review_attempt,
    )
