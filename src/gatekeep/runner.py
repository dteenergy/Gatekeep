"""Test runner evidence classification."""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class TestRunResult:
    """One test-run result."""

    __test__ = False

    passed: bool
    junit_xml: Path | None
    source: str
    timed_out: bool = False


class TestRunner:
    """Execute Gatekeep-owned and informational test runs."""

    def record_result(
        self,
        passed: bool,
        junit_xml: str | Path | None,
        source: str,
        timed_out: bool = False,
    ) -> TestRunResult:
        """Record a test result and classify it by evidence source."""
        if source not in {"gatekeep", "implementer"}:
            raise ValueError(f"unknown test result source: {source}")
        if source == "gatekeep" and junit_xml is None:
            raise ValueError("Gatekeep-owned test evidence requires JUnit XML")

        junit_path = Path(junit_xml) if junit_xml is not None else None
        return TestRunResult(
            passed=passed,
            junit_xml=junit_path,
            source=source,
            timed_out=timed_out,
        )

    def may_be_used_for_verdict(self, result: TestRunResult) -> bool:
        """Return whether a result is valid Gatekeep-owned verdict evidence."""
        return (
            result.source == "gatekeep"
            and result.junit_xml is not None
            and not result.timed_out
        )
