"""Instruction packet schema and validation."""

from fnmatch import fnmatch
from typing import Iterable, Mapping

from pydantic import BaseModel, ConfigDict, Field


class PacketValidationError(Exception):
    """Raised when an instruction packet is invalid."""


class InstructionPacket(BaseModel):
    """Instruction packet for an Implementer task round."""

    model_config = ConfigDict(extra="forbid")

    task_id: str
    round: int = Field(gt=0)
    branch: str
    criteria: tuple[str, ...]
    tests_required: tuple["TestRequirement", ...]
    write_paths: tuple[str, ...]
    done_conditions: tuple[str, ...]
    human_notes: str = ""
    notes: str = ""


class TestRequirement(BaseModel):
    """A test requirement for one acceptance criterion."""

    model_config = ConfigDict(extra="forbid")

    criterion: str
    behaviour: str


InstructionPacket.model_rebuild()


def _write_path_is_within(
    packet_path: str,
    configured_path: str,
) -> bool:
    """Return whether a packet write glob is covered by a configured glob."""
    packet_path = packet_path.replace("\\", "/").rstrip("/")
    configured_path = configured_path.replace("\\", "/").rstrip("/")

    if packet_path == configured_path:
        return True
    if configured_path.endswith("/**"):
        prefix = configured_path[:-3]
        return packet_path == prefix or packet_path.startswith(f"{prefix}/")
    if configured_path == "**":
        return True
    return fnmatch(packet_path, configured_path)


def validate_instruction_packet(
    task_id: str,
    round: int,
    branch: str,
    criteria: Iterable[str],
    tests_required: Iterable[Mapping[str, str]],
    write_paths: Iterable[str],
    done_conditions: Iterable[str],
    task_criteria: Mapping[str, Iterable[str]],
    configured_write_paths: Iterable[str],
    rework: bool = False,
    human_notes: str = "",
    notes: str = "",
) -> InstructionPacket:
    """Validate an instruction packet against TODO and configuration."""
    criterion_tuple = tuple(criteria)
    test_tuple = tuple(
        TestRequirement.model_validate(requirement)
        for requirement in tests_required
    )
    write_path_tuple = tuple(write_paths)
    done_condition_tuple = tuple(done_conditions)

    assigned_criteria = set(task_criteria.get(task_id, ()))
    unassigned = [
        criterion
        for criterion in criterion_tuple
        if criterion not in assigned_criteria
    ]
    if unassigned:
        raise PacketValidationError(
            f"criteria not assigned to task {task_id}: {', '.join(unassigned)}"
        )

    tested_criteria = {
        requirement.criterion
        for requirement in test_tuple
    }
    missing_tests = [
        criterion
        for criterion in criterion_tuple
        if criterion not in tested_criteria
    ]
    if missing_tests:
        raise PacketValidationError(
            f"missing tests_required entry for: {', '.join(missing_tests)}"
        )

    configured = tuple(configured_write_paths)
    outside_paths = [
        packet_path
        for packet_path in write_path_tuple
        if not any(
            _write_path_is_within(packet_path, configured_path)
            for configured_path in configured
        )
    ]
    if outside_paths:
        raise PacketValidationError(
            f"write_paths outside configured paths: {', '.join(outside_paths)}"
        )

    if rework and not human_notes:
        raise PacketValidationError(
            "rework packet requires human rejection note"
        )

    return InstructionPacket(
        task_id=task_id,
        round=round,
        branch=branch,
        criteria=criterion_tuple,
        tests_required=test_tuple,
        write_paths=write_path_tuple,
        done_conditions=done_condition_tuple,
        human_notes=human_notes,
        notes=notes,
    )
