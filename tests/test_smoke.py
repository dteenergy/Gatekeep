import hashlib
from pathlib import Path

import pytest

from gatekeep.agent_runner import run_agent_step
from gatekeep.model_client import build_chat_payload, send_chat
from gatekeep.prompts import assemble_prompt
from gatekeep.smoke import SmokeResult
import gatekeep.smoke as smoke


@pytest.mark.criterion("AC-18")
@pytest.mark.criterion("AC-84")
@pytest.mark.criterion("AC-87")
def test_offline_smoke_uses_real_prompt_model_runner_stack(tmp_path: Path) -> None:
    target_repo = tmp_path / "sample_target"
    target_repo.mkdir()
    (target_repo / "TODO.md").write_text(
        "- [ ] T040 Smoke — AC-84 — depends: T039\n",
        encoding="utf-8",
    )
    role_file = tmp_path / "implementer.md"
    mode_file = tmp_path / "implementer.red.md"
    role_file.write_text("ROLE {task_id}", encoding="utf-8")
    mode_file.write_text("MODE RED", encoding="utf-8")

    prompt = assemble_prompt(
        role_file=role_file,
        mode_file=mode_file,
        context_bundle="CONTEXT",
        task_message="TASK",
        placeholders={"task_id": "T040"},
    )
    payload = build_chat_payload(
        model="fake-local",
        messages=(
            {"role": "system", "content": prompt.parts[0]},
            {"role": "system", "content": prompt.parts[1]},
            {"role": "user", "content": prompt.parts[2]},
            {"role": "user", "content": prompt.parts[3]},
        ),
        tools=(),
        temperature=0.0,
        num_ctx=32768,
    )

    def fake_post(url: str, request_payload: dict[str, object]) -> dict[str, object]:
        assert url == "http://fake-local/v1/chat/completions"
        assert request_payload["model"] == "fake-local"
        return {
            "choices": [
                {"message": {"content": "submit_done(stage=RED)"}}
            ]
        }

    model_response = send_chat(
        endpoint="http://fake-local/v1",
        payload=payload,
        post=fake_post,
        sleep=lambda seconds: None,
    )
    trace_file = tmp_path / "trace.jsonl"
    agent_result = run_agent_step(
        calls=("submit_done(stage=RED)",),
        trace_file=trace_file,
        max_turns=10,
        timeout_s=30,
        role="Implementer",
        state="RED",
        response={"content": model_response.content},
        token_count=12,
        duration_ms=5,
    )

    smoke_result = smoke.run_smoke(
        target_repo=target_repo,
        prompt_hashes=prompt.prompt_hashes,
        model_response=model_response.content,
        terminal_deliverable=agent_result.deliverable or {},
    )

    assert isinstance(smoke_result, SmokeResult)
    assert smoke_result.target_repo == target_repo
    assert smoke_result.model_response == "submit_done(stage=RED)"
    assert smoke_result.terminal_deliverable["terminal_tool"] == "submit_done"
    assert trace_file.is_file()
