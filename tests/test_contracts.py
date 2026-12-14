from pathlib import Path

import pytest

from gatekeep.contracts import ContractParseError, parse_spec_criteria


@pytest.mark.criterion("AC-7")
def test_extracts_criterion_ids_and_text_to_next_heading(tmp_path: Path) -> None:
    spec_path = tmp_path / "SPEC.md"
    spec_path.write_text(
        "# Specification\n\n"
        "- **AC-1** First criterion text.\n"
        "  More detail.\n\n"
        "## Next section\n\n"
        "- **AC-2** Second criterion text.\n",
        encoding="utf-8",
    )

    criteria = parse_spec_criteria(spec_path)

    assert criteria["AC-1"].startswith("- **AC-1**")
    assert "More detail." in criteria["AC-1"]
    assert criteria["AC-2"].startswith("- **AC-2**")
    assert "Next section" not in criteria["AC-2"]


@pytest.mark.criterion("AC-7")
def test_supports_configurable_criterion_pattern(tmp_path: Path) -> None:
    spec_path = tmp_path / "SPEC.md"
    spec_path.write_text(
        "- **REQ-10** Custom criterion.\n\n"
        "- **REQ-11** Another criterion.\n",
        encoding="utf-8",
    )

    criteria = parse_spec_criteria(spec_path, r"REQ-[0-9]+")

    assert set(criteria) == {"REQ-10", "REQ-11"}
    assert "Custom criterion." in criteria["REQ-10"]


@pytest.mark.criterion("AC-7")
def test_duplicate_criterion_id_is_rejected(tmp_path: Path) -> None:
    spec_path = tmp_path / "SPEC.md"
    spec_path.write_text(
        "- **AC-8** First copy.\n\n"
        "- **AC-8** Second copy.\n",
        encoding="utf-8",
    )

    with pytest.raises(ContractParseError, match="duplicate.*AC-8"):
        parse_spec_criteria(spec_path)


@pytest.mark.criterion("AC-7")
def test_missing_spec_file_is_rejected(tmp_path: Path) -> None:
    spec_path = tmp_path / "missing-SPEC.md"

    with pytest.raises(ContractParseError, match="missing-SPEC.md"):
        parse_spec_criteria(spec_path)
