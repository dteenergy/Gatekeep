"""Review report schema and verdict validation."""

from typing import Iterable, Literal, Mapping

from pydantic import BaseModel, ConfigDict, Field


class ReviewReportError(Exception):
    """Raised when a review report is invalid."""


class RubricScore(BaseModel):
    """Score and justification for one rubric dimension."""

    model_config = ConfigDict(extra="forbid")

    dimension: str
    score: int = Field(ge=0, le=100)
    justification: str
    refs: tuple[str, ...]


class ReviewFinding(BaseModel):
    """One review finding."""

    model_config = ConfigDict(extra="forbid")

    id: str
    severity: Literal["blocking", "major", "minor"]
    target: Literal["tests", "code", "spec"]
    criterion: str
    location: str
    description: str


class ReviewReport(BaseModel):
    """Validated reviewer report."""

    model_config = ConfigDict(extra="forbid")

    task_id: str
    round: int = Field(gt=0)
    rubric: tuple[RubricScore, ...]
    overall_score: int = Field(ge=0, le=100)
    overall_justification: str
    overall_refs: tuple[str, ...]
    findings: tuple[ReviewFinding, ...]
    verdict: Literal["pass", "fail"]


def validate_review_report(
    task_id: str,
    round: int,
    rubric: Iterable[Mapping[str, object]],
    overall_score: int,
    overall_justification: str,
    overall_refs: Iterable[str],
    findings: Iterable[Mapping[str, object]],
    verdict: str,
    min_score: int,
) -> ReviewReport:
    """Validate review evidence and verdict consistency."""
    rubric_scores = tuple(
        RubricScore.model_validate(score)
        for score in rubric
    )
    finding_models = tuple(
        ReviewFinding.model_validate(finding)
        for finding in findings
    )
    overall_ref_tuple = tuple(overall_refs)

    for rubric_score in rubric_scores:
        if not rubric_score.justification.strip():
            raise ReviewReportError(
                f"rubric dimension {rubric_score.dimension} lacks a justification"
            )
        if not rubric_score.refs:
            raise ReviewReportError(
                f"rubric dimension {rubric_score.dimension} lacks references"
            )

    if not overall_justification.strip():
        raise ReviewReportError(
            "overall score lacks an overall justification"
        )
    if not overall_ref_tuple:
        raise ReviewReportError(
            "overall score lacks references"
        )

    has_blocking_finding = any(
        finding.severity == "blocking"
        for finding in finding_models
    )
    required_verdict = (
        "fail"
        if has_blocking_finding or overall_score < min_score
        else "pass"
    )
    if verdict not in {"pass", "fail"}:
        raise ReviewReportError(f"invalid verdict: {verdict}")
    if verdict != required_verdict:
        contradiction = (
            "blocking finding"
            if has_blocking_finding
            else f"overall_score below min_score ({min_score})"
        )
        raise ReviewReportError(
            f"verdict contradicts {contradiction}"
        )

    return ReviewReport(
        task_id=task_id,
        round=round,
        rubric=rubric_scores,
        overall_score=overall_score,
        overall_justification=overall_justification,
        overall_refs=overall_ref_tuple,
        findings=finding_models,
        verdict=verdict,
    )
