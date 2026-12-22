"""Gatekeep-owned GREEN test execution and verification."""

from dataclasses import dataclass
import os
from pathlib import Path
import subprocess
from typing import Iterable, Mapping
import xml.etree.ElementTree as ElementTree

from gatekeep.verifiers import VerificationError, verify_green


class GreenExecutionError(Exception):
    """Raised when Gatekeep cannot produce valid GREEN evidence."""

    def __init__(
        self,
        message: str,
        *,
        failing_tests: tuple[str, ...] = (),
        output: str = "",
    ) -> None:
        """Initialize a GREEN execution error with optional test details."""
        super().__init__(message)
        self.failing_tests = tuple(failing_tests)
        self.output = output


@dataclass(frozen=True)
class GreenExecutionResult:
    """Authoritative result of one Gatekeep-owned GREEN run."""

    passed: bool
    source: str
    junit_xml: Path
    verified_frozen_hashes: dict[str, str]
    stdout: str
    stderr: str
    returncode: int
    changed_paths: tuple[str, ...]
    timed_out: bool


class GreenExecutor:
    """Run and verify the GREEN stage inside a task worktree."""

    def __init__(
        self,
        worktree: Path,
        test_command: tuple[str, ...],
        write_paths: tuple[str, ...],
        frozen_hashes: Mapping[str, str],
        timeout_s: int,
    ) -> None:
        """Initialize one authoritative GREEN execution."""
        self.worktree = Path(worktree)
        self.test_command = tuple(test_command)
        self.write_paths = tuple(write_paths)
        self.frozen_hashes = dict(frozen_hashes)
        self.timeout_s = timeout_s

    def run(
        self,
        changed_paths: Iterable[str],
        preexisting_tests: Iterable[str],
        junit_xml: Path,
    ) -> GreenExecutionResult:
        """Run pytest and verify that it is a valid GREEN result."""
        if self.timeout_s < 1:
            raise GreenExecutionError("Gatekeep GREEN test run timed out")
        changed = tuple(changed_paths)
        preexisting = tuple(preexisting_tests)
        current_tests = {
            relative: self.worktree / Path(relative)
            for relative in self.frozen_hashes
            if (self.worktree / Path(relative)).is_file()
        }
        removed = any(
            not (self.worktree / Path(relative)).is_file()
            for relative in preexisting
        )
        if removed:
            raise GreenExecutionError(
                "GREEN removed a pre-existing test"
            )

        command = [
            *self.test_command,
            f"--junitxml={Path(junit_xml)}",
        ]
        try:
            completed = subprocess.run(
                command,
                cwd=self.worktree,
                check=False,
                capture_output=True,
                text=True,
                timeout=self.timeout_s,
                shell=False,
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            )
        except subprocess.TimeoutExpired as error:
            raise GreenExecutionError(
                f"Gatekeep GREEN test run timed out after "
                f"{self.timeout_s} seconds"
            ) from error
        except OSError as error:
            raise GreenExecutionError(
                f"cannot run Gatekeep GREEN tests: {error}"
            ) from error

        if not Path(junit_xml).is_file():
            raise GreenExecutionError(
                f"Gatekeep GREEN run did not produce JUnit XML: {junit_xml}"
            )
        try:
            skipped = _skipped_preexisting(
                Path(junit_xml),
                preexisting,
            )
        except (OSError, ElementTree.ParseError) as error:
            raise GreenExecutionError(
                f"cannot parse Gatekeep GREEN JUnit XML: {error}"
            ) from error

        try:
            verification = verify_green(
                frozen_hashes=self.frozen_hashes,
                current_test_files=current_tests,
                all_tests_passed=completed.returncode == 0,
                changed_paths=changed,
                write_paths=self.write_paths,
                preexisting_test_removed=removed,
                preexisting_test_skipped=skipped,
            )
        except VerificationError as error:
            failing = _failing_tests(Path(junit_xml))
            combined = "\n".join(
                part.strip()
                for part in (completed.stdout, completed.stderr)
                if part and part.strip()
            )
            snippet = combined[-2000:] if combined else ""
            detail = (
                f"invalid GREEN result: {error}\n{snippet}"
                if snippet and completed.returncode != 0
                else f"invalid GREEN result: {error}"
            )
            raise GreenExecutionError(
                detail,
                failing_tests=failing,
                output=snippet,
            ) from error

        return GreenExecutionResult(
            passed=True,
            source="gatekeep",
            junit_xml=Path(junit_xml),
            verified_frozen_hashes=verification.verified_frozen_hashes,
            stdout=completed.stdout,
            stderr=completed.stderr,
            returncode=completed.returncode,
            changed_paths=changed,
            timed_out=False,
        )


def _skipped_preexisting(
    junit_xml: Path,
    preexisting_tests: tuple[str, ...],
) -> bool:
    """Return whether a pre-existing test appears skipped in JUnit."""
    root = ElementTree.parse(junit_xml).getroot()
    for case in root.iter("testcase"):
        if case.find("skipped") is None:
            continue
        case_id = _case_id(case)
        case_file, _, case_node = case_id.partition("::")
        for test in preexisting_tests:
            test_file, separator, test_node = test.partition("::")
            if "/" in test_file:
                file_matches = (
                    case_file == test_file
                    or case_file.endswith(f"/{test_file}")
                )
            else:
                file_matches = Path(case_file).name == Path(test_file).name
            if file_matches and (not separator or case_node == test_node):
                return True
    return False


def _failing_tests(junit_xml: Path) -> tuple[str, ...]:
    """Return sorted failing or errored testcase IDs from a JUnit XML file."""
    try:
        root = ElementTree.parse(junit_xml).getroot()
    except (OSError, ElementTree.ParseError):
        return ()
    failing: list[str] = []
    for case in root.iter("testcase"):
        if case.find("failure") is not None or case.find("error") is not None:
            case_id = _case_id(case)
            if case_id:
                failing.append(case_id)
    return tuple(sorted(set(failing)))


def _case_id(case: ElementTree.Element) -> str:
    """Return pytest-style testcase identity from JUnit attributes."""
    file_attr = case.get("file", "")
    classname = case.get("classname", "")
    name = case.get("name", "")
    if file_attr:
        path = file_attr.replace("\\", "/")
    else:
        path = classname.replace(".", "/") + ".py" if classname else ""
    return f"{path}::{name}" if path else name
