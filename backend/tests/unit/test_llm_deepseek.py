"""DeepSeek LLM provider tests. No live network calls."""
from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from types import SimpleNamespace

import httpx
import pytest
from openai import AsyncOpenAI

from app.config import Settings
from app.providers.base import Done, Message, TextDelta, ToolCall, ToolCallsReady, ToolSpec, Usage
from app.providers.factory import ProviderFactory
from app.providers.llm_deepseek import DeepSeekLLM
from app.providers.mock import DemoMockLLM, ScriptedLLM
from app.protocol.errors import ErrorCode, ProviderError


def _chunk(delta: dict, *, finish: str | None = None, usage: dict | None = None) -> dict:
    body: dict = {
        "id": "chatcmpl-test",
        "object": "chat.completion.chunk",
        "created": 1,
        "model": "deepseek-flash",
        "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
    }
    if usage is not None:
        body["usage"] = usage
    return body


def _sse(payloads: list[dict]) -> httpx.Response:
    lines = [f"data: {json.dumps(payload)}\n\n" for payload in payloads]
    lines.append("data: [DONE]\n\n")
    return httpx.Response(
        200,
        headers={"content-type": "text/event-stream"},
        text="".join(lines),
    )


def _usage() -> dict:
    return {"prompt_tokens": 11, "completion_tokens": 4, "total_tokens": 15}


@asynccontextmanager
async def _deepseek(handler, **kwargs):
    http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    api = AsyncOpenAI(
        api_key="sk-test",
        base_url="https://api.deepseek.com",
        max_retries=0,
        http_client=http_client,
    )
    llm = DeepSeekLLM(
        api_key="sk-test",
        base_url="https://api.deepseek.com",
        model="deepseek-flash",
        client=api,
        **kwargs,
    )
    try:
        yield llm
    finally:
        await http_client.aclose()


def _capture(response: httpx.Response):
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return response

    return handler, seen


async def _collect(llm: DeepSeekLLM, messages: list[Message], tools: list[ToolSpec]):
    events = []
    async for event in llm.stream(messages, tools, temperature=0.2, max_tokens=600):
        events.append(event)
    return events


def _body(request: httpx.Request) -> dict:
    return json.loads(request.content.decode())


@pytest.mark.asyncio
async def test_stream_text_request_and_deltas():
    """Text chunks become TextDelta, then Usage, then Done. Thinking stays off."""
    messages = [
        Message(role="system", content="You are the clinic desk."),
        Message(role="user", content="你好，用粤语回一句"),
    ]
    handler, seen = _capture(
        _sse(
            [
                _chunk({"role": "assistant", "content": ""}),
                _chunk({"content": "你好"}),
                _chunk({"content": "，有咩帮到你？"}),
                _chunk({}, finish="stop", usage=_usage()),
            ]
        )
    )
    async with _deepseek(handler) as llm:
        events = await _collect(llm, messages, [])

    assert len(seen) == 1
    request = seen[0]
    assert str(request.url) == "https://api.deepseek.com/chat/completions"
    assert request.headers["authorization"] == "Bearer sk-test"
    body = _body(request)
    assert "sk-test" not in json.dumps({k: v for k, v in body.items() if k != "messages"})
    assert body["model"] == "deepseek-flash"
    assert body["stream"] is True
    assert body["temperature"] == 0.2
    assert body["max_tokens"] == 600
    assert body["stream_options"] == {"include_usage": True}
    assert body["thinking"] == {"type": "disabled"}
    assert "tools" not in body
    assert body["messages"] == [
        {"role": "system", "content": "You are the clinic desk."},
        {"role": "user", "content": "你好，用粤语回一句"},
    ]
    assert [event.text for event in events if isinstance(event, TextDelta)] == [
        "你好",
        "，有咩帮到你？",
    ]
    assert isinstance(events[-2], Usage)
    assert events[-2].prompt_tokens == 11
    assert events[-2].completion_tokens == 4
    assert isinstance(events[-1], Done)
    assert events[-1].finish_reason == "stop"


