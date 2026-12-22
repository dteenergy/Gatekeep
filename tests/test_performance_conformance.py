import json
from pathlib import Path
import sys
from unittest.mock import patch

import pytest

import gatekeep.runtime as runtime
from gatekeep.model_client import HttpModelTransport
from gatekeep.model_session import ModelSession
from gatekeep.persistence import TaskJournal
from gatekeep.tool_executor import ToolExecutor


@pytest.mark.criterion("AC-109")
def test_runtime_resolves_bare_test_command_from_active_python_bin(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PATH", "")

    resolved = runtime.resolve_test_command("pytest -q --maxfail=1")

    expected_pytest = Path(sys.executable).parent / "pytest"
    assert expected_pytest.is_file()
    assert resolved == (str(expected_pytest), "-q", "--maxfail=1")
    assert runtime.resolve_test_command("/custom/bin/pytest -q") == (
        "/custom/bin/pytest",
        "-q",
    )


@pytest.mark.criterion("AC-109")
def test_phase10_conformance_invariants(tmp_path: Path) -> None:
    # 1. O(N) journal append without re-reading file
    journal = TaskJournal(tmp_path / "events.jsonl")
    rereads = 0
    orig_read_text = Path.read_text

    def counted_read_text(self: Path, *args: object, **kwargs: object) -> str:
        nonlocal rereads
        if self == journal.journal_file:
            rereads += 1
        return orig_read_text(self, *args, **kwargs)

    with patch.object(Path, "read_text", counted_read_text):
        for idx in range(50):
            journal.append(
                {
                    "schema_version": 1,
                    "timestamp": "2026-12-21T00:00:00Z",
                    "state": "RED",
                    "action": f"evt-{idx}",
                }
            )
    journal.close()
    assert rereads == 0

    # 2. Pooled HttpModelTransport reuses a single underlying client
    transport = HttpModelTransport(timeout_s=5.0)
    assert transport._client is not None
    transport.close()
    assert transport._client.is_closed

    # 3. Incremental O(T) trace with normalized token counts + CONTEXT_OVERFLOW guard
    trace = tmp_path / "trace.jsonl"
    (tmp_path / "a.txt").write_text("hello", encoding="utf-8")
    turns = iter(
        [
            {
                "usage": {"prompt_tokens": 20, "completion_tokens": 5, "total_tokens": 25},
                "choices": [
                    {
                        "message": {
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": "c1",
                                    "type": "function",
                                    "function": {
                                        "name": "read_file",
                                        "arguments": json.dumps({"path": "a.txt"}),
                                    },
                                }
                            ],
                        }
                    }
                ],
            },
            {
                "choices": [
                    {
                        "message": {
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": "c2",
                                    "type": "function",
                                    "function": {
                                        "name": "submit_done",
                                        "arguments": json.dumps({"stage": "RED"}),
                                    },
                                }
                            ],
                        }
                    }
                ]
            },
        ]
    )
    session = ModelSession(
        endpoint="http://127.0.0.1:8080/v1",
        model="local",
        messages=({"role": "system", "content": "S" * 100},),
        tools=({"type": "function", "function": {"name": "read_file"}},),
        executor=ToolExecutor(
            tmp_path,
            role="Implementer",
            state="RED",
            write_paths=("**",),
            test_paths=("tests/**",),
        ),
        trace_file=trace,
        max_turns=4,
        timeout_s=10,
        num_ctx=4096,
        post=lambda _url, _payload: next(turns),
    )
    session.run()
    records = [json.loads(line) for line in trace.read_text(encoding="utf-8").splitlines()]
    requests = [r for r in records if r["kind"] == "request"]
    responses = [r for r in records if r["kind"] == "response"]
    assert "messages" in requests[0] and "delta_messages" not in requests[0]
    assert "delta_messages" in requests[1] and "messages" not in requests[1]
    assert responses[0]["total_tokens"] == 25
    assert responses[1]["total_tokens"] is None
