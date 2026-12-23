from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
from threading import Thread
import time

import pytest

import gatekeep.cli as cli
from gatekeep.projects import list_projects


def _make_role_server(expected_models: set[str]):
    """Create a loopback OpenAI-compatible server bound to an ephemeral port."""
    requests: list[dict[str, object]] = []
    role_turns: dict[str, int] = {}

    class RoleHandler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers["Content-Length"])
            payload = json.loads(self.rfile.read(length))
            requests.append(payload)
            model = str(payload["model"])
            assert model in expected_models, (
                f"unexpected model {model!r} on endpoint expecting {expected_models}"
            )
            message_text = json.dumps(payload["messages"])
            stage = (
                "red"
                if model == "impl-model" and "Stage: RED" in message_text
                else "green"
                if model == "impl-model"
                else "review"
                if "submit_report" in message_text
                else "coordinator"
            )
            key = f"{model}:{stage}"
            turn = role_turns.get(key, 0)
            role_turns[key] = turn + 1

            if stage == "coordinator":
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
                        "task_id": "T074",
                        "round": 1,
                        "branch": "feature/Phase11-T074-task",
                        "criteria": ["AC-112"],
                        "tests_required": [
                            {
                                "criterion": "AC-112",
                                "behaviour": "The source value is green",
                            }
                        ],
                        "write_paths": ["src/**", "tests/**"],
                        "done_conditions": ["all tests pass"],
                    }
            elif stage == "red":
                if turn == 0:
                    tool = "write_file"
                    arguments = {
                        "path": "tests/test_value.py",
                        "content": (
                            "from pathlib import Path\n"
                            "import pytest\n\n"
                            "@pytest.mark.criterion(\"AC-112\")\n"
                            "def test_value():\n"
                            "    assert Path('src/value.txt').read_text() == 'green'\n"
                        ),
                    }
                else:
                    tool = "submit_done"
                    arguments = {"stage": "RED"}
            elif stage == "green":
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
                    "task_id": "T074",
                    "round": 1,
                    "rubric": [
                        {
                            "dimension": "coverage",
                            "score": 95,
                            "justification": "AC-112 is implemented and tested",
                            "refs": ["AC-112"],
                        }
                    ],
                    "overall_score": 95,
                    "overall_justification": "The round meets AC-112",
                    "overall_refs": ["AC-112"],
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
                                        "id": f"call-{len(requests)}",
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

    server = ThreadingHTTPServer(("127.0.0.1", 0), RoleHandler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread, requests


def _init_target_repo(target: Path, config_yaml: str) -> None:
    target.mkdir()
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
        "## AC-112\n\nThe source value shall be green.\n",
        encoding="utf-8",
    )
    (target / "TODO.md").write_text(
        "# Phase11\n\n- [ ] T074 Multi-endpoint routing — AC-112 — depends: none\n",
        encoding="utf-8",
    )
    (target / "MEMORY.md").write_text("# Memory\n", encoding="utf-8")
    (target / ".gatekeep").mkdir()
    (target / ".gatekeep" / "config.yaml").write_text(
        config_yaml,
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


@pytest.mark.criterion("AC-112")
def test_three_distinct_role_endpoints_route_independently(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    coord_srv, coord_thr, coord_reqs = _make_role_server({"coord-model"})
    impl_srv, impl_thr, impl_reqs = _make_role_server({"impl-model"})
    rev_srv, rev_thr, rev_reqs = _make_role_server({"rev-model"})
    try:
        target = tmp_path / "target-3ep"
        state_home = tmp_path / "state-3ep"
        _init_target_repo(
            target,
            f"endpoint: http://127.0.0.1:{coord_srv.server_port}/v1\n"
            "roles:\n"
            f"  coordinator: {{model: coord-model, endpoint: http://127.0.0.1:{coord_srv.server_port}/v1}}\n"
            f"  implementer: {{model: impl-model, endpoint: http://127.0.0.1:{impl_srv.server_port}/v1}}\n"
            f"  reviewer: {{model: rev-model, endpoint: http://127.0.0.1:{rev_srv.server_port}/v1}}\n"
            "target:\n"
            "  contracts: {prd: PRD.md, spec: SPEC.md, todo: TODO.md, memory: MEMORY.md}\n"
            "  test_command: 'pytest -q'\n"
            "  write_paths: {implementer: ['src/**', 'tests/**']}\n"
            "  test_paths: ['tests/**']\n",
        )
        cli.main(["--gatekeep-home", str(state_home), "project", "add", str(target), "--alias", "ep3"])
        subprocess.run(["git", "-C", str(target), "add", ".gatekeep/project.yaml"], check=True)
        subprocess.run(["git", "-C", str(target), "commit", "-qm", "register project"], check=True)
        start = time.monotonic()
        cli.main(["--gatekeep-home", str(state_home), "run", "ep3"])
        elapsed_s = time.monotonic() - start
        output = capsys.readouterr().out

        assert elapsed_s > 0.0
        assert "Task: T074" in output
        assert len(coord_reqs) >= 2
        assert len(impl_reqs) >= 4
        assert len(rev_reqs) >= 1
        assert {r["model"] for r in coord_reqs} == {"coord-model"}
        assert {r["model"] for r in impl_reqs} == {"impl-model"}
        assert {r["model"] for r in rev_reqs} == {"rev-model"}

        project_id = list_projects(state_home / "registry.json")[0].project_id
        trace_file = state_home / "projects" / project_id / "rounds" / "1" / "trace.jsonl"
        responses = [
            json.loads(line)
            for line in trace_file.read_text(encoding="utf-8").splitlines()
            if json.loads(line).get("kind") == "response"
        ]
        assert responses
        assert all(isinstance(entry.get("duration_ms"), (int, float)) for entry in responses)
    finally:
        for srv, thr in ((coord_srv, coord_thr), (impl_srv, impl_thr), (rev_srv, rev_thr)):
            srv.shutdown()
            srv.server_close()
            thr.join(timeout=5)


@pytest.mark.criterion("AC-112")
def test_two_endpoint_topology_shares_default_and_overrides_implementer(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    gpu0_srv, gpu0_thr, gpu0_reqs = _make_role_server({"coord-rev-model"})
    gpu1_srv, gpu1_thr, gpu1_reqs = _make_role_server({"impl-model"})
    try:
        target = tmp_path / "target-2ep"
        state_home = tmp_path / "state-2ep"
        _init_target_repo(
            target,
            f"endpoint: http://127.0.0.1:{gpu0_srv.server_port}/v1\n"
            "roles:\n"
            "  coordinator: {model: coord-rev-model}\n"
            f"  implementer: {{model: impl-model, endpoint: http://127.0.0.1:{gpu1_srv.server_port}/v1}}\n"
            "  reviewer: {model: coord-rev-model}\n"
            "target:\n"
            "  contracts: {prd: PRD.md, spec: SPEC.md, todo: TODO.md, memory: MEMORY.md}\n"
            "  test_command: 'pytest -q'\n"
            "  write_paths: {implementer: ['src/**', 'tests/**']}\n"
            "  test_paths: ['tests/**']\n",
        )
        cli.main(["--gatekeep-home", str(state_home), "project", "add", str(target), "--alias", "ep2"])
        subprocess.run(["git", "-C", str(target), "add", ".gatekeep/project.yaml"], check=True)
        subprocess.run(["git", "-C", str(target), "commit", "-qm", "register project"], check=True)
        cli.main(["--gatekeep-home", str(state_home), "run", "ep2"])
        output = capsys.readouterr().out

        assert "Task: T074" in output
        assert len(gpu0_reqs) >= 3  # Coordinator (INSTRUCT + VALIDATE) + Reviewer
        assert len(gpu1_reqs) >= 4  # Implementer (RED + GREEN)
        assert {r["model"] for r in gpu0_reqs} == {"coord-rev-model"}
        assert {r["model"] for r in gpu1_reqs} == {"impl-model"}
    finally:
        for srv, thr in ((gpu0_srv, gpu0_thr), (gpu1_srv, gpu1_thr)):
            srv.shutdown()
            srv.server_close()
            thr.join(timeout=5)
