import httpx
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


@pytest.mark.criterion("AC-18")
@pytest.mark.criterion("AC-106")
def test_send_chat_retries_httpx_timeout_and_connect_errors() -> None:
    errors = iter(
        (
            httpx.ReadTimeout("slow local model"),
            httpx.ConnectError("endpoint restarting"),
        )
    )
    sleeps: list[float] = []
    attempts = 0

    def flaky_post(url: str, payload: dict[str, object]) -> dict[str, object]:
        nonlocal attempts
        attempts += 1
        try:
            raise next(errors)
        except StopIteration:
            return {"choices": [{"message": {"content": "ok"}}]}

    response = model_client.send_chat(
        endpoint="http://localhost:11434/v1",
        payload={"model": "local-model", "messages": ()},
        post=flaky_post,
        sleep=sleeps.append,
    )

    assert response.content == "ok"
    assert attempts == 3
    assert sleeps == [0.25, 0.5]


@pytest.mark.criterion("AC-106")
def test_http_model_transport_reuses_client_applies_timeout_and_closes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created: list[object] = []

    class FakeResponse:
        def raise_for_status(self) -> "FakeResponse":
            return self

        def json(self) -> dict[str, object]:
            return {"choices": [{"message": {"content": "ok"}}]}

    class FakeClient:
        def __init__(self, *, timeout: float) -> None:
            self.timeout = timeout
            self.calls: list[tuple[str, float]] = []
            self.closed = False
            created.append(self)

        def post(
            self,
            url: str,
            *,
            json: dict[str, object],
            timeout: float,
        ) -> FakeResponse:
            self.calls.append((url, timeout))
            return FakeResponse()

        def close(self) -> None:
            self.closed = True

    monkeypatch.setattr(httpx, "Client", FakeClient)

    with model_client.HttpModelTransport(timeout_s=180) as transport:
        transport("http://localhost:11434/v1/chat/completions", {"a": 1})
        transport("http://localhost:11434/v1/chat/completions", {"a": 2})

    assert len(created) == 1
    client = created[0]
    assert client.timeout == 180.0
    assert len(client.calls) == 2
    assert all(call_timeout == 180.0 for _, call_timeout in client.calls)
    assert client.closed is True
