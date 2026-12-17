import json
import os
from pathlib import Path
import subprocess
import socket
import sys
import time

import pytest

import gatekeep.cli as cli
from gatekeep.locks import LockError, RepoLockHandle, acquire_lock_file
from gatekeep.projects import add_project


@pytest.mark.criterion("AC-91")
def test_lock_file_is_created_exclusively_and_released(
    git_repo: Path,
) -> None:
    lock_path = git_repo / ".git" / "gatekeep.lock"

    with acquire_lock_file(
        git_repo,
        current_host="test-host",
        pid=os.getpid(),
        pid_alive=lambda pid: pid == os.getpid(),
    ) as handle:
        assert isinstance(handle, RepoLockHandle)
        assert lock_path.is_file()
        record = json.loads(lock_path.read_text(encoding="utf-8"))
        assert record["pid"] == os.getpid()
        assert record["host"] == "test-host"
        assert record["start_time"]

        with pytest.raises(LockError, match="held"):
            acquire_lock_file(
                git_repo,
                current_host="test-host",
                pid=os.getpid() + 1,
                pid_alive=lambda pid: pid == os.getpid(),
            )

    assert not lock_path.exists()


@pytest.mark.criterion("AC-91")
def test_only_same_host_dead_lock_is_reclaimed(
    git_repo: Path,
) -> None:
    lock_path = git_repo / ".git" / "gatekeep.lock"
    lock_path.write_text(
        json.dumps(
            {
                "pid": 987654,
                "host": "test-host",
                "start_time": "2026-12-17T16:00:00+00:00",
            }
        ),
        encoding="utf-8",
    )

    with acquire_lock_file(
        git_repo,
        current_host="test-host",
        pid=os.getpid(),
        pid_alive=lambda pid: False,
    ):
        assert json.loads(lock_path.read_text(encoding="utf-8"))[
            "pid"
        ] == os.getpid()

    lock_path.write_text(
        json.dumps(
            {
                "pid": 987654,
                "host": "foreign-host",
                "start_time": "2026-12-17T16:00:00+00:00",
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(LockError, match="foreign-host"):
        acquire_lock_file(
            git_repo,
            current_host="test-host",
            pid=os.getpid(),
            pid_alive=lambda pid: False,
        )

    assert json.loads(lock_path.read_text(encoding="utf-8"))[
        "host"
    ] == "foreign-host"


@pytest.mark.criterion("AC-91")
def test_concurrent_processes_acquire_lock_at_most_once(
    git_repo: Path,
    tmp_path: Path,
) -> None:
    worker = tmp_path / "worker.py"
    worker.write_text(
        """
import sys
from gatekeep.locks import LockError, acquire_lock_file

try:
    with acquire_lock_file(sys.argv[1], "shared-host"):
        print("acquired", flush=True)
        __import__("time").sleep(0.35)
except LockError:
    print("refused", flush=True)
""",
        encoding="utf-8",
    )
    processes = [
        subprocess.Popen(
            [sys.executable, str(worker), str(git_repo)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        for _ in range(8)
    ]
    deadline = time.monotonic() + 10
    outputs: list[str] = []
    for process in processes:
        remaining = max(0.1, deadline - time.monotonic())
        stdout, stderr = process.communicate(timeout=remaining)
        assert process.returncode == 0, stderr
        outputs.append(stdout.strip())

    assert outputs.count("acquired") == 1
    assert outputs.count("refused") == 7
    assert not (git_repo / ".git" / "gatekeep.lock").exists()


@pytest.mark.criterion("AC-91")
def test_concurrent_stale_lock_reclaim_allows_one_owner(
    git_repo: Path,
    tmp_path: Path,
) -> None:
    lock_path = git_repo / ".git" / "gatekeep.lock"
    lock_path.write_text(
        json.dumps(
            {
                "pid": 987654,
                "host": "shared-host",
                "start_time": "2026-12-17T16:00:00+00:00",
            }
        ),
        encoding="utf-8",
    )
    worker = tmp_path / "reclaimer.py"
    worker.write_text(
        """
import sys
from gatekeep.locks import LockError, acquire_lock_file

try:
    with acquire_lock_file(
        sys.argv[1],
        "shared-host",
        pid_alive=lambda pid: pid != 987654,
    ):
        print("acquired", flush=True)
        __import__("time").sleep(0.25)
except LockError:
    print("refused", flush=True)
""",
        encoding="utf-8",
    )
    processes = [
        subprocess.Popen(
            [sys.executable, str(worker), str(git_repo)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        for _ in range(6)
    ]
    outputs = []
    for process in processes:
        stdout, stderr = process.communicate(timeout=10)
        assert process.returncode == 0, stderr
        outputs.append(stdout.strip())

    assert outputs.count("acquired") == 1
    assert outputs.count("refused") == 5


@pytest.mark.criterion("AC-91")
def test_release_never_deletes_a_replaced_lock(
    git_repo: Path,
) -> None:
    handle = acquire_lock_file(
        git_repo,
        current_host="test-host",
        pid=os.getpid(),
        pid_alive=lambda pid: True,
    )
    lock_path = handle.lock_path
    replacement = {
        "pid": os.getpid() + 1,
        "host": "replacement-host",
        "start_time": "2026-12-17T17:00:00+00:00",
    }
    lock_path.write_text(json.dumps(replacement), encoding="utf-8")

    handle.release()

    assert json.loads(lock_path.read_text(encoding="utf-8")) == replacement


@pytest.mark.criterion("AC-91")
def test_run_refuses_project_already_holding_lock(
    git_repo: Path,
    tmp_path: Path,
) -> None:
    gatekeep_home = tmp_path / "state"
    registry_file = gatekeep_home / "registry.json"
    add_project(
        registry_file,
        git_repo,
        "app",
        "root-commit",
        None,
    )
    lock_path = git_repo / ".git" / "gatekeep.lock"
    lock_path.write_text(
        json.dumps(
            {
                "pid": os.getpid(),
                "host": socket.gethostname(),
                "start_time": "2026-12-17T17:00:00+00:00",
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(SystemExit) as error:
        cli.main(
            [
                "--gatekeep-home",
                str(gatekeep_home),
                "run",
                "app",
            ]
        )

    assert error.value.code == 2
    assert lock_path.is_file()
