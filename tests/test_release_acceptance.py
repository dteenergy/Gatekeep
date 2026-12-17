from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Thread

import pytest


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def release_install(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path, Path]:
    """Build and install Gatekeep in an isolated release environment."""
    root = tmp_path_factory.mktemp("release-acceptance")
    wheel_dir = root / "wheel"
    wheel_dir.mkdir()
    subprocess.run(
        ["uv", "build", "--wheel", "--out-dir", str(wheel_dir)],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    wheel = next(wheel_dir.glob("gatekeep-*.whl"))
    venv = root / "venv"
    subprocess.run(
        [sys.executable, "-m", "venv", str(venv)],
        check=True,
        capture_output=True,
        text=True,
    )
    python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    command = venv / (
        "Scripts/gatekeep.exe" if os.name == "nt" else "bin/gatekeep"
    )
    subprocess.run(
        [
            "uv",
            "pip",
            "install",
            "--python",
            str(python),
            str(wheel),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return python, command, root / "outside-checkout"


class ReleaseModelHandler(BaseHTTPRequestHandler):
    """Serve one structured OpenAI-compatible terminal tool call."""

    requests: list[dict[str, object]] = []

    def do_POST(self) -> None:
        """Record the request and return a terminal function call."""
        length = int(self.headers["Content-Length"])
        self.requests.append(json.loads(self.rfile.read(length)))
        body = json.dumps(
            {
                "choices": [
                    {
                        "message": {
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": "call-1",
                                    "type": "function",
                                    "function": {
                                        "name": "submit_done",
                                        "arguments": '{"stage":"RED"}',
                                    },
                                }
                            ],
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
        """Suppress request logging in the release test."""


@pytest.mark.criterion("AC-18")
@pytest.mark.criterion("AC-19")
@pytest.mark.criterion("AC-20")
@pytest.mark.criterion("AC-21")
@pytest.mark.criterion("AC-22")
@pytest.mark.criterion("AC-23")
def test_installed_model_stack_accepts_structured_terminal_tool_call(
    release_install: tuple[Path, Path, Path],
    tmp_path: Path,
) -> None:
    python, _, working_directory = release_install
    working_directory.mkdir(exist_ok=True)
    ReleaseModelHandler.requests = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), ReleaseModelHandler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    script = tmp_path / "installed_model_smoke.py"
    script.write_text(
        """
import json
import sys
from gatekeep.agent_runner import run_agent_step
from gatekeep.model_client import build_chat_payload, send_chat

endpoint = sys.argv[1]
trace = sys.argv[2]
response = send_chat(
    endpoint,
    build_chat_payload(
        "release-model",
        ({\"role\": \"user\", \"content\": \"submit RED\"},),
        ({\"type\": \"function\", \"function\": {\"name\": \"submit_done\"}},),
        0.0,
        32768,
    ),
    lambda url, payload: __import__("httpx").post(
        url, json=payload, timeout=5
    ).raise_for_status().json(),
)
result = run_agent_step(
    calls=response.tool_calls,
    trace_file=trace,
    max_turns=2,
    timeout_s=5,
    role="Implementer",
    state="RED",
    response={"tool_calls": response.tool_calls},
)
print(json.dumps(result.deliverable, sort_keys=True))
""",
        encoding="utf-8",
    )
    trace_file = tmp_path / "trace.jsonl"

    try:
        completed = subprocess.run(
            [
                str(python),
                str(script),
                f"http://127.0.0.1:{server.server_port}/v1",
                str(trace_file),
            ],
            cwd=working_directory,
            check=False,
            capture_output=True,
            text=True,
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)

    assert completed.returncode == 0, completed.stderr
    assert json.loads(completed.stdout)["terminal_tool"] == "submit_done"
    assert trace_file.is_file()
    assert ReleaseModelHandler.requests[0]["model"] == "release-model"


@pytest.mark.criterion("AC-1")
@pytest.mark.criterion("AC-2")
@pytest.mark.criterion("AC-68")
@pytest.mark.criterion("AC-69")
@pytest.mark.criterion("AC-70")
@pytest.mark.criterion("AC-71")
@pytest.mark.criterion("AC-72")
@pytest.mark.criterion("AC-73")
@pytest.mark.criterion("AC-74")
@pytest.mark.criterion("AC-89")
@pytest.mark.criterion("AC-90")
@pytest.mark.criterion("AC-91")
def test_installed_cli_runs_release_state_lifecycle(
    release_install: tuple[Path, Path, Path],
    tmp_path: Path,
) -> None:
    _, command, working_directory = release_install
    working_directory.mkdir(exist_ok=True)
    target = tmp_path / "target"
    target.mkdir()
    subprocess.run(["git", "init", "-q", str(target)], check=True)
    subprocess.run(
        ["git", "-C", str(target), "config", "user.email", "release@example.invalid"],
        check=True,
    )
    subprocess.run(
        ["git", "-C", str(target), "config", "user.name", "Release Test"],
        check=True,
    )
    (target / "SPEC.md").write_text(
        "## AC-1\n\nSelectable release smoke task.\n",
        encoding="utf-8",
    )
    (target / "TODO.md").write_text(
        "# Phase1\n\n- [ ] T001 Release smoke — AC-1 — depends: none\n",
        encoding="utf-8",
    )
    (target / ".gatekeep").mkdir()
    (target / ".gatekeep" / "config.yaml").write_text(
        "target:\n"
        "  contracts:\n"
        "    prd: PRD.md\n"
        "    spec: SPEC.md\n"
        "    todo: TODO.md\n"
        "    memory: MEMORY.md\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "-C", str(target), "add", "."], check=True)
    subprocess.run(
        ["git", "-C", str(target), "commit", "-qm", "release smoke"],
        check=True,
    )
    state = tmp_path / "released-state"
    environment = dict(os.environ)
    environment.pop("PYTHONPATH", None)
    environment["GATEKEEP_HOME"] = str(tmp_path / "unused-default-state")
    prefix = [
        str(command),
        "--gatekeep-home",
        str(state),
    ]

    add = subprocess.run(
        prefix + ["project", "add", str(target), "--alias", "release"],
        cwd=working_directory,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
    )
    run = subprocess.run(
        prefix + ["run", "release"],
        cwd=working_directory,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
    )
    status = subprocess.run(
        prefix + ["status", "release"],
        cwd=working_directory,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
    )

    assert add.returncode == 0, add.stderr
    assert run.returncode == 0, run.stderr
    assert status.returncode == 0, status.stderr
    assert "SELECT" in status.stdout
    assert (state / "registry.json").is_file()
    assert (state / "projects").is_dir()
    assert not (tmp_path / "unused-default-state").exists()
