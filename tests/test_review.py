import pytest

from gatekeep.review import ReviewReport, ReviewReportError, validate_review_report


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
