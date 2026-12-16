"""LLM client tests use fake provider responses and never access the network."""

import asyncio
import time
from collections import deque
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from groq import APIConnectionError, APIStatusError, APITimeoutError, RateLimitError

from llm.base import (
    DEFAULT_MODEL,
    LLMError,
    LLMRateLimited,
    LLMResponse,
    LLMBadResponse,
    LLMTimeout,
    ToolCallRequest,
)
from llm.cassette import CassetteLLM, CassetteMiss
from llm.fake import ScriptedLLM
from llm.groq_client import GroqLLMClient


def _provider_response(
    *,
    text: str | None = "answer",
    tool_calls: list[Any] | None = None,
    prompt_tokens: int = 7,
    completion_tokens: int = 5,
) -> Any:
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content=text, tool_calls=tool_calls)
            )
        ],
        usage=SimpleNamespace(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
        ),
        model=DEFAULT_MODEL,
    )


class FakeCompletions:
    def __init__(self, responses: list[Any]) -> None:
        self.responses = deque(responses)
        self.calls: list[dict[str, Any]] = []

    async def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        response = self.responses.popleft()
        if isinstance(response, BaseException):
            raise response
        if response == "hang":
            await asyncio.sleep(60)
        return response


def _provider(responses: list[Any]) -> tuple[Any, FakeCompletions]:
    completions = FakeCompletions(responses)
    provider = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    return provider, completions


def _status_error(status_code: int, retry_after: str | None = None) -> APIStatusError:
    headers = {"retry-after": retry_after} if retry_after is not None else {}
    response = httpx.Response(
        status_code,
        headers=headers,
        request=httpx.Request(
            "POST", "https://api.groq.com/openai/v1/chat/completions"
        ),
    )
    error_type = RateLimitError if status_code == 429 else APIStatusError
    return error_type("simulated provider response", response=response, body=None)


def _connection_error() -> APIConnectionError:
    request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    return APIConnectionError(request=request)


@pytest.mark.asyncio
@pytest.mark.parametrize("method", ["complete", "complete_with_tools"])
async def test_connection_error_retries_then_succeeds(method: str):
    provider, completions = _provider(
        [_connection_error(), _provider_response(text="recovered")]
    )

    client = GroqLLMClient(
        client=provider,
        sleep=lambda _delay: asyncio.sleep(0),
        uniform=lambda _low, _high: 0,
    )
    if method == "complete":
        response = await client.complete([])
    else:
        response = await client.complete_with_tools([], [])

    assert response.text == "recovered"
    assert len(completions.calls) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("method", ["complete", "complete_with_tools"])
async def test_connection_error_exhaustion_has_clear_message(method: str):
    provider, completions = _provider(
        [_connection_error(), _connection_error(), _connection_error()]
    )
    client = GroqLLMClient(
        client=provider,
        sleep=lambda _delay: asyncio.sleep(0),
        uniform=lambda _low, _high: 0,
    )

    with pytest.raises(LLMError, match="connection failed"):
        if method == "complete":
            await client.complete([])
        else:
            await client.complete_with_tools([], [])

    assert len(completions.calls) == 3


@pytest.mark.asyncio
async def test_complete_uses_json_mode_and_surfaces_token_usage():
    provider, completions = _provider([_provider_response(text='{"ok":true}')])
    client = GroqLLMClient(client=provider)

    response = await client.complete(
        [{"role": "user", "content": "return json"}], json_mode=True
    )

    assert completions.calls[0]["response_format"] == {"type": "json_object"}
    assert response.text == '{"ok":true}'
    assert response.tokens_in == 7
    assert response.tokens_out == 5
    assert response.model == DEFAULT_MODEL
    assert response.latency_ms >= 0


@pytest.mark.asyncio
async def test_complete_with_tools_preserves_id_and_parses_arguments():
    provider_call = SimpleNamespace(
        id="call-123",
        function=SimpleNamespace(name="calculator", arguments='{"expression":"2+2"}'),
    )
    provider, _ = _provider([_provider_response(text=None, tool_calls=[provider_call])])
    client = GroqLLMClient(client=provider)

    response = await client.complete_with_tools(
        [{"role": "user", "content": "calculate"}],
        [{"type": "function", "function": {"name": "calculator"}}],
    )

    assert response.tool_calls == [
        ToolCallRequest(
            id="call-123",
            name="calculator",
            raw_arguments='{"expression":"2+2"}',
            parsed_arguments={"expression": "2+2"},
        )
    ]


@pytest.mark.asyncio
async def test_malformed_tool_arguments_are_not_replaced_with_empty_dict():
    provider_call = SimpleNamespace(
        id="call-bad",
        function=SimpleNamespace(name="calculator", arguments='{"expression":'),
    )
    provider, _ = _provider([_provider_response(text=None, tool_calls=[provider_call])])

    response = await GroqLLMClient(client=provider).complete_with_tools([], [])

    assert response.tool_calls[0].raw_arguments == '{"expression":'
    assert response.tool_calls[0].parsed_arguments is None


