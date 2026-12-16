import json
from pathlib import Path
import time

import pytest

from gatekeep.agent_runner import AgentRunnerError, AgentStepResult
import gatekeep.agent_runner as agent_runner


@pytest.mark.criterion("AC-20")
def test_three_consecutive_malformed_calls_fail_step(tmp_path: Path) -> None:
    trace_file = tmp_path / "trace.jsonl"

    with pytest.raises(AgentRunnerError, match="MALFORMED_TOOL_CALLS"):
        agent_runner.run_agent_step(
            calls=("bad-json", "bad-json", "bad-json"),
            trace_file=trace_file,
            max_turns=10,
            timeout_s=30,
            role="Implementer",
            state="RED",
        )


@pytest.mark.criterion("AC-20")
def test_malformed_then_valid_terminal_resets_malformed_count(tmp_path: Path) -> None:
    trace_file = tmp_path / "trace.jsonl"

    result = agent_runner.run_agent_step(
        calls=("bad-json", "submit_done(stage=RED)", "submit_done(stage=RED)"),
        trace_file=trace_file,
        max_turns=10,
        timeout_s=30,
        role="Implementer",
        state="RED",
    )

    assert isinstance(result, AgentStepResult)
    assert result.deliverable is not None


@pytest.mark.criterion("AC-21")
def test_max_turns_failure_is_reported(tmp_path: Path) -> None:
    with pytest.raises(AgentRunnerError, match="MAX_TURNS"):
        agent_runner.run_agent_step(
            calls=(),
            trace_file=tmp_path / "trace.jsonl",
            max_turns=0,
            timeout_s=30,
            role="Implementer",
            state="RED",
        )


@pytest.mark.criterion("AC-21")
def test_timeout_failure_is_reported(tmp_path: Path) -> None:
    with pytest.raises(AgentRunnerError, match="TIMEOUT"):
        agent_runner.run_agent_step(
            calls=("submit_done(stage=RED)",),
            trace_file=tmp_path / "trace.jsonl",
            max_turns=10,
            timeout_s=0,
            role="Implementer",
            state="RED",
        )


@pytest.mark.criterion("AC-21")
def test_timeout_is_checked_while_consuming_model_calls(tmp_path: Path) -> None:
    def slow_calls():
        time.sleep(0.02)
        yield "submit_done(stage=RED)"

    with pytest.raises(AgentRunnerError, match="TIMEOUT"):
        agent_runner.run_agent_step(
            calls=slow_calls(),
            trace_file=tmp_path / "trace.jsonl",
            max_turns=10,
            timeout_s=0.01,
            role="Implementer",
            state="RED",
        )


@pytest.mark.criterion("AC-19")
def test_unknown_tool_call_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(AgentRunnerError, match="unknown tool"):
        agent_runner.run_agent_step(
            calls=("delete_everything()",),
            trace_file=tmp_path / "trace.jsonl",
            max_turns=10,
            timeout_s=30,
            role="Implementer",
            state="RED",
        )


@pytest.mark.criterion("AC-19")
def test_terminal_tool_honors_role_and_state_permissions(tmp_path: Path) -> None:
    with pytest.raises(AgentRunnerError, match="not permitted"):
        agent_runner.run_agent_step(
            calls=("submit_done(stage=RED)",),
            trace_file=tmp_path / "trace.jsonl",
            max_turns=10,
            timeout_s=30,
            role="Reviewer",
            state="REVIEW",
        )


@pytest.mark.criterion("AC-23")
def test_failed_step_is_written_to_trace(tmp_path: Path) -> None:
    trace_file = tmp_path / "trace.jsonl"

    with pytest.raises(AgentRunnerError, match="unknown tool"):
        agent_runner.run_agent_step(
            calls=("delete_everything()",),
            trace_file=trace_file,
            max_turns=10,
            timeout_s=30,
            role="Implementer",
            state="RED",
        )

    entries = [
        json.loads(line)
        for line in trace_file.read_text(encoding="utf-8").splitlines()
    ]
    assert any(entry["kind"] == "tool_call" for entry in entries)


@pytest.mark.criterion("AC-22")
def test_plain_text_is_not_used_as_deliverable(tmp_path: Path) -> None:
    trace_file = tmp_path / "trace.jsonl"

    with pytest.raises(AgentRunnerError, match="terminal tool"):
        agent_runner.run_agent_step(
            calls=("plain text response",),
            trace_file=trace_file,
            max_turns=10,
            timeout_s=30,
            role="Implementer",
            state="RED",
        )


@pytest.mark.criterion("AC-23")
def test_trace_appends_request_response_tool_and_result(tmp_path: Path) -> None:
    trace_file = tmp_path / "trace.jsonl"

    agent_runner.run_agent_step(
        calls=("submit_done(stage=RED)",),
        trace_file=trace_file,
        max_turns=10,
        timeout_s=30,
        role="Implementer",
        state="RED",
        response={"content": "ready", "tool_calls": []},
        token_count=12,
        duration_ms=25,
    )

    entries = [
        json.loads(line)
        for line in trace_file.read_text(encoding="utf-8").splitlines()
    ]
    kinds = {entry["kind"] for entry in entries}
    assert {"request", "response", "tool_call", "tool_result"} <= kinds
