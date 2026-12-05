"""Unit tests for mock provider implementations."""
import pytest
import numpy as np

from app.providers.mock import (
    MockASR,
    MockTTS,
    ScriptedLLM,
    DemoMockLLM,
    HashEmbedder,
)
from app.providers.base import (
    AsrLangSpec,
    Message,
    TextDelta,
    ToolCallsReady,
    Usage,
    Done,
    ToolCall,
    ToolSpec,
)
from app.protocol.events import Lang


class TestMockASR:
    """Test MockASR behavior."""

    @pytest.mark.asyncio
    async def test_default_text(self):
        """Should return default text when queue is empty."""
        asr = MockASR(default_text="测试文本")
        spec = AsrLangSpec(mode="auto")
        result = await asr.transcribe(b"fake_wav", spec, [])

        assert result.text == "测试文本"
        assert result.confidence == 0.95
        assert result.provider_ms == 100

    @pytest.mark.asyncio
    async def test_queued_text(self):
        """Should return queued text in order."""
        asr = MockASR()
        asr.enqueue("第一句")
        asr.enqueue("第二句")

        spec = AsrLangSpec(mode="yue")

        result1 = await asr.transcribe(b"wav1", spec, [])
        assert result1.text == "第一句"
        assert result1.lang == "yue"

        result2 = await asr.transcribe(b"wav2", spec, ["hint1"])
        assert result2.text == "第二句"

        # Queue empty, falls back to default
        result3 = await asr.transcribe(b"wav3", spec, [])
        assert result3.text == "你好"

    @pytest.mark.asyncio
    async def test_records_specs_and_hints(self):
        """Should record all specs and hints for assertion."""
        asr = MockASR()
        spec1 = AsrLangSpec(mode="en")
        spec2 = AsrLangSpec(mode="zh")

        await asr.transcribe(b"wav1", spec1, ["doctor", "Wong"])
        await asr.transcribe(b"wav2", spec2, ["branch", "Central"])

        assert len(asr.recorded_specs) == 2
        assert asr.recorded_specs[0].mode == "en"
        assert asr.recorded_specs[1].mode == "zh"

        assert len(asr.recorded_hints) == 2
        assert asr.recorded_hints[0] == ["doctor", "Wong"]
        assert asr.recorded_hints[1] == ["branch", "Central"]

    def test_capabilities(self):
        """Should declare auto lang and hints support."""
        asr = MockASR()
        assert asr.supports_auto_lang is True
        assert asr.supports_hints is True


class TestMockTTS:
    """Test MockTTS behavior."""

    @pytest.mark.asyncio
    async def test_returns_silent_wav(self):
        """Should return valid 100ms silent WAV."""
        tts = MockTTS()
        audio = await tts.synthesize("你好", "yue", "voice_yue")

        # Should be non-empty bytes
        assert isinstance(audio, bytes)
        assert len(audio) > 0

        # Should start with WAV header
        assert audio[:4] == b"RIFF"
        assert audio[8:12] == b"WAVE"

    @pytest.mark.asyncio
    async def test_records_calls(self):
        """Should record all synthesize calls."""
        tts = MockTTS()

        await tts.synthesize("Hello", "en", "voice_en")
        await tts.synthesize("你好", "zh", "voice_zh")
        await tts.synthesize("你好", "yue", "voice_yue")

        assert len(tts.recorded_calls) == 3
        assert tts.recorded_calls[0] == ("Hello", "en", "voice_en")
        assert tts.recorded_calls[1] == ("你好", "zh", "voice_zh")
        assert tts.recorded_calls[2] == ("你好", "yue", "voice_yue")

    def test_audio_mime(self):
        """Should declare WAV mime type."""
        tts = MockTTS()
        assert tts.audio_mime == "audio/wav"


class TestScriptedLLM:
    """Test ScriptedLLM behavior."""

    @pytest.mark.asyncio
    async def test_plays_script(self):
        """Should play back scripted events in order."""
        llm = ScriptedLLM()
        llm.add_round(
            [
                TextDelta(text="Hello "),
                TextDelta(text="world"),
                Usage(prompt_tokens=10, completion_tokens=5),
                Done(finish_reason="stop"),
            ]
        )
        llm.add_round(
            [
                ToolCallsReady(
                    calls=[ToolCall(id="call_1", name="search_knowledge", arguments={})]
                ),
                Done(finish_reason="tool_calls"),
            ]
        )

        messages = [Message(role="user", content="test")]
        tools = [ToolSpec(name="search_knowledge", description="", parameters={})]

        # Round 1
        events1 = []
        async for event in llm.stream(messages, tools):
            events1.append(event)

        assert len(events1) == 4
        assert isinstance(events1[0], TextDelta)
        assert events1[0].text == "Hello "
        assert isinstance(events1[3], Done)

        # Round 2
        events2 = []
        async for event in llm.stream(messages, tools):
            events2.append(event)

        assert len(events2) == 2
        assert isinstance(events2[0], ToolCallsReady)
        assert events2[0].calls[0].name == "search_knowledge"

    @pytest.mark.asyncio
    async def test_records_tool_names(self):
        """Should record tool names from each round."""
        llm = ScriptedLLM()
        llm.add_round([TextDelta(text="ok"), Done(finish_reason="stop")])
        llm.add_round([TextDelta(text="ok"), Done(finish_reason="stop")])

        tools1 = [
            ToolSpec(name="search_knowledge", description="", parameters={}),
            ToolSpec(name="find_available_slots", description="", parameters={}),
        ]
        tools2 = [ToolSpec(name="propose_booking", description="", parameters={})]

        messages = [Message(role="user", content="test")]

        async for _ in llm.stream(messages, tools1):
            pass

        async for _ in llm.stream(messages, tools2):
            pass

        assert len(llm.recorded_tool_names) == 2
        assert llm.recorded_tool_names[0] == ["search_knowledge", "find_available_slots"]
        assert llm.recorded_tool_names[1] == ["propose_booking"]

    @pytest.mark.asyncio
    async def test_complete_json(self):
        """Should return fallback skill for router."""
        llm = ScriptedLLM()
        result = await llm.complete_json(
            [Message(role="user", content="test")], schema={}
        )

        assert isinstance(result, dict)
        assert "skill" in result


