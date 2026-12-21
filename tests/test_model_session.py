import json
from pathlib import Path
from typing import Callable

import httpx
import pytest

from gatekeep.model_session import ModelSession, ModelSessionError
from gatekeep.tool_executor import ToolExecutor


def response(
    tool_name: str,
    arguments: dict[str, object],
    call_id: str = "call-1",
) -> dict[str, object]:
    """Build one OpenAI structured tool-call response."""
    return {
        "choices": [
            {
                "message": {
                    "content": None,
                    "tool_calls": [
                        {
                            "id": call_id,
                            "type": "function",
                            "function": {
                                "name": tool_name,
                                "arguments": json.dumps(arguments),
                            },
                        }
                    ],
                }
            }
        ]
    }


@pytest.fixture
def executor(tmp_path: Path) -> ToolExecutor:
    """Create an Implementer RED tool executor."""
    repo = tmp_path / "repo"
    (repo / "tests").mkdir(parents=True)
    (repo / "tests" / "test_app.py").write_text(
        "def test_app():\n    assert True\n",
        encoding="utf-8",
    )
    return ToolExecutor(
        repo,
        role="Implementer",
        state="RED",
        write_paths=("src/**", "tests/**"),
        test_paths=("tests/**",),
    )


@pytest.mark.criterion("AC-93")
def test_session_executes_tool_then_returns_result_to_model(
    executor: ToolExecutor,
    tmp_path: Path,
) -> None:
    requests: list[dict[str, object]] = []
    scripted = iter(
        (
            response(
                "read_file",
                {"path": "tests/test_app.py"},
                call_id="call-read",
            ),
            response(
                "submit_done",
                {"stage": "RED"},
                call_id="call-done",
            ),
        )
    )

    def post(url: str, payload: dict[str, object]) -> object:
        requests.append(payload)
        return next(scripted)

    session = ModelSession(
        endpoint="http://localhost:11434/v1",
        model="implementer",
        messages=({"role": "user", "content": "Write RED tests"},),
        tools=(
            {
                "type": "function",
                "function": {"name": "read_file"},
            },
            {
                "type": "function",
                "function": {"name": "submit_done"},
            },
        ),
        executor=executor,
        trace_file=tmp_path / "trace.jsonl",
        max_turns=5,
        timeout_s=10,
        post=post,
    )

    result = session.run()

    assert result.deliverable == {
        "terminal_tool": "submit_done",
        "arguments": {"stage": "RED"},
    }
    assert result.turns == 2
    second_messages = requests[1]["messages"]
    assert second_messages[-1]["role"] == "tool"
    assert second_messages[-1]["tool_call_id"] == "call-read"
    assert "def test_app" in second_messages[-1]["content"]
    trace = [
        json.loads(line)
        for line in (tmp_path / "trace.jsonl").read_text().splitlines()
    ]
    assert {"request", "response", "tool_call", "tool_result"} <= {
        entry["kind"] for entry in trace
    }


@pytest.mark.criterion("AC-93")
def test_plain_text_response_is_rejected_and_not_a_deliverable(
    executor: ToolExecutor,
    tmp_path: Path,
) -> None:
    session = ModelSession(
        endpoint="http://localhost:11434/v1",
        model="implementer",
        messages=({"role": "user", "content": "Write RED tests"},),
        tools=(),
        executor=executor,
        trace_file=tmp_path / "trace.jsonl",
        max_turns=1,
        timeout_s=10,
        post=lambda url, payload: {
            "choices": [{"message": {"content": "I am done"}}]
        },
    )

    with pytest.raises(ModelSessionError, match="plain text"):
        session.run()


@pytest.mark.criterion("AC-93")
def test_permission_denial_is_returned_as_structured_tool_error(
    executor: ToolExecutor,
    tmp_path: Path,
) -> None:
    requests: list[dict[str, object]] = []
    scripted = iter(
        (
            response(
                "submit_report",
                {"task_id": "T051", "verdict": "pass"},
                "call-denied",
            ),
            response("submit_done", {"stage": "RED"}, "call-done"),
        )
    )
    session = ModelSession(
        endpoint="http://localhost:11434/v1",
        model="implementer",
        messages=({"role": "user", "content": "Write RED tests"},),
        tools=(
            {"type": "function", "function": {"name": "submit_done"}},
        ),
        executor=executor,
        trace_file=tmp_path / "trace.jsonl",
        max_turns=3,
        timeout_s=10,
        post=lambda url, payload: (
            requests.append(payload) or next(scripted)
        ),
    )

    result = session.run()

    assert result.turns == 2
    tool_message = requests[1]["messages"][-1]
    assert tool_message["role"] == "tool"
    assert tool_message["tool_call_id"] == "call-denied"
    error = json.loads(tool_message["content"])
    assert error["error"] == "not permitted"


