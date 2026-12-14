"""Contract parsing for Gatekeep target repositories."""

from pathlib import Path
import re


class ContractParseError(Exception):
    """Raised when a contract cannot be parsed."""


def parse_spec_criteria(
    spec_path: Path,
    criterion_pattern: str = r"AC-[0-9]+",
) -> dict[str, str]:
    """Extract acceptance criteria from a SPEC document."""
    if not spec_path.is_file():
        raise ContractParseError(f"SPEC file not found: {spec_path}")

    try:
        with spec_path.open("r", encoding="utf-8") as spec_file:
            text = spec_file.read()
    except OSError as error:
        raise ContractParseError(
            f"cannot read SPEC file {spec_path}: {error}"
        ) from error

    try:
        criterion_regex = re.compile(criterion_pattern)
    except re.error as error:
        raise ContractParseError(
            f"invalid criterion pattern {criterion_pattern!r}: {error}"
        ) from error

    matches = list(criterion_regex.finditer(text))
    criteria: dict[str, str] = {}

    for index, match in enumerate(matches):
        criterion_id = match.group(0)
        if criterion_id in criteria:
            raise ContractParseError(
                f"duplicate criterion ID: {criterion_id}"
            )

        line_start = text.rfind("\n", 0, match.start()) + 1
        start = line_start
        boundary = len(text)

        if index + 1 < len(matches):
            boundary = matches[index + 1].start()

        preceding_heading_level = 0
        for heading_match in re.finditer(
            r"(?m)^#{1,6}[ \t]+.*$",
            text[:start],
        ):
            heading_text = heading_match.group(0)
            preceding_heading_level = len(heading_text) - len(
                heading_text.lstrip("#")
            )

        if preceding_heading_level:
            for heading_match in re.finditer(
                r"(?m)^#{1,6}[ \t]+.*$",
                text[start:],
            ):
                heading_start = start + heading_match.start()
                heading_text = heading_match.group(0)
                heading_level = len(heading_text) - len(
                    heading_text.lstrip("#")
                )
                if heading_start > start and heading_level <= preceding_heading_level:
                    boundary = min(boundary, heading_start)
                    break

        criterion_text = text[start:boundary].strip()
        criteria[criterion_id] = criterion_text

    return criteria
