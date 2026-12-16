import json
from pathlib import Path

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
        )


@pytest.mark.criterion("AC-20")
def test_malformed_then_valid_terminal_resets_malformed_count(tmp_path: Path) -> None:
    trace_file = tmp_path / "trace.jsonl"

    result = agent_runner.run_agent_step(
        calls=("bad-json", "submit_done(stage=RED)", "submit_done(stage=RED)"),
        trace_file=trace_file,
        max_turns=10,
        timeout_s=30,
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
        )


@pytest.mark.criterion("AC-21")
def test_timeout_failure_is_reported(tmp_path: Path) -> None:
    with pytest.raises(AgentRunnerError, match="TIMEOUT"):
        agent_runner.run_agent_step(
            calls=("submit_done(stage=RED)",),
            trace_file=tmp_path / "trace.jsonl",
            max_turns=10,
            timeout_s=0,
        )


@pytest.mark.criterion("AC-22")
def test_plain_text_is_not_used_as_deliverable(tmp_path: Path) -> None:
    trace_file = tmp_path / "trace.jsonl"

    with pytest.raises(AgentRunnerError, match="terminal tool"):
        agent_runner.run_agent_step(
            calls=("plain text response",),
            trace_file=trace_file,
            max_turns=10,
            timeout_s=30,
        )


@pytest.mark.criterion("AC-23")
def test_trace_appends_request_response_tool_and_result(tmp_path: Path) -> None:
    trace_file = tmp_path / "trace.jsonl"

    agent_runner.run_agent_step(
        calls=("submit_done(stage=RED)",),
        trace_file=trace_file,
        max_turns=10,
        timeout_s=30,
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