@pytest.mark.criterion("AC-93")
def test_three_malformed_tool_calls_fail_session(
    executor: ToolExecutor,
    tmp_path: Path,
) -> None:
    malformed = {
        "choices": [
            {
                "message": {
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "bad",
                            "type": "function",
                            "function": {
                                "name": "read_file",
                                "arguments": "{bad json",
                            },
                        }
                    ],
                }
            }
        ]
    }
    session = ModelSession(
        endpoint="http://localhost:11434/v1",
        model="implementer",
        messages=({"role": "user", "content": "Write RED tests"},),
        tools=(),
        executor=executor,
        trace_file=tmp_path / "trace.jsonl",
        max_turns=5,
        timeout_s=10,
        post=lambda url, payload: malformed,
    )

    with pytest.raises(ModelSessionError, match="MALFORMED_TOOL_CALLS"):
        session.run()


@pytest.mark.criterion("AC-93")
def test_max_turns_is_enforced_across_requests(
    executor: ToolExecutor,
    tmp_path: Path,
) -> None:
    session = ModelSession(
        endpoint="http://localhost:11434/v1",
        model="implementer",
        messages=({"role": "user", "content": "Write RED tests"},),
        tools=(),
        executor=executor,
        trace_file=tmp_path / "trace.jsonl",
        max_turns=2,
        timeout_s=10,
        post=lambda url, payload: response(
            "read_file",
            {"path": "tests/test_app.py"},
        ),
    )

    with pytest.raises(ModelSessionError, match="MAX_TURNS"):
        session.run()


@pytest.mark.criterion("AC-18")
@pytest.mark.criterion("AC-93")
def test_transport_failure_retries_within_model_turn(
    executor: ToolExecutor,
    tmp_path: Path,
) -> None:
    attempts = 0
    sleeps: list[float] = []

    def post(url: str, payload: dict[str, object]) -> object:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise TimeoutError("temporary timeout")
        return response("submit_done", {"stage": "RED"})

    session = ModelSession(
        endpoint="http://localhost:11434/v1",
        model="implementer",
        messages=({"role": "user", "content": "Write RED tests"},),
        tools=(),
        executor=executor,
        trace_file=tmp_path / "trace.jsonl",
        max_turns=2,
        timeout_s=10,
        post=post,
        sleep=sleeps.append,
    )

    result = session.run()

    assert result.turns == 1
    assert attempts == 3
    assert sleeps == [0.25, 0.5]


@pytest.mark.criterion("AC-17")
@pytest.mark.criterion("AC-105")
def test_session_refuses_oversized_initial_prompt_before_http_call(
    executor: ToolExecutor,
    tmp_path: Path,
) -> None:
    post_calls = 0

    def post(url: str, payload: dict[str, object]) -> object:
        nonlocal post_calls
        post_calls += 1
        return response("submit_done", {"stage": "RED"})

    session = ModelSession(
        endpoint="http://localhost:11434/v1",
        model="implementer",
        messages=({"role": "user", "content": "x" * 4000},),
        tools=(),
        executor=executor,
        trace_file=tmp_path / "trace.jsonl",
        max_turns=3,
        timeout_s=10,
        post=post,
        num_ctx=256,
    )

    with pytest.raises(ModelSessionError, match="CONTEXT_OVERFLOW"):
        session.run()

    assert post_calls == 0
    trace = [
        json.loads(line)
        for line in (tmp_path / "trace.jsonl").read_text().splitlines()
    ]
    assert any(
        entry.get("kind") == "error"
        and "CONTEXT_OVERFLOW" in str(entry.get("error", ""))
        for entry in trace
    )


