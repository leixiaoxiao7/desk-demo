"""LLM round execution with streaming per §7.4.

Agent node streams TextDelta to turn.speech and collects tool calls.
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.providers.base import LLMProvider, Message, ToolSpec

logger = logging.getLogger(__name__)

# Timeouts per §7.4
FIRST_TOKEN_TIMEOUT_S = 8.0
ROUND_TIMEOUT_S = 20.0
MAX_RETRIES = 1


class LLMRoundError(Exception):
    """LLM round failed."""

    pass


async def llm_round(
    llm: "LLMProvider",
    messages: list["Message"],
    tools: list["ToolSpec"],
    speech_feed,
    trace,
    temperature: float = 0.2,
    max_tokens: int = 600,
    timings: dict[str, float] | None = None,
) -> tuple[str, list, dict]:
    """Execute one LLM round with streaming.

    Streams TextDelta to speech_feed, collects tool calls, records metrics.

    Args:
        llm: LLM provider
        messages: Message history for this round
        tools: Available tools
        speech_feed: Async callable to feed text deltas: await speech_feed(delta)
        trace: Trace object to record spans/metrics/flags
        temperature: LLM temperature
        max_tokens: Max completion tokens

    Returns:
        (assistant_text, tool_calls, usage_dict) where:
        - assistant_text: concatenated text deltas
        - tool_calls: list of ToolCall objects
        - usage_dict: {prompt_tokens, completion_tokens}

    Raises:
        LLMRoundError: on timeout or provider error
    """
    assistant_text = ""
    tool_calls = []
    usage = {}
    finish_reason = ""

    start_ms = int(time.time() * 1000)
    first_token_ms = None
    text_seen = False

    try:
        stream = llm.stream(messages, tools, temperature=temperature, max_tokens=max_tokens)

        # First event timeout
        try:
            first_event = await asyncio.wait_for(anext(stream), timeout=FIRST_TOKEN_TIMEOUT_S)
        except asyncio.TimeoutError:
            # Retry once if no text sent yet
            if not text_seen:
                logger.warning("First token timeout, retrying once")
                stream = llm.stream(messages, tools, temperature=temperature, max_tokens=max_tokens)
                try:
                    first_event = await asyncio.wait_for(anext(stream), timeout=FIRST_TOKEN_TIMEOUT_S)
                except asyncio.TimeoutError:
                    raise LLMRoundError("LLM_TIMEOUT: first token")
            else:
                raise LLMRoundError("LLM_TIMEOUT: first token")

        # Process first event
        first_token_ms = int(time.time() * 1000)
        if timings is not None and "llm_first_token" not in timings:
            timings["llm_first_token"] = time.time()
        await _process_event(first_event, speech_feed, assistant_text, tool_calls, usage, trace)
        if first_event.__class__.__name__ == "TextDelta":
            text_seen = True
            assistant_text += first_event.text

        # Remaining events with round timeout
        async def consume_stream():
            nonlocal assistant_text, finish_reason
            async for event in stream:
                await _process_event(event, speech_feed, assistant_text, tool_calls, usage, trace)
                if event.__class__.__name__ == "TextDelta":
                    assistant_text += event.text
                elif event.__class__.__name__ == "Done":
                    finish_reason = event.finish_reason

        try:
            await asyncio.wait_for(consume_stream(), timeout=ROUND_TIMEOUT_S)
        except asyncio.TimeoutError:
            raise LLMRoundError("LLM_TIMEOUT: round exceeded 20s")

    except LLMRoundError:
        raise
    except Exception as e:
        logger.exception("LLM round failed")
        raise LLMRoundError(f"LLM_ERROR: {e}")

    # Record metrics
    end_ms = int(time.time() * 1000)
    if first_token_ms:
        trace.metrics["llm_ttft_ms"] = first_token_ms - start_ms

    # Flag if text with tool calls
    if assistant_text.strip() and tool_calls:
        trace.flags.append("text_with_tool_calls")

    # Record tokens
    if usage:
        trace.tokens.update(usage)

    # Record finish reason
    if finish_reason:
        trace.spans.append({
            "name": "llm_finish",
            "start_ms": start_ms,
            "dur_ms": end_ms - start_ms,
            "ok": True,
            "attrs": {"finish_reason": finish_reason},
        })

    return assistant_text, tool_calls, usage


async def _process_event(event, speech_feed, assistant_text, tool_calls, usage, trace):
    """Process a single LLM event."""
    event_type = event.__class__.__name__

    if event_type == "TextDelta":
        await speech_feed(event.text)

    elif event_type == "ToolCallsReady":
        tool_calls.extend(event.calls)

    elif event_type == "Usage":
        usage["prompt_tokens"] = event.prompt_tokens
        usage["completion_tokens"] = event.completion_tokens

    elif event_type == "Done":
        pass  # Handled in main loop
