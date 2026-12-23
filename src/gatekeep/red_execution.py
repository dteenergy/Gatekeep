"""Gatekeep-owned RED test execution and verification."""

from dataclasses import dataclass
import hashlib
from fnmatch import fnmatch
import os
from pathlib import Path
import subprocess
from typing import Iterable, Mapping
import xml.etree.ElementTree as ElementTree

from gatekeep.verifiers import VerificationError, verify_red


class RedExecutionError(Exception):
    """Raised when Gatekeep cannot produce valid RED evidence."""


@dataclass(frozen=True)
class RedExecutionResult:
    """Authoritative result of one Gatekeep-owned RED run."""

    passed: bool
    source: str
    junit_xml: Path
    freeze_hashes: dict[str, str]
    stdout: str
    stderr: str
    returncode: int
    new_tests: tuple[str, ...]
    failure_types: dict[str, str]
    changed_paths: tuple[str, ...]
    criterion_tests: dict[str, tuple[str, ...]]
    timed_out: bool


class RedExecutor:
    """Run and verify the RED stage inside a task worktree."""

    def __init__(
        self,
        worktree: Path,
        test_command: tuple[str, ...],
        test_paths: tuple[str, ...],
        packet_criteria: tuple[str, ...],
        timeout_s: int,
    ) -> None:
        """Initialize one authoritative RED execution."""
        self.worktree = Path(worktree)
        self.test_command = tuple(test_command)
        self.test_paths = tuple(test_paths)
        self.packet_criteria = tuple(packet_criteria)
        self.timeout_s = timeout_s

    def run(
        self,
        changed_paths: Iterable[str],
        new_tests: Iterable[str],
        preexisting_tests_passed: bool,
        criterion_tests: Mapping[str, Iterable[str]],
        junit_xml: Path,
    ) -> RedExecutionResult:
        """Run pytest and verify that it is a valid RED result."""
        if self.timeout_s < 1:
            raise RedExecutionError("Gatekeep RED test run timed out")
        changed = tuple(changed_paths)
        new = tuple(new_tests)
        criteria = {
            criterion: tuple(tests)
            for criterion, tests in criterion_tests.items()
        }
        touched = _touched_test_files(
            self.worktree,
            changed,
            self.test_paths,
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
            raise RedExecutionError(
                f"Gatekeep RED test run timed out after "
                f"{self.timeout_s} seconds"
            ) from error
        except OSError as error:
            raise RedExecutionError(
                f"cannot run Gatekeep RED tests: {error}"
            ) from error

        if not Path(junit_xml).is_file():
            raise RedExecutionError(
                f"Gatekeep RED run did not produce JUnit XML: {junit_xml}"
            )
        try:
            failure_types, collected = _parse_junit(Path(junit_xml), new)
        except (OSError, ElementTree.ParseError) as error:
            raise RedExecutionError(
                f"cannot parse Gatekeep RED JUnit XML: {error}"
            ) from error

        try:
            verification = verify_red(
                changed_paths=changed,
                test_paths=self.test_paths,
                new_tests=new,
                failure_types=failure_types,
                preexisting_tests_passed=preexisting_tests_passed,
                criterion_tests=criteria,
                packet_criteria=self.packet_criteria,
                touched_test_files=touched,
                collected=collected,
                worktree=self.worktree,
            )
        except VerificationError as error:
            combined = "\n".join(
                part.strip()
                for part in (completed.stdout, completed.stderr)
                if part and part.strip()
            )
            snippet = combined[-2000:] if combined else ""
            detail = (
                f"invalid RED result: {error}\n{snippet}"
                if snippet
                else f"invalid RED result: {error}"
            )
            raise RedExecutionError(detail) from error

        return RedExecutionResult(
            passed=True,
            source="gatekeep",
            junit_xml=Path(junit_xml),
            freeze_hashes=verification.freeze_hashes,
            stdout=completed.stdout,
            stderr=completed.stderr,
            returncode=completed.returncode,
            new_tests=new,
            failure_types=failure_types,
            changed_paths=changed,
            criterion_tests=criteria,
            timed_out=False,
        )


def _matches_test_path(path: str, pattern: str) -> bool:
    """Return whether a normalized repo-relative path matches a test_paths glob."""
    normalized = pattern.replace("\\", "/").rstrip("/")
    if normalized.endswith("/**"):
        prefix = normalized[:-3]
        return path == prefix or path.startswith(f"{prefix}/")
    return fnmatch(path, normalized)


def _touched_test_files(
    worktree: Path,
    changed_paths: tuple[str, ...],
    test_paths: tuple[str, ...],
) -> tuple[Path, ...]:
    """Resolve changed test files after enforcing RED scope."""
    touched: list[Path] = []
    for relative in changed_paths:
        normalized = relative.replace("\\", "/")
        if not any(
            _matches_test_path(normalized, pattern)
            for pattern in test_paths
        ):
            raise RedExecutionError(
                f"RED diff touches paths outside test_paths: {relative}"
            )
        path = worktree / Path(relative)
        if path.suffix != ".py" or not path.is_file():
            continue
        touched.append(path)
    return tuple(touched)


def _parse_junit(
    junit_xml: Path,
    new_tests: tuple[str, ...],
) -> tuple[dict[str, str], bool]:
    """Classify new-test failures and reject collection failures."""
    root = ElementTree.parse(junit_xml).getroot()
    failure_types: dict[str, str] = {}
    cases = {
        _case_id(case): case
        for case in root.iter("testcase")
    }
    parent_map = {
        child: case
        for case in root.iter("testcase")
        for child in case
    }
    precedence = {
        "skipped": 0,
        "assertion": 1,
        "notimplemented": 2,
        "collection": 3,
    }
    collected = True
    for node in root.iter():
        if node.tag not in {"error", "failure", "skipped"}:
            continue
        parent = parent_map.get(node)
        if parent is None:
            if node.tag != "skipped":
                collected = False
            continue
        case_id = _case_id(parent)
        matched = next(
            (test for test in new_tests if _test_case_matches(case_id, test)),
            None,
        )
        if matched is None:
            continue
        candidate = "skipped" if node.tag == "skipped" else _failure_type(node)
        existing = failure_types.get(matched)
        if existing is None or precedence[candidate] > precedence[existing]:
            failure_types[matched] = candidate

    for test in new_tests:
        if test not in failure_types and _find_case(cases, test) is None:
            collected = False
    return failure_types, collected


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


def _find_case(
    cases: Mapping[str, ElementTree.Element],
    test: str,
) -> ElementTree.Element | None:
    """Find a JUnit case by exact or suffix identity."""
    if test in cases:
        return cases[test]
    matches = [
        case for key, case in cases.items()
        if _test_case_matches(key, test)
    ]
    return matches[0] if matches else None


def _test_case_matches(case_id: str, test: str) -> bool:
    """Match a JUnit case against a file or node pytest identifier."""
    if case_id == test or case_id.endswith(f"/{test}"):
        return True
    case_file, _, case_node = case_id.partition("::")
    test_file, separator, test_node = test.partition("::")
    test_stem = test_file[:-3] if test_file.endswith(".py") else test_file
    if "/" in test_file:
        file_matches = (
            case_file == test_file
            or case_file.endswith(f"/{test_file}")
            or case_file.startswith(f"{test_stem}/")
            or f"/{test_stem}/" in case_file
            or (
                "/" not in case_file
                and test_file.endswith(f"/{case_file}")
            )
            or (
                case_file.count("/") == 1
                and test_file.endswith(f"/{case_file.split('/', 1)[0]}.py")
            )
        )
    else:
        file_matches = (
            Path(case_file).name == Path(test_file).name
            or case_file.startswith(f"{test_stem}/")
            or f"/{test_stem}/" in case_file
        )
    if not file_matches:
        return False
    return not separator or case_node == test_node


def _failure_type(node: ElementTree.Element) -> str:
    """Classify one JUnit failure into RED verifier vocabulary."""
    header = " ".join(
        filter(
            None,
            (
                node.get("message", ""),
                node.get("type", ""),
            ),
        )
    ).lower()
    if (
        node.tag == "error"
        or "syntaxerror" in header
        or "importerror" in header
        or "modulenotfounderror" in header
        or "collection" in header
    ):
        return "collection"
    if "notimplemented" in header:
        return "notimplemented"
    return "assertion"