@pytest.mark.asyncio
async def test_rate_limit_retry_honors_retry_after_for_text_path():
    provider, completions = _provider(
        [_status_error(429, "0.25"), _provider_response(text="recovered")]
    )
    delays: list[float] = []

    async def fake_sleep(delay_s: float) -> None:
        delays.append(delay_s)

    client = GroqLLMClient(
        client=provider,
        sleep=fake_sleep,
        uniform=lambda _low, _high: 0.1,
    )
    response = await client.complete([{"role": "user", "content": "retry"}])

    assert response.text == "recovered"
    assert len(completions.calls) == 2
    assert delays == [0.25]


@pytest.mark.asyncio
async def test_non_429_client_error_is_not_retried():
    provider, completions = _provider([_status_error(400), _provider_response()])

    with pytest.raises(LLMBadResponse):
        await GroqLLMClient(client=provider).complete([])

    assert len(completions.calls) == 1


@pytest.mark.asyncio
async def test_tool_call_path_retries_server_errors():
    provider_call = SimpleNamespace(
        id="call-retried",
        function=SimpleNamespace(name="calculator", arguments='{"expression":"1+1"}'),
    )
    provider, completions = _provider(
        [_status_error(503), _provider_response(text=None, tool_calls=[provider_call])]
    )
    delays: list[float] = []

    async def fake_sleep(delay_s: float) -> None:
        delays.append(delay_s)

    response = await GroqLLMClient(
        client=provider,
        sleep=fake_sleep,
        uniform=lambda _low, _high: 0.2,
    ).complete_with_tools([], [])

    assert len(completions.calls) == 2
    assert delays == [0.2]
    assert response.tool_calls[0].id == "call-retried"


@pytest.mark.asyncio
async def test_provider_timeout_exception_is_retried():
    request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    provider, completions = _provider(
        [APITimeoutError(request=request), _provider_response(text="recovered")]
    )
    delays: list[float] = []

    async def fake_sleep(delay_s: float) -> None:
        delays.append(delay_s)

    response = await GroqLLMClient(
        client=provider,
        sleep=fake_sleep,
        uniform=lambda _low, _high: 0.15,
    ).complete([])

    assert len(completions.calls) == 2
    assert delays == [0.15]
    assert response.text == "recovered"


@pytest.mark.asyncio
async def test_hung_provider_call_is_bounded_by_async_timeout():
    provider, _ = _provider(["hang"])
    client = GroqLLMClient(client=provider, retry_attempts=1)
    started = time.monotonic()

    with pytest.raises(LLMTimeout):
        await client.complete([], timeout_s=1)

    assert time.monotonic() - started < 2


@pytest.mark.asyncio
async def test_timeout_budget_is_divided_across_attempts_after_hang():
    provider, completions = _provider(["hang", _provider_response(text="recovered")])
    client = GroqLLMClient(
        client=provider,
        retry_attempts=3,
        retry_base_s=0,
        retry_cap_s=0,
        uniform=lambda _low, _high: 0,
    )

    response = await client.complete([], timeout_s=0.6)

    assert response.text == "recovered"
    assert len(completions.calls) == 2
    assert completions.calls[0]["timeout"] == pytest.approx(0.2, abs=0.03)


@pytest.mark.asyncio
async def test_exhausted_rate_limit_preserves_retry_after():
    provider, _ = _provider([_status_error(429, "0.5")])
    client = GroqLLMClient(client=provider, retry_attempts=1)

    with pytest.raises(LLMRateLimited) as error:
        await client.complete([])

    assert error.value.retry_after_s == 0.5


@pytest.mark.asyncio
async def test_scripted_llm_records_requests_and_returns_queued_response():
    response = LLMResponse(text="fake answer", model=DEFAULT_MODEL)
    tool_response = LLMResponse(text=None, model=DEFAULT_MODEL)
    fake = ScriptedLLM([response, tool_response], delay_s=0.01)
    messages = [{"role": "user", "content": "hello"}]
    tools = [{"type": "function", "function": {"name": "calculator"}}]

    actual = await fake.complete(messages, json_mode=True, timeout_s=1)
    actual_tool_response = await fake.complete_with_tools(messages, tools, timeout_s=1)

    assert actual == response
    assert actual_tool_response == tool_response
    assert fake.requests[0] == {
        "method": "complete",
        "model": DEFAULT_MODEL,
        "messages": messages,
        "tools": None,
        "temperature": 0.3,
        "json_mode": True,
        "timeout_s": 1,
    }
    assert fake.requests[1] == {
        "method": "complete_with_tools",
        "model": DEFAULT_MODEL,
        "messages": messages,
        "tools": tools,
        "temperature": 0.3,
        "json_mode": False,
        "timeout_s": 1,
    }


@pytest.mark.asyncio
async def test_scripted_llm_raises_queued_exception():
    fake = ScriptedLLM([LLMBadResponse("scripted bad response")])

    with pytest.raises(LLMBadResponse, match="scripted bad response"):
        await fake.complete([])


