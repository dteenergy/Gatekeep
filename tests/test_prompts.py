import hashlib
from pathlib import Path

import pytest

from gatekeep.prompts import PromptResult, PromptTemplateError
import gatekeep.prompts as prompts


@pytest.mark.criterion("AC-84")
def test_prompt_parts_are_assembled_in_required_order(tmp_path: Path) -> None:
    role_file = tmp_path / "implementer.md"
    mode_file = tmp_path / "implementer.red.md"
    role_file.write_text("ROLE {project_alias} {task_id}", encoding="utf-8")
    mode_file.write_text("MODE RED", encoding="utf-8")

    result = prompts.assemble_prompt(
        role_file=role_file,
        mode_file=mode_file,
        context_bundle="CONTEXT",
        task_message="TASK",
        placeholders={
            "project_alias": "app",
            "task_id": "T038",
        },
    )

    assert isinstance(result, PromptResult)
    assert result.parts == (
        "ROLE app T038",
        "MODE RED",
        "CONTEXT",
        "TASK",
    )


@pytest.mark.criterion("AC-86")
def test_missing_placeholder_fails_without_partial_send(tmp_path: Path) -> None:
    role_file = tmp_path / "implementer.md"
    mode_file = tmp_path / "implementer.red.md"
    role_file.write_text("ROLE {project_alias} {unknown_placeholder}", encoding="utf-8")
    mode_file.write_text("MODE RED", encoding="utf-8")

    with pytest.raises(PromptTemplateError, match="unknown_placeholder"):
        prompts.assemble_prompt(
            role_file=role_file,
            mode_file=mode_file,
            context_bundle="CONTEXT",
            task_message="TASK",
            placeholders={"project_alias": "app"},
        )


@pytest.mark.criterion("AC-85")
def test_context_bundle_includes_only_role_mode_items() -> None:
    bundle = prompts.build_context_bundle(
        role="Implementer",
        mode="RED",
        packet={"task": "T038"},
        spec_sections=("AC-84", "AC-85"),
        write_files=("src/gatekeep/prompts.py",),
        frozen_tests=("tests/test_prompts.py",),
        red_evidence={"passed": False},
        excluded=("PRD.md", "MEMORY.md"),
    )

    assert "T038" in bundle
    assert "AC-84" in bundle
    assert "PRD.md" not in bundle
    assert "MEMORY.md" not in bundle


@pytest.mark.criterion("AC-87")
def test_prompt_files_are_recorded_with_sha256_hashes(tmp_path: Path) -> None:
    role_file = tmp_path / "implementer.md"
    mode_file = tmp_path / "implementer.red.md"
    role_file.write_text("ROLE", encoding="utf-8")
    mode_file.write_text("MODE", encoding="utf-8")

    result = prompts.assemble_prompt(
        role_file=role_file,
        mode_file=mode_file,
        context_bundle="CONTEXT",
        task_message="TASK",
        placeholders={},
    )

    assert result.prompt_hashes[str(role_file)] == hashlib.sha256(
        role_file.read_bytes()
    ).hexdigest()
    assert result.prompt_hashes[str(mode_file)] == hashlib.sha256(
        mode_file.read_bytes()
    ).hexdigest()


@pytest.mark.criterion("AC-88")
def test_project_prompt_is_appended_after_role_not_role_replacement(
    tmp_path: Path,
) -> None:
    role_file = tmp_path / "implementer.md"
    project_file = tmp_path / "implementer.project.md"
    mode_file = tmp_path / "implementer.red.md"
    role_file.write_text("ROLE", encoding="utf-8")
    project_file.write_text("PROJECT RULE", encoding="utf-8")
    mode_file.write_text("MODE", encoding="utf-8")

    result = prompts.assemble_prompt(
        role_file=role_file,
        mode_file=mode_file,
        context_bundle="CONTEXT",
        task_message="TASK",
        placeholders={},
        project_prompt_file=project_file,
    )

    assert result.parts[0] == "ROLE\nPROJECT RULE"
