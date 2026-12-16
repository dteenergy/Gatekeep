"""Offline end-to-end smoke orchestration helpers."""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class SmokeResult:
    """Outcome of a sample target smoke run."""

    target_repo: Path
    prompt_hashes: dict[str, str]
    model_response: str
    terminal_deliverable: dict[str, object]


def run_smoke(
    target_repo: Path,
    prompt_hashes: dict[str, str],
    model_response: str,
    terminal_deliverable: dict[str, object],
) -> SmokeResult:
    """Run a no-network smoke result around a sample target repo."""
    target_repo = Path(target_repo)
    if not target_repo.is_dir():
        raise ValueError("sample target repo does not exist")
    return SmokeResult(
        target_repo=target_repo,
        prompt_hashes=dict(prompt_hashes),
        model_response=model_response,
        terminal_deliverable=dict(terminal_deliverable),
    )
