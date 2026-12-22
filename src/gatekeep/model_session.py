"""Production request/tool-result sessions for Gatekeep model roles."""

from dataclasses import dataclass
import json
from pathlib import Path
import time
from typing import Callable, Mapping

from gatekeep.model_client import (
    HttpModelTransport,
    RETRYABLE_TRANSPORT_ERRORS,
    build_chat_payload,
)
from gatekeep.prompt_guard import (
    PromptGuardError,
    validate_prompt_length,
)
from gatekeep.tool_executor import ToolExecutionError, ToolExecutor
from gatekeep.tools import ToolRegistry


class ModelSessionError(Exception):
    """Raised when a bounded model session cannot complete."""

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        recent_errors: tuple[str, ...] = (),
    ) -> None:
        """Initialize a session error with optional structured context."""
        super().__init__(message)
        self.code = code or message
        self.recent_errors = tuple(recent_errors)


@dataclass(frozen=True)
class ModelSessionResult:
    """Completed model-session deliverable and trace metadata."""

    deliverable: dict[str, object]
    turns: int


class ModelSession:
    """Run repeated model requests and execute returned tool calls."""

    def __init__(
        self,
        endpoint: str,
        model: str,
        messages: tuple[Mapping[str, object], ...],
        tools: tuple[Mapping[str, object], ...],
        executor: ToolExecutor,
        trace_file: Path,
        max_turns: int,
        timeout_s: int,
        post: Callable[[str, dict[str, object]], object] | None = None,
        num_ctx: int = 32768,
        temperature: float = 0.0,
        sleep: Callable[[float], None] = time.sleep,
        reserved_output_tokens: int | None = None,
        request_timeout_s: float | None = None,
    ) -> None:
        """Initialize one bounded model session."""
        self.endpoint = endpoint
        self.model = model
        self.messages = tuple(dict(message) for message in messages)
        self.tools = tuple(dict(tool) for tool in tools)
        self.executor = executor
        self.trace_file = Path(trace_file)
        self.max_turns = max_turns
        self.timeout_s = timeout_s
        self.post = post
        self.num_ctx = num_ctx
        self.temperature = temperature
        self.sleep = sleep
        self.reserved_output_tokens = reserved_output_tokens
        self.request_timeout_s = request_timeout_s
        self._trace_stream = None

    def run(self) -> ModelSessionResult:
        """Execute the production model/tool loop."""
        if self.max_turns < 1:
            raise ModelSessionError("MAX_TURNS")
        if self.timeout_s < 1:
            raise ModelSessionError("TIMEOUT")

        started = time.monotonic()
        malformed_streak = 0
        turns = 0
        messages: list[dict[str, object]] = [
            dict(message) for message in self.messages
        ]
        self.trace_file.parent.mkdir(parents=True, exist_ok=True)
        owned_transport: HttpModelTransport | None = None
        if self.post is None:
            effective_timeout = (
                self.request_timeout_s
                if self.request_timeout_s is not None
                else float(self.timeout_s)
            )
            owned_transport = HttpModelTransport(timeout_s=effective_timeout)
            post_fn: Callable[[str, dict[str, object]], object] = owned_transport
        else:
            post_fn = self.post

        try:
            with self.trace_file.open("a", encoding="utf-8") as trace_stream:
                self._trace_stream = trace_stream
                return self._run_loop(
                    started=started,
                    malformed_streak=malformed_streak,
                    turns=turns,
                    messages=messages,
                    post_fn=post_fn,
                )
        finally:
            self._trace_stream = None
            if owned_transport is not None:
                owned_transport.close()

    def _run_loop(
        self,
        *,
        started: float,
        malformed_streak: int,
        turns: int,
        messages: list[dict[str, object]],
        post_fn: Callable[[str, dict[str, object]], object],
    ) -> ModelSessionResult:
        """Execute bounded model turns using the active transport."""
        traced_message_count = 0
        sized_message_count = 0
        tools_json = json.dumps(list(self.tools), sort_keys=True)
        prompt_chars = len(tools_json) + 25
        prompt_bytes = len(tools_json.encode("utf-8")) + 25
        terminal_tools = self._terminal_tool_names()
        last_error_key: tuple[str, str] | None = None
        repeated_error_count = 0
        recent_errors: list[str] = []
        while True:
            if turns >= self.max_turns:
                self._fail("MAX_TURNS", recent_errors=tuple(recent_errors))
            if time.monotonic() - started > self.timeout_s:
                self._fail("TIMEOUT", recent_errors=tuple(recent_errors))

            turns += 1
            request_started = time.monotonic()
            payload = build_chat_payload(
                model=self.model,
                messages=messages,
                tools=self.tools,
                temperature=self.temperature,
                num_ctx=self.num_ctx,
            )
            reserved = (
                self.reserved_output_tokens
                if self.reserved_output_tokens is not None
                else min(1024, max(0, self.num_ctx // 4))
            )
            if sized_message_count < len(messages):
                delta_json = json.dumps(
                    messages[sized_message_count:],
                    sort_keys=True,
                )
                prompt_chars += len(delta_json)
                prompt_bytes += len(delta_json.encode("utf-8"))
                sized_message_count = len(messages)
            try:
                validate_prompt_length(
                    prompt_chars,
                    prompt_bytes,
                    num_ctx=self.num_ctx,
                    reserved_output_tokens=reserved,
                )
            except PromptGuardError as error:
                self._fail(str(error))
            if turns == 1:
                self._trace(
                    {
                        "kind": "request",
                        "turn": turns,
                        "model": self.model,
                        "messages": list(messages),
                        "tools": list(self.tools),
                        "temperature": self.temperature,
                        "options": {"num_ctx": self.num_ctx},
                        "duration_ms": 0,
                    }
                )
            else:
                self._trace(
                    {
                        "kind": "request",
                        "turn": turns,
                        "model": self.model,
                        "delta_messages": list(
                            messages[traced_message_count:]
                        ),
                        "message_count": len(messages),
                        "duration_ms": 0,
                    }
                )
            traced_message_count = len(messages)
            raw = self._post_with_retries(payload, post_fn)

            duration_ms = int(
                (time.monotonic() - request_started) * 1000
            )
            usage = self._extract_token_usage(raw)
            self._trace(
                {
                    "kind": "response",
                    "turn": turns,
                    "response": raw,
                    "prompt_tokens": usage["prompt_tokens"],
                    "completion_tokens": usage["completion_tokens"],
                    "total_tokens": usage["total_tokens"],
                    "duration_ms": duration_ms,
                }
            )
            message = self._response_message(raw)
            content = message.get("content")
            tool_calls = message.get("tool_calls")
            if isinstance(content, str) and not tool_calls:
                self._fail(
                    "plain text response is not a terminal tool deliverable"
                )
            if not isinstance(tool_calls, list) or not tool_calls:
                self._fail("response did not contain structured tool calls")

            assistant_message: dict[str, object] = {
                "role": "assistant",
                "tool_calls": tool_calls,
            }
            if content is not None:
                assistant_message["content"] = content
            messages.append(assistant_message)

            valid_calls = 0
            for call in tool_calls:
                parsed = self._parse_tool_call(call)
                if parsed is None:
                    malformed_streak += 1
                    call_id = self._call_id(call)
                    self._trace(
                        {
                            "kind": "tool_call",
                            "call": call,
                            "malformed": True,
                        }
                    )
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": call_id,
                            "content": json.dumps(
                                {
                                    "error": "MALFORMED_TOOL_CALL",
                                    "detail": (
                                        "function arguments must be valid JSON"
                                    ),
                                },
                                sort_keys=True,
                            ),
                        }
                    )
                    self._trace(
                        {
                            "kind": "tool_result",
                            "tool_call_id": call_id,
                            "structured_error": "MALFORMED_TOOL_CALL",
                        }
                    )
                    if malformed_streak >= 3:
                        self._fail("MALFORMED_TOOL_CALLS")
                    continue

                malformed_streak = 0
                valid_calls += 1
                call_id, tool_name, arguments = parsed
                self._trace(
                    {
                        "kind": "tool_call",
                        "call_id": call_id,
                        "tool": tool_name,
                        "arguments": arguments,
                        "malformed": False,
                    }
                )
                try:
                    execution = self.executor.execute(tool_name, arguments)
                except ToolExecutionError as error:
                    error_text = str(error)
                    error_key = (tool_name, error_text)
                    if error_key == last_error_key:
                        repeated_error_count += 1
                    else:
                        last_error_key = error_key
                        repeated_error_count = 1
                    if not recent_errors or recent_errors[-1] != error_text:
                        recent_errors.append(error_text)
                        if len(recent_errors) > 3:
                            recent_errors.pop(0)
                    error_payload: dict[str, object] = {
                        "error": (
                            "not permitted"
                            if "not permitted" in error_text
                            else "TOOL_EXECUTION_ERROR"
                        ),
                        "detail": error_text,
                    }
                    hint = self._steering_hint(
                        turns=turns,
                        terminal_tools=terminal_tools,
                        repeated_error_count=repeated_error_count,
                    )
                    if hint:
                        error_payload["hint"] = hint
                    result_content = json.dumps(
                        error_payload,
                        sort_keys=True,
                    )
                    self._trace(
                        {
                            "kind": "tool_result",
                            "tool_call_id": call_id,
                            "structured_error": result_content,
                        }
                    )
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": call_id,
                            "content": result_content,
                        }
                    )
                    continue

                last_error_key = None
                repeated_error_count = 0
                result_payload: dict[str, object] = {
                    "ok": execution.ok,
                    "result": execution.result,
                    "informational": execution.informational,
                }
                if not execution.terminal:
                    hint = self._steering_hint(
                        turns=turns,
                        terminal_tools=terminal_tools,
                        repeated_error_count=0,
                    )
                    if hint:
                        result_payload["hint"] = hint
                result_content = json.dumps(
                    result_payload,
                    sort_keys=True,
                )
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call_id,
                        "content": result_content,
                    }
                )
                self._trace(
                    {
                        "kind": "tool_result",
                        "tool_call_id": call_id,
                        "result": execution.result,
                        "informational": execution.informational,
                    }
                )
                if execution.terminal:
                    return ModelSessionResult(
                        deliverable={
                            "terminal_tool": tool_name,
                            "arguments": arguments,
                        },
                        turns=turns,
                    )

            if valid_calls == 0:
                continue

    def _response_message(
        self,
        raw: object,
    ) -> dict[str, object]:
        """Extract one OpenAI assistant message."""
        if not isinstance(raw, Mapping):
            self._fail("model response must be an object")
        choices = raw.get("choices")
        if not isinstance(choices, list) or not choices:
            self._fail("model response did not contain choices")
        first = choices[0]
        if not isinstance(first, Mapping):
            self._fail("model response choice must be an object")
        message = first.get("message")
        if not isinstance(message, Mapping):
            self._fail("model response did not contain a message")
        return dict(message)

    def _post_with_retries(
        self,
        payload: dict[str, object],
        post_fn: Callable[[str, dict[str, object]], object] | None = None,
    ) -> object:
        """Send one model turn with two transport retries."""
        url = f"{self.endpoint.rstrip('/')}/chat/completions"
        delays = (0.25, 0.5)
        sender = post_fn if post_fn is not None else self.post
        if sender is None:
            raise ModelSessionError("model transport is not configured")
        for attempt in range(3):
            try:
                return sender(url, payload)
            except RETRYABLE_TRANSPORT_ERRORS as error:
                if attempt == 2:
                    raise ModelSessionError(
                        "model request failed after 3 attempts"
                    ) from error
                self.sleep(delays[attempt])
        raise ModelSessionError("model request failed")

    def _parse_tool_call(
        self,
        value: object,
    ) -> tuple[str, str, dict[str, object]] | None:
        """Parse one OpenAI function tool call."""
        if not isinstance(value, Mapping):
            return None
        call_id = value.get("id")
        function = value.get("function")
        if not isinstance(call_id, str) or not isinstance(function, Mapping):
            return None
        name = function.get("name")
        encoded = function.get("arguments")
        if not isinstance(name, str) or not name:
            return None
        if not isinstance(encoded, str):
            return None
        try:
            arguments = json.loads(encoded)
        except json.JSONDecodeError:
            return None
        if not isinstance(arguments, dict):
            return None
        return call_id, name, arguments

    def _call_id(self, value: object) -> str:
        """Return a stable ID for malformed tool feedback."""
        if isinstance(value, Mapping) and isinstance(value.get("id"), str):
            return str(value["id"])
        return "malformed-call"

    @staticmethod
    def _extract_token_usage(raw: object) -> dict[str, int | None]:
        """Extract normalized integer token counts from an OpenAI response."""
        normalized: dict[str, int | None] = {
            "prompt_tokens": None,
            "completion_tokens": None,
            "total_tokens": None,
        }
        if not isinstance(raw, Mapping):
            return normalized
        usage = raw.get("usage")
        if not isinstance(usage, Mapping):
            return normalized
        for key in normalized:
            value = usage.get(key)
            if isinstance(value, int) and not isinstance(value, bool):
                normalized[key] = value
        return normalized

    def _trace(self, entry: Mapping[str, object]) -> None:
        """Append one JSONL trace entry."""
        line = json.dumps(dict(entry), sort_keys=True) + "\n"
        if self._trace_stream is not None:
            self._trace_stream.write(line)
            self._trace_stream.flush()
            return
        with self.trace_file.open("a", encoding="utf-8") as stream:
            stream.write(line)

    def _terminal_tool_names(self) -> tuple[str, ...]:
        """Return terminal tool names exposed to this model session."""
        names: list[str] = []
        for tool in self.tools:
            function = tool.get("function")
            if not isinstance(function, Mapping):
                continue
            name = function.get("name")
            if isinstance(name, str) and name in ToolRegistry.TERMINAL_TOOLS:
                names.append(name)
        return tuple(names)

    def _steering_hint(
        self,
        *,
        turns: int,
        terminal_tools: tuple[str, ...],
        repeated_error_count: int,
    ) -> str:
        """Build a concise steering hint for stuck loops or low turn budget."""
        hints: list[str] = []
        if repeated_error_count >= 2:
            hints.append(
                "You repeated the same failing tool call. "
                "Stop retrying it and choose a different action."
            )
        remaining = self.max_turns - turns
        if 0 < remaining <= 2 and terminal_tools:
            terminal_list = " or ".join(terminal_tools)
            hints.append(
                f"Only {remaining} turn(s) remaining "
                f"(turn {turns}/{self.max_turns}). "
                f"Finish your work and call {terminal_list} now."
            )
        return " ".join(hints)

    def _fail(
        self,
        message: str,
        *,
        recent_errors: tuple[str, ...] = (),
    ) -> None:
        """Raise a session failure after recording its error."""
        self._trace(
            {
                "kind": "error",
                "error": message,
            }
        )
        raise ModelSessionError(
            message,
            code=message,
            recent_errors=recent_errors,
        )
