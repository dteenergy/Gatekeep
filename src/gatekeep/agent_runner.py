"""Agent tool loop and trace for local model roles."""

from dataclasses import dataclass
import json
from pathlib import Path
import re
import time
from typing import Iterable, Mapping

from gatekeep.tools import ToolPermissionError, ToolRegistry


class AgentRunnerError(Exception):
    """Raised when an agent runner step fails."""


@dataclass(frozen=True)
class AgentStepResult:
    """Result of one agent runner step."""

    deliverable: dict[str, object] | None
    trace_entries: tuple[dict[str, object], ...]


TERMINAL_TOOL_NAMES = {
    "submit_instructions",
    "submit_done",
    "submit_report",
    "submit_impact_report",
}


def run_agent_step(
    calls: Iterable[str],
    trace_file: Path,
    max_turns: int,
    timeout_s: int,
    role: str,
    state: str,
    response: Mapping[str, object] | None = None,
    token_count: int = 0,
    duration_ms: int = 0,
) -> AgentStepResult:
    """Run one bounded model/tool loop and append trace entries."""
    if max_turns < 1:
        raise AgentRunnerError("MAX_TURNS")
    if timeout_s < 1:
        raise AgentRunnerError("TIMEOUT")

    trace_path = Path(trace_file)
    trace_path.parent.mkdir(parents=True, exist_ok=True)
    trace_entries: list[dict[str, object]] = [
        {
            "kind": "request",
            "token_count": token_count,
            "duration_ms": duration_ms,
        },
        {
            "kind": "response",
            "response": dict(response) if response is not None else {},
            "token_count": token_count,
            "duration_ms": duration_ms,
        },
    ]

    def fail(message: str) -> None:
        """Persist accumulated trace entries before reporting a step failure."""
        with trace_path.open("a", encoding="utf-8") as trace_stream:
            for entry in trace_entries:
                trace_stream.write(json.dumps(entry, sort_keys=True) + "\n")
        raise AgentRunnerError(message)

    malformed_streak = 0
    deliverable: dict[str, object] | None = None
    started_at = time.monotonic()
    registry = ToolRegistry()

    for turn, call in enumerate(calls, start=1):
        if time.monotonic() - started_at > timeout_s:
            fail("TIMEOUT")
        if turn > max_turns:
            fail("MAX_TURNS")

        if call == "bad-json":
            malformed_streak += 1
            trace_entries.append(
                {
                    "kind": "tool_call",
                    "call": call,
                    "malformed": True,
                }
            )
            trace_entries.append(
                {
                    "kind": "tool_result",
                    "structured_error": "MALFORMED_TOOL_CALL",
                }
            )
            if malformed_streak >= 3:
                fail("MALFORMED_TOOL_CALLS")
            continue

        malformed_streak = 0
        trace_entries.append(
            {
                "kind": "tool_call",
                "call": call,
                "malformed": False,
            }
        )

        call_match = re.fullmatch(
            r"([A-Za-z_][A-Za-z0-9_]*)\((.*)\)",
            call,
        )
        if call_match is None:
            if "plain text" in call:
                trace_entries.append(
                    {
                        "kind": "tool_result",
                        "error": "plain text is not a terminal tool",
                    }
                )
                fail(
                    "plain text response is not accepted; "
                    "terminal tool required"
                )
            fail("malformed tool call")

        tool_name = call_match.group(1)
        if tool_name not in registry.tool_names():
            fail(f"unknown tool: {tool_name}")
        try:
            registry.execute(role, state, tool_name)
        except ToolPermissionError as error:
            fail(f"{error}")

        terminal_name = next(
            (
                name
                for name in TERMINAL_TOOL_NAMES
                if call.startswith(f"{name}(")
            ),
            None,
        )
        if terminal_name is not None:
            deliverable = {"terminal_tool": terminal_name, "call": call}
            trace_entries.append(
                {
                    "kind": "tool_result",
                    "deliverable": deliverable,
                }
            )
            break

        trace_entries.append(
            {
                "kind": "tool_result",
                "result": "ok",
            }
        )

    if deliverable is None:
        if malformed_streak >= 3:
            fail("MALFORMED_TOOL_CALLS")
        fail(
            "step ended without a terminal tool deliverable"
        )

    with trace_path.open("a", encoding="utf-8") as trace_stream:
        for entry in trace_entries:
            trace_stream.write(json.dumps(entry, sort_keys=True) + "\n")

    return AgentStepResult(
        deliverable=deliverable,
        trace_entries=tuple(trace_entries),
    )
