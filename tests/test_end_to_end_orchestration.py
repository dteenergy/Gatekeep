from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from threading import Thread

import pytest

import gatekeep.cli as cli
from gatekeep.projects import list_projects


class ThreeRoleHandler(BaseHTTPRequestHandler):
    """Serve scripted Coordinator, Implementer, and Reviewer tool calls."""

    role_turns: dict[str, int] = {}
    requests: list[dict[str, object]] = []

    def do_POST(self) -> None:
        """Return the next scripted tool call for the requested role."""
        length = int(self.headers["Content-Length"])
        payload = json.loads(self.rfile.read(length))
        self.requests.append(payload)
        model = str(payload["model"])
        message_text = json.dumps(payload["messages"])
        stage = (
            "red"
            if model == "implementer" and "Stage: RED" in message_text
            else "green"
            if model == "implementer"
            else "review"
            if "submit_report" in message_text
            else "coordinator"
        )
        key = f"{model}:{stage}"
        turn = self.role_turns.get(key, 0)
        self.role_turns[key] = turn + 1

        if model == "coordinator" and "Stage: RED" not in message_text:
            if "Mode: validate" in message_text:
                tool = "validate_review"
                arguments = {
                    "valid": True,
                    "routes": {},
                    "reasons": ["Independent validation agrees"],
                }
            else:
                tool = "submit_instructions"
                arguments = {
                    "task_id": "T060",
                    "round": 1,
                    "branch": "feature/Phase8-T060-task",
                    "criteria": ["AC-99"],
                    "tests_required": [
                        {
                            "criterion": "AC-99",
                            "behaviour": "The source value is green",
                        }
                    ],
                    "write_paths": ["src/**", "tests/**"],
                    "done_conditions": ["all tests pass"],
                }
        elif model == "implementer" and "Stage: RED" in message_text:
            if turn == 0:
                tool = "write_file"
                arguments = {
                    "path": "tests/test_value.py",
                    "content": (
                        "from pathlib import Path\n"
                        "import pytest\n\n"
                        "@pytest.mark.criterion(\"AC-99\")\n"
                        "def test_value():\n"
                        "    assert Path('src/value.txt').read_text() == 'green'\n"
                    ),
                }
            else:
                tool = "submit_done"
                arguments = {"stage": "RED"}
        elif model == "implementer":
            if turn == 0:
                tool = "write_file"
                arguments = {
                    "path": "src/value.txt",
                    "content": "green",
                }
            else:
                tool = "submit_done"
                arguments = {"stage": "GREEN"}
        else:
            tool = "submit_report"
            arguments = {
                "task_id": "T060",
                "round": 1,
                "rubric": [
                    {
                        "dimension": "coverage",
                        "score": 95,
                        "justification": "AC-99 is implemented and tested",
                        "refs": ["AC-99"],
                    }
                ],
                "overall_score": 95,
                "overall_justification": "The round meets AC-99",
                "overall_refs": ["AC-99"],
                "findings": [],
                "verdict": "pass",
            }

        body = json.dumps(
            {
                "choices": [
                    {
                        "message": {
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": f"call-{len(self.requests)}",
                                    "type": "function",
                                    "function": {
                                        "name": tool,
                                        "arguments": json.dumps(arguments),
                                    },
                                }
                            ],
                        }
                    }
                ]
            }
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        """Suppress HTTP server logging."""


