"""Azure TTS tests. No live network calls."""
from __future__ import annotations

import builtins
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock

import httpx
import pytest

from app.config import Settings
from app.providers.factory import ProviderFactory
from app.providers.mock import MockTTS
from app.providers.tts_azure import OUTPUT_FORMAT, USER_AGENT, AzureTTS
from app.protocol.errors import ErrorCode, ProviderError

MP3 = b"ID3fake-mp3"


@asynccontextmanager
async def _tts(handler, **kwargs):
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    tts = AzureTTS(
        api_key="test-key",
        region="eastasia",
        voice_yue="zh-HK-HiuMaanNeural",
        voice_en="en-HK-YanNeural",
        voice_zh="zh-CN-XiaoxiaoNeural",
        client=client,
        **kwargs,
    )
    try:
        yield tts
    finally:
        await client.aclose()


def _capture(content: bytes = MP3, *, status: int = 200):
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status, content=content)

    return handler, seen


def _ssml(request: httpx.Request) -> str:
    return request.content.decode("utf-8")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("lang", "locale", "voice"),
    [
        ("yue", "zh-HK", "zh-HK-HiuMaanNeural"),
        ("en", "en-HK", "en-HK-YanNeural"),
        ("zh", "zh-CN", "zh-CN-XiaoxiaoNeural"),
    ],
)
async def test_default_voice_and_locale(lang, locale, voice):
    handler, seen = _capture()
    async with _tts(handler) as tts:
        audio = await tts.synthesize("你好", lang, "")

    request = seen[0]
    assert str(request.url) == "https://eastasia.tts.speech.microsoft.com/cognitiveservices/v1"
    assert request.headers["Ocp-Apim-Subscription-Key"] == "test-key"
    assert request.headers["Content-Type"] == "application/ssml+xml"
    assert request.headers["X-Microsoft-OutputFormat"] == OUTPUT_FORMAT
    assert request.headers["User-Agent"] == USER_AGENT
    assert "test-key" not in str(request.url)
    assert _ssml(request) == (
        f"<speak version='1.0' xml:lang='{locale}'>"
        f"<voice name='{voice}'>你好</voice>"
        f"</speak>"
    )
    assert audio == MP3
    assert tts.audio_mime == "audio/mpeg"


@pytest.mark.asyncio
async def test_caller_voice_wins_and_text_is_escaped():
    handler, seen = _capture()
    async with _tts(handler) as tts:
        await tts.synthesize("A & B <C>", "yue", "zh-HK-HiuGaaiNeural")

    assert _ssml(seen[0]) == (
        "<speak version='1.0' xml:lang='zh-HK'>"
        "<voice name='zh-HK-HiuGaaiNeural'>A &amp; B &lt;C&gt;</voice>"
        "</speak>"
    )


@pytest.mark.asyncio
async def test_timeout_argument_is_eight_seconds():
    client = AsyncMock()
    client.post = AsyncMock(return_value=httpx.Response(200, content=MP3))
    tts = AzureTTS(
        api_key="test-key",
        region="eastasia",
        voice_yue="zh-HK-HiuMaanNeural",
        voice_en="en-HK-YanNeural",
        voice_zh="zh-CN-XiaoxiaoNeural",
        client=client,
    )
    await tts.synthesize("hi", "en", "")
    assert client.post.await_args.kwargs["timeout"] == 8.0


@pytest.mark.asyncio
async def test_without_injected_client_one_pooled_client_is_reused(monkeypatch):
    from app.providers.asr_azure import KEEPALIVE_EXPIRY_S

    handler, seen = _capture()
    created: list[dict] = []
    real_client = httpx.AsyncClient

    def fake_client(**kwargs):
        created.append(kwargs)
        return real_client(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", fake_client)
    tts = AzureTTS(
        api_key="test-key",
        region="eastasia",
        voice_yue="zh-HK-HiuMaanNeural",
        voice_en="en-HK-YanNeural",
        voice_zh="zh-CN-XiaoxiaoNeural",
    )
    assert await tts.synthesize("第一句。", "yue", "") == MP3
    assert await tts.synthesize("第二句。", "yue", "") == MP3
    await tts._owned_client.aclose()

    assert len(seen) == 2
    assert len(created) == 1
    assert created[0]["limits"].keepalive_expiry == KEEPALIVE_EXPIRY_S


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [401, 403])
async def test_auth_errors_are_not_retryable(status):
    handler, _seen = _capture(b"no", status=status)
    async with _tts(handler) as tts:
        with pytest.raises(ProviderError) as exc_info:
            await tts.synthesize("hi", "en", "")

    assert exc_info.value.code == ErrorCode.TTS_FAILED
    assert exc_info.value.retryable is False
    assert "不匹配" in exc_info.value.message
    assert "test-key" not in exc_info.value.message


@pytest.mark.asyncio
async def test_status_500_is_retryable():
    handler, _seen = _capture(b"down", status=500)
    async with _tts(handler) as tts:
        with pytest.raises(ProviderError) as exc_info:
            await tts.synthesize("hi", "zh", "")

    assert exc_info.value.code == ErrorCode.TTS_FAILED
    assert exc_info.value.retryable is True
    assert "500" in exc_info.value.message


@pytest.mark.asyncio
async def test_timeout_is_retryable():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    async with _tts(handler) as tts:
        with pytest.raises(ProviderError) as exc_info:
            await tts.synthesize("hi", "yue", "")

    assert exc_info.value.code == ErrorCode.TTS_FAILED
    assert exc_info.value.retryable is True
    assert "timed out" in exc_info.value.message


def test_mock_mode_does_not_import_azure(monkeypatch):
    real_import = builtins.__import__
    loaded: list[str] = []

    def guard(name, *args, **kwargs):
        if "asr_azure" in name or "tts_azure" in name:
            loaded.append(name)
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", guard)
    settings = Settings(
        provider_mode="mock",
        asr_provider="azure",
        tts_provider="azure",
        azure_speech_key="test-key",
        azure_speech_region="eastasia",
    )
    factory = ProviderFactory(settings)
    assert isinstance(factory.create_tts(), MockTTS)
    assert loaded == []


def test_factory_builds_azure_tts_without_network():
    settings = Settings(
        provider_mode="real",
        tts_provider="azure",
        azure_speech_key="test-key",
        azure_speech_region="eastasia",
        tts_voice_yue="zh-HK-HiuMaanNeural",
        tts_voice_en="en-HK-YanNeural",
        tts_voice_zh="zh-CN-XiaoxiaoNeural",
    )
    tts = ProviderFactory(settings).create_tts()
    assert isinstance(tts, AzureTTS)
    assert tts.name == "azure_tts"
    assert tts.audio_mime == "audio/mpeg"
    assert tts.region == "eastasia"
    assert tts.voice_yue == "zh-HK-HiuMaanNeural"
    assert tts.voice_en == "en-HK-YanNeural"
    assert tts.voice_zh == "zh-CN-XiaoxiaoNeural"
    assert tts.timeout_s == 8.0


def test_factory_requires_key_and_region():
    settings = Settings(
        provider_mode="real",
        tts_provider="azure",
        azure_speech_key="test-key",
        azure_speech_region="",
    )
    with pytest.raises(ProviderError) as exc_info:
        ProviderFactory(settings).create_tts()

    assert exc_info.value.code == ErrorCode.TTS_FAILED
    assert exc_info.value.retryable is False
    assert "未配置" in exc_info.value.message