@pytest.mark.criterion("AC-17")
@pytest.mark.criterion("AC-105")
def test_session_refuses_growing_multi_turn_history_before_second_request(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "repo"
    (repo / "tests").mkdir(parents=True)
    (repo / "tests" / "test_big.py").write_text(
        "# " + ("y" * 3000) + "\n",
        encoding="utf-8",
    )
    big_executor = ToolExecutor(
        repo,
        role="Implementer",
        state="RED",
        write_paths=("src/**", "tests/**"),
        test_paths=("tests/**",),
    )
    post_calls = 0

    def post(url: str, payload: dict[str, object]) -> object:
        nonlocal post_calls
        post_calls += 1
        return response(
            "read_file",
            {"path": "tests/test_big.py"},
            call_id=f"call-{post_calls}",
        )

    session = ModelSession(
        endpoint="http://localhost:11434/v1",
        model="implementer",
        messages=({"role": "user", "content": "Read test_big.py"},),
        tools=(
            {"type": "function", "function": {"name": "read_file"}},
        ),
        executor=big_executor,
        trace_file=tmp_path / "trace.jsonl",
        max_turns=5,
        timeout_s=10,
        post=post,
        num_ctx=400,
    )

    with pytest.raises(ModelSessionError, match="CONTEXT_OVERFLOW"):
        session.run()

    assert post_calls == 1


@pytest.mark.criterion("AC-18")
@pytest.mark.criterion("AC-106")
def test_session_retries_httpx_transport_errors_and_timeouts(
    executor: ToolExecutor,
    tmp_path: Path,
) -> None:
    errors = iter(
        (
            httpx.ReadTimeout("slow local model"),
            httpx.ConnectError("connection reset"),
        )
    )
    attempts = 0
    sleeps: list[float] = []

    def post(url: str, payload: dict[str, object]) -> object:
        nonlocal attempts
        attempts += 1
        try:
            raise next(errors)
        except StopIteration:
            return response("submit_done", {"stage": "RED"})

    session = ModelSession(
        endpoint="http://localhost:11434/v1",
        model="implementer",
        messages=({"role": "user", "content": "Write RED tests"},),
        tools=(),
        executor=executor,
        trace_file=tmp_path / "trace.jsonl",
        max_turns=2,
        timeout_s=10,
        post=post,
        sleep=sleeps.append,
    )

    result = session.run()

    assert result.turns == 1
    assert attempts == 3
    assert sleeps == [0.25, 0.5]


@pytest.mark.criterion("AC-106")
def test_session_uses_pooled_httpx_client_with_configured_timeout_and_closes(
    executor: ToolExecutor,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created: list[object] = []
    scripted = iter(
        (
            response("read_file", {"path": "tests/test_app.py"}, "call-1"),
            response("submit_done", {"stage": "RED"}, "call-2"),
        )
    )

    class FakeResponse:
        def __init__(self, body: dict[str, object]) -> None:
            self._body = body

        def raise_for_status(self) -> "FakeResponse":
            return self

        def json(self) -> dict[str, object]:
            return self._body

    class FakeClient:
        def __init__(self, *, timeout: float) -> None:
            self.timeout = timeout
            self.timeouts: list[float] = []
            self.closed = False
            created.append(self)

        def post(
            self,
            url: str,
            *,
            json: dict[str, object],
            timeout: float,
        ) -> FakeResponse:
            self.timeouts.append(timeout)
            return FakeResponse(next(scripted))

        def close(self) -> None:
            self.closed = True

    monkeypatch.setattr(httpx, "Client", FakeClient)

    session = ModelSession(
        endpoint="http://localhost:11434/v1",
        model="implementer",
        messages=({"role": "user", "content": "Write RED tests"},),
        tools=(
            {"type": "function", "function": {"name": "read_file"}},
            {"type": "function", "function": {"name": "submit_done"}},
        ),
        executor=executor,
        trace_file=tmp_path / "trace.jsonl",
        max_turns=5,
        timeout_s=120,
        request_timeout_s=240,
    )

    result = session.run()

    assert result.turns == 2
    assert len(created) == 1
    client = created[0]
    assert client.timeout == 240.0
    assert client.timeouts == [240.0, 240.0]
    assert client.closed is True
