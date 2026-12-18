import pytest

from gatekeep.review_orchestration import (
    ReviewOrchestrationError,
    orchestrate_review,
)


def report(
    verdict: str = "pass",
    score: int = 90,
    findings: tuple[dict[str, object], ...] = (),
) -> dict[str, object]:
    """Build one valid review report."""
    return {
        "task_id": "T056",
        "round": 1,
        "rubric": (
            {
                "dimension": "coverage",
                "score": score,
                "justification": "All in-scope behavior is covered",
                "refs": ("AC-1",),
            },
        ),
        "overall_score": score,
        "overall_justification": "Review evidence supports the score",
        "overall_refs": ("AC-1",),
        "findings": findings,
        "verdict": verdict,
    }


def route(
    review: dict[str, object],
    *,
    attempt: int = 1,
    review_max: int = 2,
):
    """Run review orchestration with common context."""
    return orchestrate_review(
        review,
        in_scope_criteria=("AC-1",),
        known_criteria=("AC-1",),
        known_files=("src/app.py", "tests/test_app.py"),
        evidence={"tests_passed": True},
        review_attempt=attempt,
        review_max=review_max,
        min_score=80,
        spec_requirement_ids=("AC-1",),
    )


@pytest.mark.criterion("AC-96")
@pytest.mark.criterion("AC-44")
def test_valid_pass_routes_to_gate() -> None:
    decision = route(report())

    assert decision.action == "review_valid"
    assert decision.valid is True
    assert decision.routes == {}
    assert decision.attempts == 1


@pytest.mark.criterion("AC-96")
@pytest.mark.parametrize(
    ("target", "expected"),
    [
        ("tests", "RED"),
        ("code", "GREEN"),
        ("spec", "BLOCKED"),
    ],
)
def test_valid_findings_route_deterministically(
    target: str,
    expected: str,
) -> None:
    review = report(
        verdict="fail",
        score=70,
        findings=(
            {
                "id": "F-1",
                "severity": "blocking",
                "target": target,
                "criterion": "AC-1",
                "location": "src/app.py:4",
                "description": "Behavior is not implemented",
            },
        ),
    )

    decision = route(review)

    assert decision.valid is True
    assert decision.action == f"review_to_{expected.lower()}"
    assert decision.routes == {"F-1": expected}


@pytest.mark.criterion("AC-96")
def test_invalid_review_retries_below_limit() -> None:
    review = report()
    review["overall_refs"] = ()

    decision = route(review, attempt=1, review_max=2)

    assert decision.valid is False
    assert decision.action == "retry_review"
    assert decision.attempts == 1
    assert decision.reasons


@pytest.mark.criterion("AC-96")
def test_invalid_review_blocks_at_limit() -> None:
    review = report()
    review["overall_refs"] = ()

    decision = route(review, attempt=2, review_max=2)

    assert decision.valid is False
    assert decision.action == "review_to_blocked"
    assert decision.attempts == 2


@pytest.mark.criterion("AC-96")
def test_spec_requirement_not_in_contract_cannot_reach_implementer() -> None:
    review = report(
        verdict="fail",
        score=70,
        findings=(
            {
                "id": "F-1",
                "severity": "major",
                "target": "spec",
                "criterion": "AC-1",
                "location": "SPEC.md:20",
                "description": "A missing requirement must be decided by the human",
            },
        ),
    )
    review["rubric"][0]["refs"] = ("AC-1",)

    decision = orchestrate_review(
        review,
        in_scope_criteria=("AC-1",),
        known_criteria=("AC-1",),
        known_files=("src/app.py", "SPEC.md"),
        evidence={"tests_passed": True},
        review_attempt=1,
        review_max=2,
        min_score=80,
        spec_requirement_ids=(),
    )

    assert decision.action == "review_to_blocked"
    assert decision.routes == {"F-1": "BLOCKED"}


@pytest.mark.criterion("AC-96")
def test_mixed_red_and_green_findings_block_for_human_routing() -> None:
    review = report(
        verdict="fail",
        score=70,
        findings=(
            {
                "id": "F-1",
                "severity": "blocking",
                "target": "tests",
                "criterion": "AC-1",
                "location": "tests/test_app.py:4",
                "description": "Test behavior is missing",
            },
            {
                "id": "F-2",
                "severity": "blocking",
                "target": "code",
                "criterion": "AC-1",
                "location": "src/app.py:4",
                "description": "Implementation behavior is missing",
            },
        ),
    )

    decision = route(review)

    assert decision.valid is False
    assert decision.action == "review_to_blocked"
    assert decision.routes == {"F-1": "RED", "F-2": "GREEN"}


@pytest.mark.criterion("AC-96")
def test_zero_or_negative_review_attempt_is_rejected() -> None:
    with pytest.raises(ReviewOrchestrationError, match="attempt"):
        route(report(), attempt=0, review_max=2)
    with pytest.raises(ReviewOrchestrationError, match="review_max"):
        route(report(), attempt=1, review_max=0)