@pytest.mark.criterion("AC-99")
def test_run_drives_three_roles_to_gate_and_accepts(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    target = tmp_path / "target"
    target.mkdir()
    subprocess = __import__("subprocess")
    subprocess.run(["git", "init", "-q", str(target)], check=True)
    subprocess.run(
        ["git", "-C", str(target), "config", "user.email", "e2e@example.invalid"],
        check=True,
    )
    subprocess.run(
        ["git", "-C", str(target), "config", "user.name", "End To End"],
        check=True,
    )
    (target / "PRD.md").write_text("# PRD\n", encoding="utf-8")
    (target / "SPEC.md").write_text(
        "## AC-99\n\nThe source value shall be green.\n",
        encoding="utf-8",
    )
    (target / "TODO.md").write_text(
        "# Phase8\n\n- [ ] T060 End to end — AC-99 — depends: none\n",
        encoding="utf-8",
    )
    (target / "MEMORY.md").write_text("# Memory\n", encoding="utf-8")
    (target / ".gatekeep").mkdir()
    server = ThreadingHTTPServer(("127.0.0.1", 0), ThreeRoleHandler)
    ThreeRoleHandler.requests = []
    ThreeRoleHandler.role_turns = {}
    (target / ".gatekeep" / "config.yaml").write_text(
        f"endpoint: http://127.0.0.1:{server.server_port}/v1\n"
        "roles:\n"
        "  coordinator: {model: coordinator}\n"
        "  implementer: {model: implementer}\n"
        "  reviewer: {model: reviewer}\n"
        "target:\n"
        "  contracts: {prd: PRD.md, spec: SPEC.md, todo: TODO.md, memory: MEMORY.md}\n"
        "  test_command: 'pytest -q'\n"
        "  write_paths: {implementer: ['src/**', 'tests/**']}\n"
        "  test_paths: ['tests/**']\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "-C", str(target), "add", "."], check=True)
    subprocess.run(
        ["git", "-C", str(target), "commit", "-qm", "initial"],
        check=True,
    )
    subprocess.run(
        ["git", "-C", str(target), "branch", "-M", "main"],
        check=True,
    )
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    home = tmp_path / "state"

    try:
        cli.main(
            [
                "--gatekeep-home",
                str(home),
                "project",
                "add",
                str(target),
                "--alias",
                "app",
            ]
        )
        subprocess.run(
            ["git", "-C", str(target), "add", ".gatekeep/project.yaml"],
            check=True,
        )
        subprocess.run(
            ["git", "-C", str(target), "commit", "-qm", "register project"],
            check=True,
        )
        cli.main(["--gatekeep-home", str(home), "run", "app"])
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)

    project = list_projects(home / "registry.json")[0]
    state_file = home / "projects" / project.project_id / "state.json"
    gate_state = json.loads(state_file.read_text())

    assert "Task: T060" in capsys.readouterr().out
    assert gate_state["state"] == "GATE"
    assert {str(request["model"]) for request in ThreeRoleHandler.requests} == {
        "coordinator",
        "implementer",
        "reviewer",
    }
    assert gate_state["red_result"]["passed"] is True
    assert gate_state["green_result"]["passed"] is True
    assert not (target / ".git" / "gatekeep.lock").exists()

    cli.main(["--gatekeep-home", str(home), "accept", "app"])

    assert subprocess.run(
        ["git", "-C", str(target), "branch", "--show-current"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip() == "main"
    assert "- [x] T060" in (target / "TODO.md").read_text()
    assert (target / "src" / "value.txt").read_text() == "green"
    assert (target / ".gatekeep" / "T060" / "round-1" / "decision.md").is_file()


def _assert_valid_object_schemas(schema: object) -> None:
    if isinstance(schema, dict):
        if schema.get("type") == "object":
            assert isinstance(schema.get("properties"), dict)
        for value in schema.values():
            _assert_valid_object_schemas(value)
    elif isinstance(schema, (list, tuple)):
        for item in schema:
            _assert_valid_object_schemas(item)


@pytest.mark.parametrize("role", ["Coordinator", "Implementer", "Reviewer"])
def test_tool_definitions_include_object_properties_for_strict_openai_servers(
    role: str,
) -> None:
    from gatekeep.runtime import _tool_definitions
    from gatekeep.tools import ToolRegistry

    tools = _tool_definitions(role)
    assert tools
    for tool in tools:
        assert tool["type"] == "function"
        function = tool["function"]
        assert isinstance(function, dict)
        assert function["name"] in ToolRegistry.ROLE_TOOLS[role]
        parameters = function["parameters"]
        assert isinstance(parameters, dict)
        assert parameters["type"] == "object"
        _assert_valid_object_schemas(parameters)


def test_failure_action_enforces_retry_limit_across_changing_diffs(
    tmp_path: Path,
) -> None:
    from types import SimpleNamespace
    from gatekeep.engine import TaskState
    from gatekeep.runtime import ProductionRuntime

    state_file = tmp_path / "state.json"
    state_file.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "state": "RED_VERIFY",
                "task_id": "T001",
                "round": 1,
                "loop_counts": {},
            }
        ),
        encoding="utf-8",
    )
    runtime = ProductionRuntime.__new__(ProductionRuntime)
    runtime.state_file = state_file
    runtime.state = json.loads(state_file.read_text(encoding="utf-8"))
    runtime.config = SimpleNamespace(
        loops=SimpleNamespace(red_max=2, green_max=3, review_max=2)
    )

    first = runtime._failure_action(
        TaskState.RED_VERIFY,
        diff_hash="diff-1",
        failing_tests=("tests/test_a.py",),
        error="invalid RED result: missing",
    )
    second = runtime._failure_action(
        TaskState.RED_VERIFY,
        diff_hash="diff-2",
        failing_tests=("tests/test_a.py",),
        error="invalid RED result: missing",
    )
    third = runtime._failure_action(
        TaskState.RED_VERIFY,
        diff_hash="diff-3",
        failing_tests=("tests/test_a.py",),
        error="invalid RED result: missing",
    )

    assert first == "red_retry"
    assert second == "red_retry"
    assert third == "red_blocked"
    persisted = json.loads(state_file.read_text(encoding="utf-8"))
    assert persisted["loop_counts"]["red"] == 3
    assert persisted["blocked_deliverable"]["stage"] == "RED"
    assert persisted["blocked_deliverable"]["limit"] == 2


