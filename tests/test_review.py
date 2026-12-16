import pytest

from gatekeep.review import ReviewReport, ReviewReportError, validate_review_report
from gatekeep.review_routing import ReviewRouting, ReviewRoutingError, validate_and_route_review


def valid_arguments() -> dict[str, object]:
    """Build a valid review report argument set."""
    return {
        "task_id": "T012",
        "round": 1,
        "rubric": (
            {
                "dimension": "coverage",
                "score": 90,
                "justification": "All task criteria are covered",
                "refs": ("AC-31",),
            },
            {
                "dimension": "conformance",
                "score": 85,
                "justification": "Implementation follows SPEC",
                "refs": ("src/app.py",),
            },
        ),
        "overall_score": 88,
        "overall_justification": "Strong implementation; see AC-31",
        "overall_refs": ("AC-31",),
        "findings": (),
        "verdict": "pass",
        "min_score": 80,
    }


@pytest.mark.criterion("AC-41")
@pytest.mark.criterion("AC-42")
def test_valid_review_report_passes() -> None:
    report = validate_review_report(**valid_arguments())

    assert isinstance(report, ReviewReport)
    assert report.verdict == "pass"


@pytest.mark.criterion("AC-41")
def test_rubric_dimension_requires_nonempty_justification() -> None:
    arguments = valid_arguments()
    rubric = list(arguments["rubric"])
    rubric[0] = {
        "dimension": "coverage",
        "score": 90,
        "justification": " ",
        "refs": ("AC-31",),
    }
    arguments["rubric"] = tuple(rubric)

    with pytest.raises(ReviewReportError, match="coverage"):
        validate_review_report(**arguments)


@pytest.mark.criterion("AC-41")
def test_rubric_dimension_requires_reference() -> None:
    arguments = valid_arguments()
    rubric = list(arguments["rubric"])
    rubric[0] = {
        "dimension": "coverage",
        "score": 90,
        "justification": "Criteria are covered",
        "refs": (),
    }
    arguments["rubric"] = tuple(rubric)

    with pytest.raises(ReviewReportError, match="coverage"):
        validate_review_report(**arguments)


@pytest.mark.criterion("AC-41")
def test_overall_score_requires_justification_and_reference() -> None:
    arguments = valid_arguments()
    arguments["overall_justification"] = ""
    arguments["overall_refs"] = ()

    with pytest.raises(ReviewReportError, match="overall"):
        validate_review_report(**arguments)


@pytest.mark.criterion("AC-42")
def test_blocking_finding_forces_fail_verdict() -> None:
    arguments = valid_arguments()
    arguments["findings"] = (
        {
            "id": "F-1",
            "severity": "blocking",
            "target": "code",
            "criterion": "AC-31",
            "location": "src/app.py:42",
            "description": "Criterion is not implemented",
        },
    )
    arguments["verdict"] = "pass"

    with pytest.raises(ReviewReportError, match="blocking"):
        validate_review_report(**arguments)


@pytest.mark.criterion("AC-42")
def test_score_below_minimum_forces_fail_verdict() -> None:
    arguments = valid_arguments()
    arguments["overall_score"] = 79
    arguments["verdict"] = "pass"

    with pytest.raises(ReviewReportError, match="min_score"):
        validate_review_report(**arguments)


@pytest.mark.criterion("AC-43")
def test_routing_rejects_nonexistent_criterion() -> None:
    report = valid_arguments()
    report["findings"] = (
        {
            "id": "F-1",
            "severity": "major",
            "target": "code",
            "criterion": "AC-99",
            "location": "src/app.py:42",
            "description": "Bad behavior",
        },
    )

    with pytest.raises(ReviewRoutingError, match="AC-99"):
        validate_and_route_review(
            report=report,
            in_scope_criteria=("AC-31", "AC-32"),
            known_criteria=("AC-31", "AC-32"),
            known_files=("src/app.py",),
            evidence={"tests_passed": True},
        )


@pytest.mark.criterion("AC-43")
def test_routing_rejects_omitted_in_scope_criterion() -> None:
    report = valid_arguments()

    with pytest.raises(ReviewRoutingError, match="AC-32"):
        validate_and_route_review(
            report=report,
            in_scope_criteria=("AC-31", "AC-32"),
            known_criteria=("AC-31", "AC-32"),
            known_files=("src/app.py",),
            evidence={"tests_passed": True},
        )


