"""Prompt assembly and context bundle rendering."""

from dataclasses import dataclass
import hashlib
from pathlib import Path
import re
from typing import Iterable, Mapping


class PromptTemplateError(Exception):
    """Raised when a prompt template cannot be rendered safely."""


@dataclass(frozen=True)
class PromptResult:
    """Rendered prompt and trace evidence."""

    parts: tuple[str, str, str, str]
    prompt_hashes: dict[str, str]


def _read_and_validate_template(
    template_file: Path,
    placeholders: Mapping[str, object],
) -> str:
    """Read one template and replace only known placeholders."""
    if not template_file.is_file():
        raise PromptTemplateError(
            f"PROMPT_TEMPLATE_ERROR: template file not found: {template_file}"
        )
    text = template_file.read_text(encoding="utf-8")
    referenced = set(re.findall(r"\{([A-Za-z_][A-Za-z0-9_]*)\}", text))
    missing = referenced - set(placeholders)
    if missing:
        raise PromptTemplateError(
            f"PROMPT_TEMPLATE_ERROR: missing placeholder: "
            f"{sorted(missing)[0]}"
        )
    unknown = set(placeholders) - referenced
    del unknown

    rendered = text
    for key, value in placeholders.items():
        rendered = rendered.replace("{" + key + "}", str(value))
    return rendered


def assemble_prompt(
    role_file: Path,
    mode_file: Path,
    context_bundle: str,
    task_message: str,
    placeholders: Mapping[str, object],
    project_prompt_file: Path | None = None,
) -> PromptResult:
    """Assemble role, mode, context, and task prompt in required order."""
    role_text = _read_and_validate_template(
        Path(role_file),
        placeholders,
    )
    if project_prompt_file is not None:
        project_path = Path(project_prompt_file)
        if project_path.is_file():
            project_text = project_path.read_text(encoding="utf-8")
            role_text = role_text.rstrip() + "\n" + project_text.rstrip()

    mode_text = _read_and_validate_template(
        Path(mode_file),
        placeholders,
    )

    prompt_hashes = {
        str(role_file): hashlib.sha256(
            Path(role_file).read_bytes()
        ).hexdigest(),
        str(mode_file): hashlib.sha256(
            Path(mode_file).read_bytes()
        ).hexdigest(),
    }
    if project_prompt_file is not None and Path(project_prompt_file).is_file():
        prompt_hashes[str(project_prompt_file)] = hashlib.sha256(
            Path(project_prompt_file).read_bytes()
        ).hexdigest()

    return PromptResult(
        parts=(role_text, mode_text, context_bundle, task_message),
        prompt_hashes=prompt_hashes,
    )


def build_context_bundle(
    role: str,
    mode: str,
    packet: object,
    spec_sections: Iterable[str],
    write_files: Iterable[str] = (),
    frozen_tests: Iterable[str] = (),
    red_evidence: object = None,
    excluded: Iterable[str] = (),
) -> str:
    """Build a role/mode-specific context bundle."""
    sections = list(spec_sections)
    lines = [
        f"Role: {role}",
        f"Mode: {mode}",
        f"Packet: {packet}",
        "SPEC sections:",
        *[f"- {section}" for section in sections],
        "Write files:",
        *[f"- {path}" for path in write_files],
    ]
    if mode == "GREEN":
        lines.append("Frozen tests:")
        lines.extend(f"- {test}" for test in frozen_tests)
        lines.append(f"RED evidence: {red_evidence}")

    excluded_names = set(excluded)
    for excluded_name in excluded_names:
        lines = [
            line
            for line in lines
            if excluded_name not in line
        ]

    return "\n".join(lines)