@pytest.mark.asyncio
async def test_stream_aggregates_split_tool_arguments():
    """Argument fragments are joined by index and emitted once as ToolCallsReady."""
    parameters = {
        "type": "object",
        "properties": {"query": {"type": "string"}},
        "required": ["query"],
    }
    tools = [
        ToolSpec(name="search_knowledge", description="Search the clinic KB", parameters=parameters),
        ToolSpec(
            name="find_available_slots",
            description="Find open slots",
            parameters={"type": "object", "properties": {"branch": {"type": "string"}}},
        ),
    ]
    messages = [
        Message(role="user", content="帮我查诊症时间"),
        Message(
            role="assistant",
            content="",
            tool_calls=[
                ToolCall(
                    id="call_prev",
                    name="search_knowledge",
                    arguments={"query": "时间"},
                )
            ],
        ),
        Message(
            role="tool",
            content="周一至周六",
            tool_call_id="call_prev",
            name="search_knowledge",
        ),
    ]
    part_a = '{"qu'
    part_b = 'ery": "clinic"}'
    assert part_a + part_b == '{"query": "clinic"}'
    handler, seen = _capture(
        _sse(
            [
                _chunk(
                    {
                        "tool_calls": [
                            {
                                "index": 0,
                                "id": "call_1",
                                "type": "function",
                                "function": {
                                    "name": "search_knowledge",
                                    "arguments": part_a,
                                },
                            }
                        ]
                    }
                ),
                _chunk(
                    {
                        "tool_calls": [
                            {
                                "index": 1,
                                "id": "call_2",
                                "type": "function",
                                "function": {
                                    "name": "find_available_slots",
                                    "arguments": '{"branch": "central"}',
                                },
                            }
                        ]
                    }
                ),
                _chunk(
                    {
                        "tool_calls": [
                            {"index": 0, "function": {"arguments": part_b}}
                        ]
                    }
                ),
                _chunk({}, finish="tool_calls", usage=_usage()),
            ]
        )
    )
    async with _deepseek(handler) as llm:
        events = await _collect(llm, messages, tools)

    body = _body(seen[0])
    assert body["tools"] == [
        {
            "type": "function",
            "function": {
                "name": "search_knowledge",
                "description": "Search the clinic KB",
                "parameters": parameters,
            },
        },
        {
            "type": "function",
            "function": {
                "name": "find_available_slots",
                "description": "Find open slots",
                "parameters": {"type": "object", "properties": {"branch": {"type": "string"}}},
            },
        },
    ]
    assert body["messages"][1]["tool_calls"] == [
        {
            "id": "call_prev",
            "type": "function",
            "function": {"name": "search_knowledge", "arguments": '{"query": "时间"}'},
        }
    ]
    assert body["messages"][2] == {
        "role": "tool",
        "content": "周一至周六",
        "tool_call_id": "call_prev",
        "name": "search_knowledge",
    }
    assert body["thinking"] == {"type": "disabled"}
    tool_events = [event for event in events if isinstance(event, ToolCallsReady)]
    assert len(tool_events) == 1
    assert [type(event) for event in events] == [ToolCallsReady, Usage, Done]
    assert events[-1].finish_reason == "tool_calls"
    calls = tool_events[0].calls
    assert [(call.id, call.name, call.arguments, call.raw_arguments) for call in calls] == [
        ("call_1", "search_knowledge", {"query": "clinic"}, None),
        ("call_2", "find_available_slots", {"branch": "central"}, None),
    ]


@pytest.mark.asyncio
async def test_invalid_tool_arguments_keep_raw_text():
    handler, _seen = _capture(
        _sse(
            [
                _chunk(
                    {
                        "tool_calls": [
                            {
                                "index": 0,
                                "id": "call_bad",
                                "type": "function",
                                "function": {"name": "search_knowledge", "arguments": "{bad"},
                            }
                        ]
                    }
                ),
                _chunk({}, finish="tool_calls", usage=_usage()),
            ]
        )
    )
    async with _deepseek(handler) as llm:
        events = await _collect(
            llm,
            [Message(role="user", content="hi")],
            [ToolSpec(name="search_knowledge", description="d", parameters={})],
        )

    call = next(event for event in events if isinstance(event, ToolCallsReady)).calls[0]
    assert call.arguments == {}
    assert call.raw_arguments == "{bad"


@pytest.mark.asyncio
async def test_status_500_is_retryable_and_not_retried():
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(500, json={"error": {"message": "down"}})

    async with _deepseek(handler) as llm:
        with pytest.raises(ProviderError) as exc_info:
            await _collect(llm, [Message(role="user", content="hi")], [])

    assert calls["n"] == 1
    assert exc_info.value.code == ErrorCode.LLM_FAILED
    assert exc_info.value.retryable is True
    assert "500" in exc_info.value.message


@pytest.mark.asyncio
async def test_status_400_is_not_retryable():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": {"message": "bad request"}})

    async with _deepseek(handler) as llm:
        with pytest.raises(ProviderError) as exc_info:
            await _collect(llm, [Message(role="user", content="hi")], [])

    assert exc_info.value.code == ErrorCode.LLM_FAILED
    assert exc_info.value.retryable is False


@pytest.mark.asyncio
async def test_read_timeout_is_retryable():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    async with _deepseek(handler) as llm:
        with pytest.raises(ProviderError) as exc_info:
            await _collect(llm, [Message(role="user", content="hi")], [])

    assert exc_info.value.code == ErrorCode.LLM_FAILED
    assert exc_info.value.retryable is True
    assert "timed out" in exc_info.value.message