@pytest.mark.criterion("AC-43")
def test_routing_rejects_contradictory_test_evidence() -> None:
    report = valid_arguments()
    report["findings"] = (
        {
            "id": "F-1",
            "severity": "major",
            "target": "tests",
            "criterion": "AC-31",
            "location": "tests/test_feature.py:10",
            "description": "Claims the suite is failing",
        },
    )

    with pytest.raises(ReviewRoutingError, match="evidence"):
        validate_and_route_review(
            report=report,
            in_scope_criteria=("AC-31",),
            known_criteria=("AC-31",),
            known_files=("src/app.py", "tests/test_feature.py"),
            evidence={"tests_passed": True},
        )


@pytest.mark.criterion("AC-42")
def test_routing_uses_trusted_minimum_score() -> None:
    report = valid_arguments()
    report["overall_score"] = 85
    report["verdict"] = "pass"
    report["min_score"] = 0

    routing = validate_and_route_review(
        report=report,
        in_scope_criteria=("AC-31",),
        known_criteria=("AC-31",),
        known_files=("src/app.py",),
        evidence={"tests_passed": True},
        min_score=90,
    )

    assert routing.valid is False
    assert "min_score" in routing.reasons[0]


@pytest.mark.criterion("AC-43")
def test_routing_rejects_nonexistent_rubric_references() -> None:
    report = valid_arguments()
    report["rubric"] = (
        {
            "dimension": "coverage",
            "score": 90,
            "justification": "Claims coverage",
            "refs": ("AC-99",),
        },
    )

    with pytest.raises(ReviewRoutingError, match="AC-99"):
        validate_and_route_review(
            report=report,
            in_scope_criteria=("AC-31",),
            known_criteria=("AC-31",),
            known_files=("src/app.py",),
            evidence={"tests_passed": True},
        )


@pytest.mark.criterion("AC-43")
def test_routing_rejects_nonexistent_rubric_file() -> None:
    report = valid_arguments()
    report["rubric"] = (
        {
            "dimension": "coverage",
            "score": 90,
            "justification": "Claims coverage",
            "refs": ("src/missing.py",),
        },
    )

    with pytest.raises(ReviewRoutingError, match="src/missing.py"):
        validate_and_route_review(
            report=report,
            in_scope_criteria=("AC-31",),
            known_criteria=("AC-31",),
            known_files=("src/app.py",),
            evidence={"tests_passed": True},
        )


@pytest.mark.criterion("AC-44")
def test_invalid_report_routing_returns_to_review() -> None:
    routing = validate_and_route_review(
        report=valid_arguments(),
        in_scope_criteria=("AC-31",),
        known_criteria=("AC-31", "AC-32"),
        known_files=("src/app.py",),
        evidence={"tests_passed": True},
        review_attempt=2,
        review_max=2,
    )

    assert isinstance(routing, ReviewRouting)
    assert routing.valid is True
    assert routing.routes == {}


@pytest.mark.criterion("AC-44")
@pytest.mark.parametrize(
    ("target", "expected_route"),
    [
        ("tests", "RED"),
        ("code", "GREEN"),
    ],
)
def test_valid_fail_findings_route_to_red_or_green(
    target: str,
    expected_route: str,
) -> None:
    report = valid_arguments()
    report["overall_score"] = 70
    report["verdict"] = "fail"
    report["findings"] = (
        {
            "id": "F-1",
            "severity": "blocking",
            "target": target,
            "criterion": "AC-31",
            "location": "src/app.py:42",
            "description": "Behavior is missing",
        },
    )

    routing = validate_and_route_review(
        report=report,
        in_scope_criteria=("AC-31",),
        known_criteria=("AC-31",),
        known_files=("src/app.py",),
        evidence={"tests_passed": False},
    )

    assert routing.valid is True
    assert routing.routes["F-1"] == expected_route


@pytest.mark.criterion("AC-45")
def test_spec_requirement_finding_routes_to_human() -> None:
    report = valid_arguments()
    report["findings"] = (
        {
            "id": "F-1",
            "severity": "major",
            "target": "spec",
            "criterion": "AC-31",
            "location": "SPEC.md:99",
            "description": "Adds a requirement not present in SPEC",
        },
    )

    routing = validate_and_route_review(
        report=report,
        in_scope_criteria=("AC-31",),
        known_criteria=("AC-31",),
        known_files=("src/app.py", "SPEC.md"),
        evidence={"tests_passed": True},
        spec_requirement_ids=("AC-31",),
    )

    assert routing.routes["F-1"] == "BLOCKED"
