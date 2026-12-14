from pathlib import Path

import pytest

from gatekeep.packet import InstructionPacket, PacketValidationError, validate_instruction_packet


def valid_arguments() -> dict[str, object]:
    """Build valid base packet arguments."""
    return {
        "task_id": "T012",
        "round": 1,
        "branch": "feature/Phase1-T012-Dashboard",
        "criteria": ("AC-31", "AC-32"),
        "tests_required": (
            {"criterion": "AC-31", "behaviour": "Proves the first behaviour"},
            {"criterion": "AC-32", "behaviour": "Proves the second behaviour"},
        ),
        "write_paths": ("src/app/dashboard/**", "tests/test_dashboard.py"),
        "done_conditions": ("Both behaviours pass",),
        "human_notes": "",
        "notes": "",
        "task_criteria": {"T012": ("AC-31", "AC-32")},
        "configured_write_paths": ("src/**", "tests/**"),
        "rework": False,
    }


@pytest.mark.criterion("AC-29")
def test_valid_instruction_packet_passes_validation() -> None:
    packet = validate_instruction_packet(**valid_arguments())

    assert isinstance(packet, InstructionPacket)
    assert packet.task_id == "T012"


@pytest.mark.criterion("AC-29")
def test_packet_rejects_criterion_not_assigned_to_task() -> None:
    arguments = valid_arguments()
    arguments["criteria"] = ("AC-31", "AC-33")

    with pytest.raises(PacketValidationError, match="AC-33"):
        validate_instruction_packet(**arguments)


@pytest.mark.criterion("AC-29")
def test_packet_requires_test_for_every_criterion() -> None:
    arguments = valid_arguments()
    arguments["tests_required"] = (
        {"criterion": "AC-31", "behaviour": "Proves the first behaviour"},
    )

    with pytest.raises(PacketValidationError, match="AC-32"):
        validate_instruction_packet(**arguments)


@pytest.mark.criterion("AC-29")
def test_packet_rejects_write_path_outside_configured_paths(tmp_path: Path) -> None:
    arguments = valid_arguments()
    arguments["write_paths"] = ("docs/PRD.md",)

    with pytest.raises(PacketValidationError, match="docs/PRD.md"):
        validate_instruction_packet(**arguments)


@pytest.mark.criterion("AC-29")
def test_rework_packet_requires_human_note_verbatim() -> None:
    arguments = valid_arguments()
    arguments["rework"] = True
    arguments["human_notes"] = "Add an empty-input test"

    packet = validate_instruction_packet(**arguments)

    assert packet.human_notes == "Add an empty-input test"


@pytest.mark.criterion("AC-29")
def test_rework_packet_rejects_missing_human_note() -> None:
    arguments = valid_arguments()
    arguments["rework"] = True
    arguments["human_notes"] = ""

    with pytest.raises(PacketValidationError, match="human.*note"):
        validate_instruction_packet(**arguments)
