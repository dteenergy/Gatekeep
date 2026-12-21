"""OpenAI-compatible local model client."""

from dataclasses import dataclass
import json
from typing import Callable, Iterable, Mapping
import time

import httpx


class ModelClientError(Exception):
    """Raised when a model request fails permanently."""


RETRYABLE_TRANSPORT_ERRORS = (
    TimeoutError,
    ConnectionError,
    OSError,
    httpx.TimeoutException,
    httpx.ConnectError,
    httpx.TransportError,
)


class HttpModelTransport:
    """Pooled HTTP transport for OpenAI-compatible local model endpoints."""

    def __init__(
        self,
        timeout_s: float,
        client: httpx.Client | None = None,
    ) -> None:
        """Initialize a pooled HTTP transport with an explicit timeout."""
        self.timeout_s = float(timeout_s)
        self._owns_client = client is None
        self._client = (
            client
            if client is not None
            else httpx.Client(timeout=self.timeout_s)
        )
        self.closed = False

    def __call__(
        self,
        url: str,
        payload: dict[str, object],
    ) -> object:
        """Send one JSON POST request over the pooled HTTP client."""
        response = self._client.post(
            url,
            json=payload,
            timeout=self.timeout_s,
        )
        response.raise_for_status()
        return response.json()

    def close(self) -> None:
        """Close the owned HTTP client deterministically."""
        if self.closed:
            return
        if self._owns_client:
            self._client.close()
        self.closed = True

    def __enter__(self) -> "HttpModelTransport":
        """Enter the transport context."""
        return self

    def __exit__(
        self,
        exc_type: object,
        exc_value: object,
        traceback: object,
    ) -> None:
        """Close the transport when leaving the context."""
        self.close()


@dataclass(frozen=True)
class ModelResponse:
    """Minimal model response."""

    content: str | None
    tool_calls: tuple[str, ...] = ()


def build_chat_payload(
    model: str,
    messages: Iterable[Mapping[str, str]],
    tools: Iterable[Mapping[str, object]],
    temperature: float,
    num_ctx: int,
) -> dict[str, object]:
    """Build an OpenAI-compatible chat-completions payload."""
    payload: dict[str, object] = {
        "model": model,
        "messages": tuple(dict(message) for message in messages),
        "tools": tuple(dict(tool) for tool in tools),
        "temperature": temperature,
        "options": {"num_ctx": num_ctx},
    }
    return payload


def send_chat(
    endpoint: str,
    payload: Mapping[str, object],
    post: Callable[[str, dict[str, object]], object],
    sleep: Callable[[float], None] = time.sleep,
) -> ModelResponse:
    """Send a chat request with two retries and backoff."""
    url = f"{endpoint.rstrip('/')}/chat/completions"
    request_payload = dict(payload)
    delays = (0.25, 0.5)

    for attempt in range(3):
        try:
            response = post(url, request_payload)
            if isinstance(response, dict):
                choices = response.get("choices")
                if isinstance(choices, list) and choices:
                    message = choices[0].get("message")
                    if isinstance(message, dict):
                        content = message.get("content")
                        if isinstance(content, str):
                            return ModelResponse(content=content)
                        tool_calls = message.get("tool_calls")
                        calls = _normalize_tool_calls(tool_calls)
                        if calls:
                            return ModelResponse(
                                content=None,
                                tool_calls=calls,
                            )
            raise ModelClientError(
                "model response did not contain content or tool calls"
            )
        except ModelClientError:
            raise
        except RETRYABLE_TRANSPORT_ERRORS as error:
            if attempt == 2:
                raise ModelClientError(
                    "model request failed after 3 attempts"
                ) from error
            sleep(delays[attempt])

    raise ModelClientError("model request failed")


def _normalize_tool_calls(value: object) -> tuple[str, ...]:
    """Normalize OpenAI tool calls into agent-runner call strings."""
    if not isinstance(value, list):
        return ()
    calls: list[str] = []
    for tool_call in value:
        if not isinstance(tool_call, Mapping):
            continue
        function = tool_call.get("function")
        if not isinstance(function, Mapping):
            continue
        name = function.get("name")
        arguments = function.get("arguments", "{}")
        if not isinstance(name, str) or not name:
            continue
        if isinstance(arguments, str):
            try:
                json.loads(arguments)
            except json.JSONDecodeError:
                continue
            argument_text = arguments
        elif isinstance(arguments, Mapping):
            argument_text = json.dumps(dict(arguments), sort_keys=True)
        else:
            continue
        calls.append(f"{name}({argument_text})")
    return tuple(calls)
