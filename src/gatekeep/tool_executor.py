"""Production execution of permission-checked model tools."""

from dataclasses import dataclass
from fnmatch import fnmatch
import os
from pathlib import Path
import posixpath
import subprocess
from typing import Callable, Mapping

from gatekeep.safety import PathSafetyError, reject_contract_write, resolve_repo_path
from gatekeep.tools import ToolPermissionError, ToolRegistry


class ToolExecutionError(Exception):
    """Raised when a permitted tool cannot be executed safely."""


DEFAULT_MAX_READ_BYTES = 65536
DEFAULT_MAX_TEST_OUTPUT_BYTES = 32768


@dataclass(frozen=True)
class ToolExecutionResult:
    """Structured result returned to a model tool caller."""

    ok: bool
    result: object
    informational: bool = False
    terminal: bool = False


class ToolExecutor:
    """Execute the permission-checked tool set in one target repository."""

    def __init__(
        self,
        repo_root: Path,
        role: str,
        state: str,
        write_paths: tuple[str, ...],
        test_paths: tuple[str, ...],
        frozen_tests: tuple[str, ...] = (),
        evidence: Mapping[str, object] | None = None,
        test_command: tuple[str, ...] = (),
        test_timeout_s: int = 600,
        handlers: Mapping[
            str,
            Callable[[Mapping[str, object]], object],
        ] | None = None,
        max_read_bytes: int = DEFAULT_MAX_READ_BYTES,
        max_test_output_bytes: int = DEFAULT_MAX_TEST_OUTPUT_BYTES,
    ) -> None:
        """Initialize one bounded tool execution context."""
        self.repo_root = Path(repo_root)
        self.role = role
        self.state = state
        self.write_paths = tuple(write_paths)
        self.test_paths = tuple(test_paths)
        self.frozen_tests = tuple(
            posixpath.normpath(path.replace("\\", "/"))
            for path in frozen_tests
        )
        self.evidence = dict(evidence or {})
        self.test_command = tuple(test_command)
        self.test_timeout_s = test_timeout_s
        self.handlers = dict(handlers or {})
        self.max_read_bytes = max_read_bytes
        self.max_test_output_bytes = max_test_output_bytes

    def execute(
        self,
        tool_name: str,
        arguments: Mapping[str, object],
    ) -> ToolExecutionResult:
        """Execute one permitted model tool."""
        try:
            ToolRegistry().execute(self.role, self.state, tool_name)
        except ToolPermissionError as error:
            raise ToolExecutionError(str(error)) from error

        if tool_name == "read_file":
            return self._read_file(arguments)
        if tool_name == "list_dir":
            return self._list_dir(arguments)
        if tool_name == "write_file":
            return self._write_file(arguments)
        if tool_name == "run_tests":
            return self._run_tests(arguments)
        if tool_name == "read_evidence":
            return ToolExecutionResult(ok=True, result=dict(self.evidence))
        if tool_name in ToolRegistry.TERMINAL_TOOLS:
            if (
                tool_name == "submit_done"
                and self.state == "RED"
                and self.test_command
                and "pytest" in " ".join(self.test_command)
            ):
                self._preflight_red_collection()
            return ToolExecutionResult(
                ok=True,
                result=dict(arguments),
                terminal=True,
            )
        handler = self.handlers.get(tool_name)
        if handler is None:
            raise ToolExecutionError(
                f"tool has no deterministic handler: {tool_name}"
            )
        try:
            result = handler(dict(arguments))
        except ToolExecutionError:
            raise
        except (KeyError, TypeError, ValueError, OSError) as error:
            raise ToolExecutionError(
                f"tool handler failed for {tool_name}: {error}"
            ) from error
        return ToolExecutionResult(ok=True, result=result)

    def _path_argument(self, arguments: Mapping[str, object]) -> tuple[str, Path]:
        """Validate and resolve a required path argument."""
        path = arguments.get("path")
        if not isinstance(path, str) or not path:
            raise ToolExecutionError("path argument must be a non-empty string")
        try:
            return path, resolve_repo_path(self.repo_root, path)
        except PathSafetyError as error:
            raise ToolExecutionError(str(error)) from error

    def _read_file(
        self,
        arguments: Mapping[str, object],
    ) -> ToolExecutionResult:
        """Read one regular file inside the repository."""
        _, resolved = self._path_argument(arguments)
        if not resolved.is_file():
            raise ToolExecutionError(f"path is not a file: {resolved}")
        try:
            with resolved.open("rb") as stream:
                raw = stream.read(self.max_read_bytes + 1)
            if len(raw) <= self.max_read_bytes:
                content = raw.decode("utf-8")
            else:
                content = _decode_truncated_utf8(
                    raw[: self.max_read_bytes],
                    self.max_read_bytes,
                )
        except (OSError, UnicodeError) as error:
            raise ToolExecutionError(
                f"cannot read path {resolved}: {error}"
            ) from error
        return ToolExecutionResult(ok=True, result=content)

    def _list_dir(
        self,
        arguments: Mapping[str, object],
    ) -> ToolExecutionResult:
        """List sorted entries in one repository directory."""
        _, resolved = self._path_argument(arguments)
        if not resolved.is_dir():
            raise ToolExecutionError(f"path is not a directory: {resolved}")
        try:
            entries = tuple(
                sorted(entry.name for entry in resolved.iterdir())
            )
        except OSError as error:
            raise ToolExecutionError(
                f"cannot list path {resolved}: {error}"
            ) from error
        return ToolExecutionResult(ok=True, result=entries)

    def _write_file(
        self,
        arguments: Mapping[str, object],
    ) -> ToolExecutionResult:
        """Write one permitted file without escaping repository scope."""
        relative, resolved = self._path_argument(arguments)
        content = arguments.get("content")
        if not isinstance(content, str):
            raise ToolExecutionError("content argument must be a string")
        try:
            reject_contract_write(self.repo_root, relative)
        except PathSafetyError as error:
            raise ToolExecutionError(str(error)) from error
        if Path(relative).name in {"TODO.md", "MEMORY.md"}:
            raise ToolExecutionError(
                f"contract write protection rejects {Path(relative).name}"
            )

        normalized = (
            resolved.relative_to(self.repo_root.expanduser().resolve())
            .as_posix()
        )
        if self.state == "RED":
            if not _matches_any(normalized, self.test_paths):
                allowed = ", ".join(self.test_paths) or "(none)"
                raise ToolExecutionError(
                    f"path is outside RED test_paths: {relative}. "
                    "You are in stage RED (tests only). Do NOT write "
                    "production code yet—implementation happens in GREEN. "
                    f"Write only under test_paths ({allowed}), guard missing "
                    "imports with try/except ImportError, then call "
                    "submit_done(stage='RED')."
                )
        elif self.state == "GREEN":
            if normalized in self.frozen_tests:
                raise ToolExecutionError(
                    f"path is a frozen test: {relative}. "
                    "Frozen RED tests cannot be modified in GREEN; fix the "
                    "implementation under write_paths instead, or call "
                    "object_to_test if the test contradicts SPEC.md."
                )
            if not _matches_any(normalized, self.write_paths):
                allowed = ", ".join(self.write_paths) or "(none)"
                raise ToolExecutionError(
                    f"path is outside GREEN write_paths: {relative}. "
                    f"Allowed write_paths: {allowed}."
                )
        else:
            raise ToolExecutionError(
                f"write_file is not permitted in state {self.state}"
            )

        resolved.parent.mkdir(parents=True, exist_ok=True)
        try:
            resolved.write_text(content, encoding="utf-8")
        except OSError as error:
            raise ToolExecutionError(
                f"cannot write path {resolved}: {error}"
            ) from error
        return ToolExecutionResult(ok=True, result={"path": relative})

    def _run_tests(
        self,
        arguments: Mapping[str, object],
    ) -> ToolExecutionResult:
        """Run configured tests as informational model evidence only."""
        if not self.test_command:
            raise ToolExecutionError("test_command is not configured")
        selection = arguments.get("selection")
        if selection is None:
            selection_args: tuple[str, ...] = ()
        elif isinstance(selection, str):
            selection_args = (selection,)
        elif isinstance(selection, list) and all(
            isinstance(item, str) for item in selection
        ):
            selection_args = tuple(selection)
        else:
            raise ToolExecutionError(
                "selection must be a string or list of strings"
            )
        for selected in selection_args:
            try:
                resolve_repo_path(self.repo_root, selected)
            except PathSafetyError as error:
                raise ToolExecutionError(str(error)) from error

        try:
            completed = subprocess.run(
                [*self.test_command, *selection_args],
                cwd=self.repo_root,
                check=False,
                capture_output=True,
                text=True,
                timeout=self.test_timeout_s,
                shell=False,
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            )
        except subprocess.TimeoutExpired as error:
            raise ToolExecutionError(
                f"informational test run timed out after "
                f"{self.test_timeout_s} seconds"
            ) from error
        except OSError as error:
            raise ToolExecutionError(
                f"cannot run test command: {error}"
            ) from error
        result_data: dict[str, object] = {
            "returncode": completed.returncode,
            "stdout": _truncate_text(
                completed.stdout,
                self.max_test_output_bytes,
            ),
            "stderr": _truncate_text(
                completed.stderr,
                self.max_test_output_bytes,
            ),
        }
        if self.state == "RED":
            combined = f"{completed.stdout}\n{completed.stderr}"
            if completed.returncode == 2 or "ERROR collecting" in combined:
                result_data["hint"] = (
                    "RED CHECK FAILED: pytest hit a collection/ImportError "
                    "(exit code 2). Gatekeep RED requires tests to be "
                    "collected and fail with AssertionError or "
                    "NotImplementedError (exit code 1). Wrap missing imports "
                    "in `try: ... except ImportError: Symbol = None` and "
                    "assert `Symbol is not None`, then re-run `run_tests`."
                )
            elif completed.returncode == 0:
                result_data["hint"] = (
                    "RED CHECK FAILED: tests passed (exit code 0), but RED "
                    "tests must fail with AssertionError or "
                    "NotImplementedError."
                )
            elif completed.returncode == 1:
                result_data["hint"] = (
                    "Tests collected and failed as expected for RED. "
                    "Call submit_done(stage='RED') now."
                )
        return ToolExecutionResult(
            ok=completed.returncode == 0,
            result=result_data,
            informational=True,
        )

    def _preflight_red_collection(self) -> None:
        """Reject submit_done(RED) immediately if pytest hits a collection error."""
        try:
            completed = subprocess.run(
                [*self.test_command, "--collect-only", "-q"],
                cwd=self.repo_root,
                check=False,
                capture_output=True,
                text=True,
                timeout=min(30, max(1, self.test_timeout_s)),
                shell=False,
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            )
        except (subprocess.TimeoutExpired, OSError):
            return
        if completed.returncode != 2:
            return
        combined = "\n".join(
            part.strip()
            for part in (completed.stdout, completed.stderr)
            if part and part.strip()
        )
        snippet = combined[-1500:] if combined else ""
        raise ToolExecutionError(
            "Cannot submit_done(stage='RED'): pytest failed to collect your "
            "tests (ImportError/SyntaxError). Gatekeep RED requires pytest to "
            "collect every test and fail with AssertionError or "
            "NotImplementedError. Wrap any not-yet-implemented import in "
            "`try: ... except ImportError: Symbol = None` and assert "
            "`Symbol is not None` inside the test function, update the test "
            "file with write_file, then call submit_done(stage='RED')."
            + (f"\n{snippet}" if snippet else "")
        )


