"""DeepSeek chat provider.

Uses the OpenAI SDK against https://api.deepseek.com. Thinking mode is
disabled: the realtime path needs the first token quickly, and tool_choice
restrictions are unsupported while thinking is on.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import time
from typing import Any, AsyncIterator

import httpx
from openai import APIConnectionError, APIStatusError, APITimeoutError, AsyncOpenAI, Timeout

from app.protocol.errors import ErrorCode, ProviderError

from .base import (
    Done,
    LLMEvent,
    Message,
    TextDelta,
    ToolCall,
    ToolCallsReady,
    ToolSpec,
    Usage,
)

_STREAM_END = object()


class _ToolAcc:
    """One streamed tool call, keyed by the provider's index."""

    __slots__ = ("id", "name", "arguments")

    def __init__(self) -> None:
        self.id = ""
        self.name = ""
        self.arguments = ""


class DeepSeekLLM:
    """LLMProvider backed by deepseek-flash (or DEEPSEEK_MODEL)."""

    name = "deepseek"

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str,
        model: str,
        client: AsyncOpenAI | None = None,
        first_token_timeout_s: float = 30.0,
        total_timeout_s: float = 120.0,
    ) -> None:
        self.model = model
        self.first_token_timeout_s = first_token_timeout_s
        self.total_timeout_s = total_timeout_s
        self._base_url = base_url.rstrip("/")
        if client is not None:
            self._client = client
            return
        if not api_key:
            raise ProviderError(
                ErrorCode.LLM_FAILED,
                "DEEPSEEK_API_KEY is not set",
                retryable=False,
            )
        self._client = AsyncOpenAI(
            api_key=api_key,
            base_url=self._base_url,
            max_retries=0,
            timeout=self._http_timeout(),
        )

    def _http_timeout(self) -> Timeout:
        total = self.total_timeout_s
        connect = min(self.first_token_timeout_s, total)
        return Timeout(total, connect=connect)

    async def stream(
        self,
        messages: list[Message],
        tools: list[ToolSpec],
        *,
        temperature: float = 0.2,
        max_tokens: int = 600,
    ) -> AsyncIterator[LLMEvent]:
        """Stream text and tool calls. ToolCallsReady is emitted once arguments are complete."""
        kwargs = self._request_kwargs(
            messages,
            tools,
            temperature=temperature,
            max_tokens=max_tokens,
            stream=True,
        )
        stream: Any = None
        start = time.monotonic()
        first_deadline = start + self.first_token_timeout_s
        total_deadline = start + self.total_timeout_s
        acc: dict[int, _ToolAcc] = {}
        usage: Usage | None = None
        finish_reason: str | None = None
        try:
            stream = await asyncio.wait_for(
                self._client.chat.completions.create(**kwargs),
                timeout=_remaining(first_deadline),
            )
            saw_chunk = False
            iterator = stream.__aiter__()
            while True:
                deadline = total_deadline if saw_chunk else first_deadline
                item = await asyncio.wait_for(
                    _anext(iterator),
                    timeout=_remaining(deadline),
                )
                if item is _STREAM_END:
                    break
                saw_chunk = True
                text, chunk_usage, reason = _consume_chunk(item, acc)
                if text:
                    yield TextDelta(text=text)
                if chunk_usage is not None:
                    usage = chunk_usage
                if reason:
                    finish_reason = reason
            if acc:
                yield ToolCallsReady(calls=_tool_calls(acc))
            elif finish_reason == "tool_calls":
                raise ProviderError(
                    ErrorCode.LLM_FAILED,
                    "LLM tool call stream was empty",
                    retryable=True,
                )
            if usage is not None:
                yield usage
            yield Done(finish_reason=finish_reason or "stop")
        except ProviderError:
            raise
        except Exception as exc:
            raise _map_llm_error(exc) from exc
        finally:
            if stream is not None:
                close = getattr(stream, "close", None)
                if close is not None:
                    with contextlib.suppress(Exception):
                        await close()

    async def complete_json(
        self,
        messages: list[Message],
        schema: dict,
        *,
        max_tokens: int = 100,
    ) -> dict:
        """Non-streaming JSON object for the router fallback."""
        api_messages = [_message_payload(message) for message in messages]
        api_messages.append(
            {
                "role": "system",
                "content": (
                    "Reply with a single JSON object and no other text. "
                    "The object must match this JSON schema:\n"
                    + json.dumps(schema, ensure_ascii=False)
                ),
            }
        )
        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": api_messages,
            "max_tokens": max_tokens,
            "temperature": 0,
            "stream": False,
            "response_format": {"type": "json_object"},
            "extra_body": {"thinking": {"type": "disabled"}},
            "timeout": self._http_timeout(),
        }
        try:
            response = await asyncio.wait_for(
                self._client.chat.completions.create(**kwargs),
                timeout=_remaining(time.monotonic() + self.total_timeout_s),
            )
        except ProviderError:
            raise
        except Exception as exc:
            raise _map_llm_error(exc) from exc
        return _parse_json_content(response)

    def _request_kwargs(
        self,
        messages: list[Message],
        tools: list[ToolSpec],
        *,
        temperature: float,
        max_tokens: int,
        stream: bool,
    ) -> dict[str, Any]:
        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": [_message_payload(message) for message in messages],
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": stream,
            "extra_body": {"thinking": {"type": "disabled"}},
            "timeout": self._http_timeout(),
        }
        if stream:
            kwargs["stream_options"] = {"include_usage": True}
        if tools:
            kwargs["tools"] = [_tool_payload(tool) for tool in tools]
        return kwargs


