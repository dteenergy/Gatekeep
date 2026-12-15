"""Independent review validation and finding routing."""

from dataclasses import dataclass
from typing import Iterable, Mapping

from pydantic import ValidationError

from gatekeep.review import ReviewReportError, validate_review_report


class ReviewRoutingError(Exception):
    """Raised when a review report is invalid or inconsistent."""


@dataclass(frozen=True)
class ReviewRouting:
    """Validated review routing result."""

    valid: bool
    routes: dict[str, str]
    reasons: tuple[str, ...]


def validate_and_route_review(
    report: Mapping[str, object],
    in_scope_criteria: Iterable[str],
    known_criteria: Iterable[str],
    known_files: Iterable[str],
    evidence: Mapping[str, object],
    review_attempt: int = 1,
    review_max: int = 2,
    spec_requirement_ids: Iterable[str] = (),
) -> ReviewRouting:
    """Independently validate and route a review report."""
    known_criterion_set = set(known_criteria)
    in_scope = set(in_scope_criteria)
    known_file_set = set(known_files)
    spec_requirement_set = set(spec_requirement_ids)

    try:
        rubric = report.get("rubric", ())
        findings = report.get("findings", ())
        overall_refs = report.get("overall_refs", ())
        if not isinstance(rubric, tuple):
            rubric = tuple(rubric)
        if not isinstance(findings, tuple):
            findings = tuple(findings)
        if not isinstance(overall_refs, tuple):
            overall_refs = tuple(overall_refs)

        validate_review_report(
            task_id=str(report["task_id"]),
            round=int(report["round"]),
            rubric=rubric,
            overall_score=int(report["overall_score"]),
            overall_justification=str(report["overall_justification"]),
            overall_refs=overall_refs,
            findings=findings,
            verdict=str(report["verdict"]),
            min_score=int(report.get("min_score", 80)),
        )
    except (
        KeyError,
        TypeError,
        ValueError,
        ValidationError,
        ReviewReportError,
    ) as error:
        if review_attempt >= review_max:
            return ReviewRouting(
                valid=False,
                routes={},
                reasons=(f"invalid review: {error}",),
            )
        return ReviewRouting(
            valid=False,
            routes={},
            reasons=(f"invalid review: {error}",),
        )

    reasons: list[str] = []
    cited_criteria: set[str] = set()
    cited_files: set[str] = set()

    for score in rubric:
        if isinstance(score, Mapping):
            cited_criteria.update(
                str(ref)
                for ref in score.get("refs", ())
                if str(ref).startswith("AC-")
            )
            cited_files.update(
                str(ref)
                for ref in score.get("refs", ())
                if not str(ref).startswith("AC-")
            )

    findings_models = tuple(findings)
    for finding in findings_models:
        if not isinstance(finding, Mapping):
            continue
        criterion = str(finding.get("criterion", ""))
        cited_criteria.add(criterion)
        if criterion not in known_criterion_set:
            raise ReviewRoutingError(
                f"review cites nonexistent criterion {criterion}"
            )

        location = str(finding.get("location", ""))
        file_part = location.split(":", 1)[0]
        cited_files.add(file_part)
        if file_part and file_part not in known_file_set:
            raise ReviewRoutingError(
                f"review cites nonexistent file or line {location}"
            )

    for criterion in in_scope:
        if criterion not in cited_criteria:
            raise ReviewRoutingError(
                f"review omits in-scope criterion {criterion}"
            )

    for ref in overall_refs:
        ref_text = str(ref)
        if ref_text.startswith("AC-"):
            cited_criteria.add(ref_text)

    tests_passed = evidence.get("tests_passed")
    for finding in findings_models:
        if not isinstance(finding, Mapping):
            continue
        target = str(finding.get("target", ""))
        description = str(finding.get("description", "")).lower()
        if target == "tests":
            claims_failure = "fail" in description or "failing" in description
            if tests_passed is True and claims_failure:
                raise ReviewRoutingError(
                    f"review contradicts Gatekeep evidence: "
                    f"{finding.get('id', 'finding')} claims test failure"
                )

    routes: dict[str, str] = {}
    for finding in findings_models:
        if not isinstance(finding, Mapping):
            continue
        finding_id = str(finding.get("id", ""))
        target = str(finding.get("target", ""))
        criterion = str(finding.get("criterion", ""))

        if target == "spec" and (
            not spec_requirement_set or criterion not in spec_requirement_set
        ):
            routes[finding_id] = "BLOCKED"
        elif target == "tests":
            routes[finding_id] = "RED"
        elif target == "code":
            routes[finding_id] = "GREEN"
        elif target == "spec":
            routes[finding_id] = "BLOCKED"

    return ReviewRouting(valid=True, routes=routes, reasons=tuple(reasons))