def _decode_truncated_utf8(head: bytes, max_bytes: int) -> str:
    """Decode a truncated UTF-8 prefix without splitting multi-byte characters."""
    for trim in range(4):
        chunk = head[:-trim] if trim else head
        try:
            text = chunk.decode("utf-8")
            return f"{text}\n...[truncated to {max_bytes} bytes]"
        except UnicodeDecodeError as error:
            if error.start < len(chunk) - 3:
                raise
    return head.decode("utf-8")


def _truncate_text(text: str, max_bytes: int) -> str:
    """Bound UTF-8 text to max_bytes with an explicit truncation notice."""
    if len(text) > max_bytes:
        head = text[:max_bytes].encode("utf-8")[:max_bytes]
        return _decode_truncated_utf8(head, max_bytes)
    encoded = text.encode("utf-8")
    if len(encoded) <= max_bytes:
        return text
    return _decode_truncated_utf8(encoded[:max_bytes], max_bytes)


def _matches_any(path: str, patterns: tuple[str, ...]) -> bool:
    """Return whether a repo-relative path matches any configured glob."""
    for pattern in patterns:
        normalized = pattern.replace("\\", "/").rstrip("/")
        if normalized.endswith("/**"):
            prefix = normalized[:-3]
            if path == prefix or path.startswith(f"{prefix}/"):
                return True
        elif fnmatch(path, normalized):
            return True
    return False
