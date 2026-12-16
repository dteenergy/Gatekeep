"""OpenAI-compatible local model client."""

from dataclasses import dataclass
from typing import Callable, Iterable, Mapping
import time


class ModelClientError(Exception):
    """Raised when a model request fails permanently."""


@dataclass(frozen=True)
class ModelResponse:
    """Minimal model response."""

    content: str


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
            raise ModelClientError("model response did not contain message content")
        except ModelClientError:
            raise
        except (TimeoutError, ConnectionError, OSError) as error:
            if attempt == 2:
                raise ModelClientError(
                    "model request failed after 3 attempts"
                ) from error
            sleep(delays[attempt])

    raise ModelClientError("model request failed")
