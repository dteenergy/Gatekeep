from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from threading import Thread
from typing import Any

import httpx
import pytest

from gatekeep.agent_runner import run_agent_step
from gatekeep.model_client import build_chat_payload, send_chat
from gatekeep.prompts import assemble_prompt


class LocalModelHandler(BaseHTTPRequestHandler):
    """Serve one deterministic OpenAI-compatible response."""

    payloads: list[dict[str, Any]] = []

    def do_POST(self) -> None:
        """Return a terminal tool call and record the request."""
        content_length = int(self.headers["Content-Length"])
        payload = json.loads(self.rfile.read(content_length))
        self.payloads.append(payload)
        body = json.dumps(
            {
                "choices": [
                    {
                        "message": {
                            "content": "submit_done(stage=RED)",
                        }
                    }
                ]
            }
        ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        """Suppress HTTP server logging during the smoke test."""


@pytest.mark.criterion("AC-18")
@pytest.mark.criterion("AC-84")
@pytest.mark.criterion("AC-87")
def test_local_http_prompt_to_terminal_tool_and_trace(
    tmp_path: Path,
) -> None:
    role_file = tmp_path / "implementer.md"
    mode_file = tmp_path / "implementer.red.md"
    role_file.write_text("ROLE {task_id}", encoding="utf-8")
    mode_file.write_text("MODE RED", encoding="utf-8")
    prompt = assemble_prompt(
        role_file,
        mode_file,
        "CONTEXT",
        "TASK",
        {"task_id": "T040"},
    )
    payload = build_chat_payload(
        model="fake-local",
        messages=(
            {"role": "system", "content": prompt.parts[0]},
            {"role": "system", "content": prompt.parts[1]},
            {"role": "user", "content": prompt.parts[2]},
            {"role": "user", "content": prompt.parts[3]},
        ),
        tools=(
            {
                "type": "function",
                "function": {"name": "submit_done"},
            },
        ),
        temperature=0.0,
        num_ctx=32768,
    )
    LocalModelHandler.payloads = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), LocalModelHandler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    endpoint = f"http://127.0.0.1:{server.server_port}/v1"

    try:
        model_response = send_chat(
            endpoint=endpoint,
            payload=payload,
            post=lambda url, request: httpx.post(
                url,
                json=request,
                timeout=5,
            ).raise_for_status().json(),
        )
        trace_file = tmp_path / "trace.jsonl"
        agent_result = run_agent_step(
            calls=(model_response.content,),
            trace_file=trace_file,
            max_turns=10,
            timeout_s=5,
            role="Implementer",
            state="RED",
            response={"content": model_response.content},
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)

    assert model_response.content == "submit_done(stage=RED)"
    assert LocalModelHandler.payloads[0]["model"] == "fake-local"
    assert LocalModelHandler.payloads[0]["options"]["num_ctx"] == 32768
    assert agent_result.deliverable == {
        "terminal_tool": "submit_done",
        "call": "submit_done(stage=RED)",
    }
    trace = [
        json.loads(line)
        for line in trace_file.read_text(encoding="utf-8").splitlines()
    ]
    assert {"request", "response", "tool_call", "tool_result"} <= {
        entry["kind"] for entry in trace
    }