@pytest.mark.asyncio
async def test_first_token_deadline_is_retryable():
    async def hang(**kwargs):
        await asyncio.sleep(1)
        raise AssertionError("first token deadline did not fire")

    async with _deepseek(lambda request: httpx.Response(500), first_token_timeout_s=0.05, total_timeout_s=5) as llm:
        llm._client.chat.completions.create = hang
        with pytest.raises(ProviderError) as exc_info:
            await _collect(llm, [Message(role="user", content="hi")], [])

    assert exc_info.value.retryable is True
    assert exc_info.value.code == ErrorCode.LLM_FAILED


@pytest.mark.asyncio
async def test_overall_deadline_is_retryable_after_first_chunk():
    class _Slow:
        def __init__(self):
            self.n = 0

        def __aiter__(self):
            return self

        async def __anext__(self):
            self.n += 1
            if self.n == 1:
                return SimpleNamespace(
                    choices=[
                        SimpleNamespace(
                            delta=SimpleNamespace(content="你", tool_calls=None),
                            finish_reason=None,
                        )
                    ],
                    usage=None,
                )
            await asyncio.sleep(1)
            return SimpleNamespace(choices=[], usage=None)

        async def close(self):
            return None

    async def create(**kwargs):
        return _Slow()

    async with _deepseek(
        lambda request: httpx.Response(500),
        first_token_timeout_s=5,
        total_timeout_s=0.2,
    ) as llm:
        llm._client.chat.completions.create = create
        events = []
        with pytest.raises(ProviderError) as exc_info:
            async for event in llm.stream([Message(role="user", content="hi")], []):
                events.append(event)

    assert isinstance(events[0], TextDelta)
    assert events[0].text == "你"
    assert exc_info.value.retryable is True
    assert exc_info.value.code == ErrorCode.LLM_FAILED


@pytest.mark.asyncio
async def test_complete_json_request_and_parse():
    schema = {
        "type": "object",
        "properties": {"skill": {"type": "string"}},
        "required": ["skill"],
    }
    handler, seen = _capture(
        httpx.Response(
            200,
            json={
                "id": "1",
                "object": "chat.completion",
                "created": 1,
                "model": "deepseek-flash",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": '{"skill": "clinic_faq"}'},
                        "finish_reason": "stop",
                    }
                ],
                "usage": _usage(),
            },
        )
    )
    async with _deepseek(handler) as llm:
        result = await llm.complete_json(
            [Message(role="user", content="预约")],
            schema,
            max_tokens=80,
        )

    body = _body(seen[0])
    assert str(seen[0].url) == "https://api.deepseek.com/chat/completions"
    assert body["model"] == "deepseek-flash"
    assert body["stream"] is False
    assert body["max_tokens"] == 80
    assert body["response_format"] == {"type": "json_object"}
    assert body["thinking"] == {"type": "disabled"}
    assert "tools" not in body
    instruction = body["messages"][-1]
    assert instruction["role"] == "system"
    assert "JSON" in instruction["content"]
    assert '"skill"' in instruction["content"]
    assert result == {"skill": "clinic_faq"}


@pytest.mark.asyncio
async def test_complete_json_rejects_non_object():
    handler, _seen = _capture(
        httpx.Response(
            200,
            json={
                "id": "1",
                "object": "chat.completion",
                "created": 1,
                "model": "deepseek-flash",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "not json"},
                        "finish_reason": "stop",
                    }
                ],
            },
        )
    )
    async with _deepseek(handler) as llm:
        with pytest.raises(ProviderError) as exc_info:
            await llm.complete_json([Message(role="user", content="hi")], {"type": "object"})

    assert exc_info.value.code == ErrorCode.LLM_FAILED
    assert exc_info.value.retryable is False


@pytest.mark.asyncio
async def test_complete_json_500_is_retryable():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(502, json={"error": {"message": "bad gateway"}})

    async with _deepseek(handler) as llm:
        with pytest.raises(ProviderError) as exc_info:
            await llm.complete_json([Message(role="user", content="hi")], {"type": "object"})

    assert exc_info.value.code == ErrorCode.LLM_FAILED
    assert exc_info.value.retryable is True


def test_mock_mode_does_not_construct_deepseek():
    settings = Settings(
        provider_mode="mock",
        llm_provider="deepseek",
        deepseek_api_key="sk-test",
    )
    factory = ProviderFactory(settings)
    assert isinstance(factory.create_llm(), ScriptedLLM)
    assert isinstance(factory.create_llm(for_demo=True), DemoMockLLM)


def test_constructor_sets_deepseek_base_url():
    llm = DeepSeekLLM(
        api_key="sk-test",
        base_url="https://api.deepseek.com/",
        model="deepseek-flash",
    )
    try:
        assert str(llm._client.base_url).rstrip("/") == "https://api.deepseek.com"
        assert llm._client.max_retries == 0
    finally:
        asyncio.run(llm._client.close())