def _remaining(deadline: float) -> float:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError
    return remaining


async def _anext(iterator: AsyncIterator[Any]) -> Any:
    try:
        return await iterator.__anext__()
    except StopAsyncIteration:
        return _STREAM_END


def _message_payload(message: Message) -> dict[str, Any]:
    payload: dict[str, Any] = {"role": message.role, "content": message.content}
    if message.role == "assistant" and message.tool_calls:
        payload["tool_calls"] = [
            {
                "id": call.id,
                "type": "function",
                "function": {
                    "name": call.name,
                    "arguments": (
                        call.raw_arguments
                        if call.raw_arguments is not None
                        else json.dumps(call.arguments, ensure_ascii=False)
                    ),
                },
            }
            for call in message.tool_calls
        ]
    if message.role == "tool":
        payload["tool_call_id"] = message.tool_call_id or ""
        if message.name:
            payload["name"] = message.name
    return payload


def _tool_payload(tool: ToolSpec) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": tool.name,
            "description": tool.description,
            "parameters": tool.parameters,
        },
    }


def _consume_chunk(
    chunk: Any, acc: dict[int, _ToolAcc]
) -> tuple[str, Usage | None, str | None]:
    text = ""
    choices = getattr(chunk, "choices", None) or []
    finish_reason = None
    if choices:
        choice = choices[0]
        delta = choice.delta
        content = getattr(delta, "content", None)
        if content:
            text = content
        for tool_call in getattr(delta, "tool_calls", None) or []:
            _absorb_tool_call(acc, tool_call)
        finish_reason = getattr(choice, "finish_reason", None)
    return text, _usage_from(chunk), finish_reason


def _absorb_tool_call(acc: dict[int, _ToolAcc], tool_call: Any) -> None:
    index = getattr(tool_call, "index", None)
    if index is None:
        index = 0
    slot = acc.setdefault(index, _ToolAcc())
    call_id = getattr(tool_call, "id", None)
    if call_id:
        slot.id = call_id
    function = getattr(tool_call, "function", None)
    if function is None:
        return
    name = getattr(function, "name", None)
    if name:
        slot.name += name
    arguments = getattr(function, "arguments", None)
    if not arguments:
        return
    if isinstance(arguments, str):
        slot.arguments += arguments
    else:
        slot.arguments += json.dumps(arguments, ensure_ascii=False)


def _tool_calls(acc: dict[int, _ToolAcc]) -> list[ToolCall]:
    calls: list[ToolCall] = []
    for index in sorted(acc):
        slot = acc[index]
        arguments, raw_arguments = _parse_arguments(slot.arguments)
        calls.append(
            ToolCall(
                id=slot.id or f"call_{index}",
                name=slot.name,
                arguments=arguments,
                raw_arguments=raw_arguments,
            )
        )
    return calls


def _parse_arguments(raw: str) -> tuple[dict[str, Any], str | None]:
    if not raw:
        return {}, None
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        return {}, raw
    if isinstance(value, dict):
        return value, None
    return {}, raw


def _usage_from(chunk: Any) -> Usage | None:
    raw = getattr(chunk, "usage", None)
    if raw is None:
        return None
    return Usage(
        prompt_tokens=int(getattr(raw, "prompt_tokens", 0) or 0),
        completion_tokens=int(getattr(raw, "completion_tokens", 0) or 0),
    )


def _parse_json_content(response: Any) -> dict[str, Any]:
    choices = getattr(response, "choices", None) or []
    if not choices:
        raise ProviderError(
            ErrorCode.LLM_FAILED,
            "LLM JSON response was empty",
            retryable=False,
        )
    content = getattr(choices[0].message, "content", None) or ""
    try:
        value = json.loads(content)
    except json.JSONDecodeError as exc:
        raise ProviderError(
            ErrorCode.LLM_FAILED,
            "LLM JSON response was not an object",
            retryable=False,
        ) from exc
    if not isinstance(value, dict):
        raise ProviderError(
            ErrorCode.LLM_FAILED,
            "LLM JSON response was not an object",
            retryable=False,
        )
    return value


def _map_llm_error(exc: Exception) -> ProviderError:
    if isinstance(exc, ProviderError):
        return exc
    if isinstance(exc, (TimeoutError, APITimeoutError, httpx.TimeoutException)):
        return ProviderError(
            ErrorCode.LLM_FAILED,
            "LLM request timed out",
            retryable=True,
        )
    if isinstance(exc, APIStatusError):
        return ProviderError(
            ErrorCode.LLM_FAILED,
            f"LLM request failed ({exc.status_code})",
            retryable=exc.status_code >= 500,
        )
    if isinstance(exc, APIConnectionError):
        return ProviderError(
            ErrorCode.LLM_FAILED,
            "LLM connection failed",
            retryable=True,
        )
    return ProviderError(ErrorCode.LLM_FAILED, "LLM request failed", retryable=False)