class TestDemoMockLLM:
    """Test DemoMockLLM behavior."""

    @pytest.mark.asyncio
    async def test_picks_search_tool(self):
        """Should call search_knowledge on search keywords."""
        llm = DemoMockLLM()
        messages = [Message(role="user", content="search for clinic hours")]
        tools = [
            ToolSpec(name="search_knowledge", description="", parameters={}),
            ToolSpec(name="find_available_slots", description="", parameters={}),
        ]

        events = []
        async for event in llm.stream(messages, tools):
            events.append(event)

        # Should have tool call
        tool_events = [e for e in events if isinstance(e, ToolCallsReady)]
        assert len(tool_events) == 1
        assert tool_events[0].calls[0].name == "search_knowledge"

    @pytest.mark.asyncio
    async def test_picks_slots_tool(self):
        """Should call find_available_slots on slots keywords."""
        llm = DemoMockLLM()
        messages = [Message(role="user", content="find available slots")]
        tools = [
            ToolSpec(name="search_knowledge", description="", parameters={}),
            ToolSpec(name="find_available_slots", description="", parameters={}),
        ]

        events = []
        async for event in llm.stream(messages, tools):
            events.append(event)

        tool_events = [e for e in events if isinstance(e, ToolCallsReady)]
        assert len(tool_events) == 1
        assert tool_events[0].calls[0].name == "find_available_slots"

    @pytest.mark.asyncio
    async def test_fallback_text(self):
        """Should return text when no tool matches."""
        llm = DemoMockLLM()
        messages = [Message(role="user", content="hello")]
        tools = []

        events = []
        async for event in llm.stream(messages, tools):
            events.append(event)

        text_events = [e for e in events if isinstance(e, TextDelta)]
        assert len(text_events) > 0
        combined_text = "".join(e.text for e in text_events)
        assert len(combined_text) > 0

    @pytest.mark.asyncio
    async def test_after_tool_round(self):
        """Should give generic response on the round after tool results."""
        llm = DemoMockLLM()
        messages = [
            Message(role="user", content="test"),
            Message(role="assistant", content="", tool_calls=[]),
            Message(role="tool", content="{}", tool_call_id="call_1"),
        ]

        events = []
        async for event in llm.stream(messages, []):
            events.append(event)

        text_events = [e for e in events if isinstance(e, TextDelta)]
        combined_text = "".join(e.text for e in text_events)
        assert "anything else" in combined_text.lower()

    @pytest.mark.asyncio
    async def test_stateless_per_turn(self):
        """Should answer fresh input identically on every turn.

        The old process-global round counter made the second turn of a
        session reply "Got it." regardless of input.
        """
        llm = DemoMockLLM()
        first_events = []
        async for event in llm.stream([Message(role="user", content="hello")], []):
            first_events.append(event)

        second_events = []
        async for event in llm.stream([Message(role="user", content="hello")], []):
            second_events.append(event)

        first_text = "".join(e.text for e in first_events if isinstance(e, TextDelta))
        second_text = "".join(e.text for e in second_events if isinstance(e, TextDelta))
        assert first_text == second_text
        assert "anything else" not in second_text.lower()


class TestHashEmbedder:
    """Test HashEmbedder behavior."""

    @pytest.mark.asyncio
    async def test_deterministic(self):
        """Should return same embeddings for same input."""
        embedder = HashEmbedder()

        texts = ["你好", "Hello", "測試"]
        result1 = await embedder.embed(texts)
        result2 = await embedder.embed(texts)

        np.testing.assert_array_equal(result1, result2)

    @pytest.mark.asyncio
    async def test_normalized(self):
        """Should return L2-normalized embeddings."""
        embedder = HashEmbedder()
        texts = ["你好世界", "Hello world", "Test 測試"]

        result = await embedder.embed(texts)

        for i in range(len(texts)):
            vec = result[i]
            norm = np.linalg.norm(vec)
            # Should be normalized (norm ≈ 1.0)
            assert abs(norm - 1.0) < 0.01

    @pytest.mark.asyncio
    async def test_different_texts(self):
        """Should return different embeddings for different texts."""
        embedder = HashEmbedder()
        texts = ["你好", "世界"]

        result = await embedder.embed(texts)

        # Embeddings should be different
        assert not np.array_equal(result[0], result[1])

    @pytest.mark.asyncio
    async def test_dimensions(self):
        """Should return correct dimensions."""
        embedder = HashEmbedder()
        texts = ["test1", "test2", "test3"]

        result = await embedder.embed(texts)

        assert result.shape == (3, 4096)
        assert result.dtype == np.float32

    def test_dim_attribute(self):
        """Should declare dimension."""
        embedder = HashEmbedder()
        assert embedder.dim == 4096
