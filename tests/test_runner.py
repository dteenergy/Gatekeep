import pytest

from gatekeep.runner import TestRunResult, TestRunner


@pytest.mark.criterion("AC-36")
def test_gatekeep_owned_run_is_verdict_evidence() -> None:
    runner = TestRunner()

    result = runner.record_result(
        passed=True,
        junit_xml="artifacts/junit.xml",
        source="gatekeep",
    )

    assert isinstance(result, TestRunResult)
    assert result.source == "gatekeep"
    assert result.passed is True
    assert result.junit_xml is not None
    assert runner.may_be_used_for_verdict(result) is True


@pytest.mark.criterion("AC-36")
def test_implementer_run_is_marked_informational() -> None:
    runner = TestRunner()

    result = runner.record_result(
        passed=True,
        junit_xml="informational.xml",
        source="implementer",
    )

    assert result.source == "implementer"
    assert runner.may_be_used_for_verdict(result) is False


@pytest.mark.criterion("AC-36")
def test_gatekeep_run_requires_junit_xml() -> None:
    runner = TestRunner()

    with pytest.raises(ValueError, match="JUnit"):
        runner.record_result(
            passed=True,
            junit_xml=None,
            source="gatekeep",
        )


@pytest.mark.criterion("AC-36")
def test_timeout_is_not_usable_as_pass_evidence() -> None:
    runner = TestRunner()

    result = runner.record_result(
        passed=False,
        junit_xml="artifacts/junit.xml",
        source="gatekeep",
        timed_out=True,
    )

    assert result.timed_out is True
    assert runner.may_be_used_for_verdict(result) is False