@pytest.mark.asyncio
async def test_scripted_llm_timeout_raises_typed_error():
    fake = ScriptedLLM([LLMResponse(text="too late", model=DEFAULT_MODEL)], delay_s=60)
    started = time.monotonic()

    with pytest.raises(LLMTimeout):
        await fake.complete([], timeout_s=0.05)

    assert time.monotonic() - started < 1.05


@pytest.mark.asyncio
async def test_cassette_record_and_replay_are_byte_identical(tmp_path):
    response = LLMResponse(
        text="recorded response",
        tool_calls=[
            ToolCallRequest(
                id="call-1",
                name="calculator",
                raw_arguments='{"expression":"1+1"}',
                parsed_arguments={"expression": "1+1"},
            )
        ],
        tokens_in=3,
        tokens_out=2,
        latency_ms=15.5,
        model=DEFAULT_MODEL,
    )
    inner = ScriptedLLM([response])
    recorder = CassetteLLM(
        inner, cassette_dir=tmp_path, mode="record", model=DEFAULT_MODEL
    )
    messages = [{"role": "user", "content": "record this"}]
    recorded = await recorder.complete(messages)

    replay = CassetteLLM(cassette_dir=tmp_path, mode="replay", model=DEFAULT_MODEL)
    replayed = await replay.complete(messages)

    assert recorded.model_dump_json().encode() == replayed.model_dump_json().encode()
    assert len(inner.requests) == 1


@pytest.mark.asyncio
async def test_cassette_replay_miss_does_not_fall_through_to_inner_client(tmp_path):
    inner = ScriptedLLM([LLMResponse(text="must not be used", model=DEFAULT_MODEL)])
    replay = CassetteLLM(
        inner, cassette_dir=tmp_path, mode="replay", model=DEFAULT_MODEL
    )

    with pytest.raises(CassetteMiss):
        await replay.complete([{"role": "user", "content": "unknown"}])

    assert inner.requests == []


@pytest.mark.asyncio
async def test_replay_uses_manifest_settings_when_environment_changes(
    tmp_path, monkeypatch
):
    model = "manifest-model"
    temperature = 0.17
    response = LLMResponse(text="recorded", model=model)
    recorder = CassetteLLM(
        ScriptedLLM([response], model=model, temperature=temperature),
        cassette_dir=tmp_path,
        mode="record",
        model=model,
        temperature=temperature,
    )
    messages = [{"role": "user", "content": "same request"}]
    await recorder.complete(messages)
    monkeypatch.setenv("MODEL_NAME", "different-environment-model")
    monkeypatch.setenv("TEMPERATURE", "0.91")

    replay = CassetteLLM(cassette_dir=tmp_path, mode="replay")
    result = await replay.complete(messages)

    assert replay.model == model
    assert replay.temperature == temperature
    assert result.text == "recorded"

    explicit = CassetteLLM(
        cassette_dir=tmp_path,
        mode="replay",
        model="explicit-model",
        temperature=0.8,
    )
    assert explicit.model == "explicit-model"
    assert explicit.temperature == 0.8


@pytest.mark.asyncio
async def test_record_rejects_mismatched_manifest_settings(tmp_path):
    first = CassetteLLM(
        ScriptedLLM([LLMResponse(text="one", model="model-one")]),
        cassette_dir=tmp_path,
        mode="record",
        model="model-one",
        temperature=0.2,
    )
    await first.complete([])

    with pytest.raises(LLMError, match="manifest.*model or temperature"):
        CassetteLLM(
            ScriptedLLM([]),
            cassette_dir=tmp_path,
            mode="record",
            model="model-two",
            temperature=0.2,
        )


def test_replay_without_manifest_uses_defaults(tmp_path, monkeypatch):
    monkeypatch.setattr("llm.cassette.load_dotenv", lambda: None)
    monkeypatch.delenv("MODEL_NAME", raising=False)
    monkeypatch.delenv("TEMPERATURE", raising=False)

    replay = CassetteLLM(cassette_dir=tmp_path, mode="replay")

    assert replay.model == DEFAULT_MODEL
    assert replay.temperature == 0.3


@pytest.mark.asyncio
async def test_cassette_manifest_is_deterministic_sorted_json(tmp_path):
    async def record_in(directory):
        wrapper = CassetteLLM(
            ScriptedLLM(
                [LLMResponse(text="same", model="manifest-model")],
                model="manifest-model",
                temperature=0.25,
            ),
            cassette_dir=directory,
            mode="record",
            model="manifest-model",
            temperature=0.25,
        )
        await wrapper.complete([])
        return (directory / "manifest.json").read_bytes()

    first = await record_in(tmp_path / "first")
    second = await record_in(tmp_path / "second")

    assert first == second
    assert first == b'{"model":"manifest-model","temperature":0.25}'


def test_provider_client_disables_sdk_automatic_retries(monkeypatch):
    options: dict[str, Any] = {}

    class ProviderStub:
        def __init__(self, **kwargs: Any) -> None:
            options.update(kwargs)

    monkeypatch.setattr("llm.groq_client.load_dotenv", lambda: None)
    monkeypatch.setattr("llm.groq_client.AsyncGroq", ProviderStub)

    GroqLLMClient(api_key="test-key")

    assert options["max_retries"] == 0
