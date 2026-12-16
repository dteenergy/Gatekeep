import pytest

from gatekeep.model_client import ModelClientError, ModelResponse
import gatekeep.model_client as model_client


@pytest.mark.criterion("AC-18")
def test_request_payload_targets_openai_compatible_endpoint() -> None:
    payload = model_client.build_chat_payload(
        model="local-model",
        messages=({"role": "user", "content": "hello"},),
        tools=({"type": "function", "function": {"name": "read_file"}},),
        temperature=0.0,
        num_ctx=32768,
    )

    assert payload["model"] == "local-model"
    assert payload["messages"][0]["content"] == "hello"
    assert payload["tools"][0]["function"]["name"] == "read_file"
    assert payload["options"]["num_ctx"] == 32768


@pytest.mark.criterion("AC-18")
def test_transport_failures_retry_two_times_with_backoff() -> None:
    calls: list[float] = []

    def failing_post(url: str, payload: dict[str, object]) -> object:
        calls.append(float(len(payload["messages"])))
        raise TimeoutError("local endpoint timeout")

    with pytest.raises(ModelClientError, match="failed"):
        model_client.send_chat(
            endpoint="http://localhost:11434/v1",
            payload={"model": "local-model", "messages": ()},
            post=failing_post,
            sleep=lambda seconds: None,
        )

    assert len(calls) == 3


@pytest.mark.criterion("AC-18")
def test_retry_succeeds_on_third_attempt() -> None:
    attempts = 0

    def flaky_post(url: str, payload: dict[str, object]) -> dict[str, object]:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise TimeoutError("timeout")
        return {"choices": [{"message": {"content": "ready"}}]}

    response = model_client.send_chat(
        endpoint="http://localhost:11434/v1",
        payload={"model": "local-model", "messages": ()},
        post=flaky_post,
        sleep=lambda seconds: None,
    )

    assert isinstance(response, ModelResponse)
    assert response.content == "ready"
    assert attempts == 3
