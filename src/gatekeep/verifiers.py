"""RED and GREEN verification for Gatekeep."""

from dataclasses import dataclass
from fnmatch import fnmatch
import hashlib
from pathlib import Path
from typing import Iterable, Mapping


class VerificationError(Exception):
    """Raised when RED or GREEN verification fails."""


@dataclass(frozen=True)
class RedVerification:
    """Successful RED verification result."""

    freeze_hashes: dict[str, str]


@dataclass(frozen=True)
class GreenVerification:
    """Successful GREEN verification result."""

    verified_frozen_hashes: dict[str, str]


def _path_matches(path: str, patterns: Iterable[str]) -> bool:
    """Return whether a repo-relative path matches a configured glob."""
    normalized = path.replace("\\", "/")
    for pattern in patterns:
        normalized_pattern = pattern.replace("\\", "/").rstrip("/")
        if fnmatch(normalized, normalized_pattern):
            return True
        if normalized_pattern.endswith("/**"):
            prefix = normalized_pattern[:-3]
            if normalized == prefix or normalized.startswith(f"{prefix}/"):
                return True
    return False


def verify_red(
    changed_paths: Iterable[str],
    test_paths: Iterable[str],
    new_tests: Iterable[str],
    failure_types: Mapping[str, str],
    preexisting_tests_passed: bool,
    criterion_tests: Mapping[str, Iterable[str]],
    packet_criteria: Iterable[str],
    touched_test_files: Iterable[Path],
    collected: bool = True,
    worktree: Path | None = None,
) -> RedVerification:
    """Verify RED evidence and freeze touched test files."""
    changed = tuple(changed_paths)
    test_globs = tuple(test_paths)
    outside_test_scope = [
        path for path in changed
        if not _path_matches(path, test_globs)
    ]
    if outside_test_scope:
        raise VerificationError(
            f"RED diff touches paths outside test_paths: "
            f"{', '.join(outside_test_scope)}"
        )
    if not collected:
        raise VerificationError("RED tests were not all collected")
    if not preexisting_tests_passed:
        raise VerificationError("pre-existing tests did not pass in RED")

    new_test_names = tuple(new_tests)
    for test_name in new_test_names:
        failure_type = failure_types.get(test_name)
        if failure_type not in {"assertion", "notimplemented", "notimplementederror"}:
            if failure_type == "skipped":
                raise VerificationError(
                    f"RED failure type is invalid for {test_name}: skipped "
                    "(do not use pytest.skip/xfail in RED; tests must fail "
                    "with AssertionError or NotImplementedError)"
                )
            raise VerificationError(
                f"RED failure type is invalid for {test_name}: "
                f"{failure_type or 'missing'}"
            )

    for criterion in packet_criteria:
        if not tuple(criterion_tests.get(criterion, ())):
            raise VerificationError(
                f"packet criterion {criterion} has no RED test"
            )

    freeze_hashes: dict[str, str] = {}
    root = Path(worktree).resolve() if worktree is not None else Path.cwd().resolve()
    for test_file in touched_test_files:
        test_path = Path(test_file)
        try:
            relative_name = test_path.resolve().relative_to(root).as_posix()
        except ValueError:
            parts = test_path.parts
            if "tests" in parts:
                tests_index = parts.index("tests")
                relative_name = Path(*parts[tests_index:]).as_posix()
            else:
                relative_name = test_path.name
        freeze_hashes[relative_name] = hashlib.sha256(
            test_path.read_bytes()
        ).hexdigest()

    return RedVerification(freeze_hashes=freeze_hashes)


def verify_green(
    frozen_hashes: Mapping[str, str],
    current_test_files: Mapping[str, Path],
    all_tests_passed: bool,
    changed_paths: Iterable[str],
    write_paths: Iterable[str],
    preexisting_test_removed: bool,
    preexisting_test_skipped: bool,
) -> GreenVerification:
    """Verify GREEN evidence against frozen tests and allowed writes."""
    for relative_path, frozen_hash in frozen_hashes.items():
        test_file = current_test_files.get(relative_path)
        if test_file is None:
            raise VerificationError(
                f"frozen test file missing: {relative_path}"
            )
        current_hash = hashlib.sha256(
            test_file.read_bytes()
        ).hexdigest()
        if current_hash != frozen_hash:
            raise VerificationError(
                f"frozen test changed during GREEN: {relative_path}"
            )

    if not all_tests_passed:
        raise VerificationError("GREEN test suite did not pass")

    write_globs = tuple(write_paths)
    outside_write_scope = [
        path for path in changed_paths
        if not _path_matches(path, write_globs)
    ]
    if outside_write_scope:
        raise VerificationError(
            f"GREEN diff touches paths outside write_paths: "
            f"{', '.join(outside_write_scope)}"
        )

    if preexisting_test_removed:
        raise VerificationError("GREEN removed a pre-existing test")
    if preexisting_test_skipped:
        raise VerificationError("GREEN skipped a pre-existing test")

    return GreenVerification(
        verified_frozen_hashes=dict(frozen_hashes)
    )
