"""Azure ASR tests. No live network calls."""
from __future__ import annotations

import builtins
import json
from contextlib import asynccontextmanager

import httpx
import pytest

from app.config import Settings
from app.providers.asr_azure import AzureASR
from app.providers.factory import ProviderFactory
from app.providers.mock import MockASR
from app.protocol.errors import ErrorCode, ProviderError
from app.voice.asr_lang import AsrLangSpec

WAV = b"RIFFfake-wav"


def _success(text: str, confidence: float, *, display_text: str | None = None) -> dict:
    payload: dict = {
        "RecognitionStatus": "Success",
        "NBest": [
            {
                "Confidence": confidence,
                "Display": text,
                "Lexical": text,
            }
        ],
    }
    if display_text is not None:
        payload["DisplayText"] = display_text
    return payload


@asynccontextmanager
async def _asr(handler, **kwargs):
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    asr = AzureASR(
        api_key="test-key",
        region="eastasia",
        client=client,
        **kwargs,
    )
    try:
        yield asr
    finally:
        await client.aclose()


def _capture(body: dict | None = None, *, status: int = 200, raw: bytes | None = None):
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if raw is not None:
            return httpx.Response(status, content=raw)
        return httpx.Response(status, json=body if body is not None else {})

    return handler, seen


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("lang", "locale"),
    [("yue", "zh-HK"), ("en", "en-HK"), ("zh", "zh-CN")],
)
async def test_fixed_locale_and_transcript(lang, locale):
    handler, seen = _capture(_success("你好", 0.91, display_text="你好"))
    spec = AsrLangSpec(mode="fixed", lang=lang)
    async with _asr(handler) as asr:
        result = await asr.transcribe(WAV, spec, ["曾醫生"])

    request = seen[0]
    assert request.url.host == "eastasia.stt.speech.microsoft.com"
    assert request.url.path == "/speech/recognition/conversation/cognitiveservices/v1"
    assert request.url.params["language"] == locale
    assert request.url.params["format"] == "detailed"
    assert request.headers["Ocp-Apim-Subscription-Key"] == "test-key"
    assert request.headers["Content-Type"] == "audio/wav; codecs=audio/pcm; samplerate=16000"
    assert request.content == WAV
    assert "曾" not in str(request.url)
    assert b"\xe6\x9b\xbe" not in request.content
    assert "test-key" not in str(request.url)
    assert result.text == "你好"
    assert result.lang == lang
    assert result.confidence == pytest.approx(0.91)
    assert isinstance(result.provider_ms, int)
    assert result.provider_ms >= 0


def _fast(
    text: str,
    locale: str,
    confidence: float,
    *,
    duration: int = 1000,
    phrases: list[dict] | None = None,
) -> dict:
    if phrases is None:
        phrases = [
            {
                "text": text,
                "locale": locale,
                "confidence": confidence,
                "durationMilliseconds": duration,
            }
        ]
    return {
        "durationMilliseconds": duration,
        "combinedPhrases": [{"text": text}],
        "phrases": phrases,
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("locale", "lang"),
    [("zh-HK", "yue"), ("zh-CN", "zh"), ("en-HK", "en"), ("ja-JP", "en"), ("yue-CN", "yue")],
)
async def test_auto_identifies_locale_and_keeps_all_candidates(locale, lang):
    """Auto always submits zh-HK, zh-CN, and en-HK, including after an English turn."""
    text = "こんにちは" if locale == "ja-JP" else "你好"
    handler, seen = _capture(_fast(text, locale, 0.91))
    spec = AsrLangSpec(mode="auto", lang=None, candidates=("yue", "en", "zh"), prior="en")
    async with _asr(handler) as asr:
        result = await asr.transcribe(WAV, spec, ["曾醫生"])

    request = seen[0]
    assert request.url.host == "eastasia.api.cognitive.microsoft.com"
    assert request.url.path == "/speechtotext/transcriptions:transcribe"
    assert request.url.params["api-version"] == "2024-11-15"
    assert request.headers["Ocp-Apim-Subscription-Key"] == "test-key"
    assert "language" not in request.url.params
    body = request.content
    assert b'"zh-HK"' in body
    assert b'"zh-CN"' in body
    assert b'"en-HK"' in body
    assert WAV in body
    assert "曾" not in body.decode("utf-8", errors="replace")
    assert "test-key" not in str(request.url)
    assert result.text == text
    assert result.lang == lang
    assert result.confidence == pytest.approx(0.91)


@pytest.mark.asyncio
async def test_auto_uses_longest_phrase_locale():
    handler, _seen = _capture(
        _fast(
            "hello 我想预约",
            "zh-CN",
            0.4,
            phrases=[
                {
                    "text": "hello",
                    "locale": "en-HK",
                    "confidence": 0.99,
                    "durationMilliseconds": 200,
                },
                {
                    "text": "我想预约",
                    "locale": "zh-CN",
                    "confidence": 0.4,
                    "durationMilliseconds": 1800,
                },
            ],
        )
    )
    spec = AsrLangSpec(mode="auto", lang=None, candidates=("yue", "en", "zh"))
    async with _asr(handler) as asr:
        result = await asr.transcribe(WAV, spec, [])

    assert result.text == "hello 我想预约"
    assert result.lang == "zh"
    assert result.confidence == pytest.approx(0.4)


@pytest.mark.asyncio
async def test_auto_falls_back_when_fast_not_supported_in_region():
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if "transcriptions:transcribe" in request.url.path:
            return httpx.Response(
                400,
                json={
                    "code": "InvalidRequest",
                    "message": "Fast transcription is not supported in this region.",
                },
            )
        locale = request.url.params.get("language")
        if locale == "zh-HK":
            body = _success("你好呀", 0.92, display_text="你好呀")
        elif locale == "zh-CN":
            body = _success("嗯", 0.2, display_text="嗯")
        else:
            body = _success("hello", 0.1, display_text="hello")
        return httpx.Response(200, json=body)

    spec = AsrLangSpec(mode="auto", lang=None, candidates=("yue", "en", "zh"))
    async with _asr(handler) as asr:
        result = await asr.transcribe(WAV, spec, [])

    assert any("transcriptions:transcribe" in r.url.path for r in seen)
    short = [r for r in seen if "conversation/cognitiveservices" in r.url.path]
    assert len(short) == 3
    assert result.text == "你好呀"
    assert result.lang == "yue"
    assert result.confidence == pytest.approx(0.92)


@pytest.mark.asyncio
async def test_auto_remembers_fast_not_supported():
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if "transcriptions:transcribe" in request.url.path:
            return httpx.Response(
                400,
                json={
                    "code": "InvalidRequest",
                    "message": "Fast transcription is not supported in this region.",
                },
            )
        if request.url.params.get("language") == "zh-HK":
            return httpx.Response(200, json=_success("你好呀", 0.92, display_text="你好呀"))
        return httpx.Response(200, json=_success("嗯", 0.2, display_text="嗯"))

    spec = AsrLangSpec(mode="auto", lang=None, candidates=("yue", "en", "zh"))
    async with _asr(handler) as asr:
        first = await asr.transcribe(WAV, spec, [])
        seen.clear()
        second = await asr.transcribe(WAV, spec, [])

    assert not any("transcriptions:transcribe" in r.url.path for r in seen)
    assert sorted(r.url.params.get("language") for r in seen) == ["en-HK", "zh-CN", "zh-HK"]
    assert (second.text, second.lang, second.confidence) == (
        first.text,
        first.lang,
        first.confidence,
    )


@pytest.mark.asyncio
async def test_auto_retries_throttled_locale_instead_of_dropping_it(monkeypatch):
    from app.providers import asr_azure

    monkeypatch.setattr(asr_azure, "THROTTLE_RETRY_DELAY_S", 0)
    zh_cn_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal zh_cn_calls
        if "transcriptions:transcribe" in request.url.path:
            return httpx.Response(
                400, json={"message": "Fast transcription is not supported."}
            )
        locale = request.url.params.get("language")
        if locale == "zh-CN":
            zh_cn_calls += 1
            if zh_cn_calls == 1:
                return httpx.Response(429, json={"error": "Too many requests"})
            return httpx.Response(
                200, json=_success("我希望预约", 0.95, display_text="我希望预约。")
            )
        if locale == "zh-HK":
            return httpx.Response(
                200, json=_success("我希望預約", 0.9, display_text="我希望預約。")
            )
        return httpx.Response(200, json=_success("", 0.0, display_text=""))

    spec = AsrLangSpec(mode="auto", lang=None, candidates=("yue", "en", "zh"))
    async with _asr(handler) as asr:
        result = await asr.transcribe(WAV, spec, [])

    assert zh_cn_calls == 2
    assert (result.text, result.lang) == ("我希望预约。", "zh")


@pytest.mark.asyncio
async def test_without_injected_client_one_pooled_client_is_reused(monkeypatch):
    from app.providers import asr_azure

    handler, seen = _capture(_success("a", 1, display_text="a"))
    created: list[dict] = []
    real_client = httpx.AsyncClient

    def fake_client(**kwargs):
        created.append(kwargs)
        return real_client(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", fake_client)
    asr = AzureASR(api_key="test-key", region="eastasia")
    spec = AsrLangSpec(mode="fixed", lang="yue")
    await asr.transcribe(WAV, spec, [])
    await asr.transcribe(WAV, spec, [])
    await asr._owned_client.aclose()

    assert len(seen) == 2
    assert len(created) == 1
    assert created[0]["limits"].keepalive_expiry == asr_azure.KEEPALIVE_EXPIRY_S


@pytest.mark.asyncio
async def test_auto_without_a_locale_is_empty_english():
    handler, seen = _capture({"combinedPhrases": [{"text": "noise"}], "phrases": []})
    spec = AsrLangSpec(mode="auto", lang=None, candidates=())
    async with _asr(handler, endpoint="https://speech.example.test/custom/") as asr:
        result = await asr.transcribe(WAV, spec, [])

    assert seen[0].url.host == "eastasia.api.cognitive.microsoft.com"
    assert b'"zh-HK"' in seen[0].content
    assert result.text == ""
    assert result.lang == "en"
    assert result.confidence is None


@pytest.mark.asyncio
async def test_endpoint_overrides_regional_host():
    handler, seen = _capture(_success("hi", 1.0, display_text="hi"))
    spec = AsrLangSpec(mode="fixed", lang="zh")
    async with _asr(handler, endpoint="https://speech.example.test/custom/") as asr:
        await asr.transcribe(WAV, spec, [])

    assert seen[0].url.host == "speech.example.test"
    assert seen[0].url.path == "/custom/speech/recognition/conversation/cognitiveservices/v1"


@pytest.mark.asyncio
async def test_no_match_returns_empty_text():
    handler, _seen = _capture({"RecognitionStatus": "NoMatch"})
    spec = AsrLangSpec(mode="fixed", lang="yue")
    async with _asr(handler) as asr:
        result = await asr.transcribe(WAV, spec, [])

    assert result.text == ""
    assert result.lang == "yue"
    assert result.confidence is None


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [401, 403])
async def test_auth_errors_are_not_retryable(status):
    handler, _seen = _capture({"error": "denied"}, status=status)
    spec = AsrLangSpec(mode="fixed", lang="yue")
    async with _asr(handler) as asr:
        with pytest.raises(ProviderError) as exc_info:
            await asr.transcribe(WAV, spec, [])

    assert exc_info.value.code == ErrorCode.ASR_FAILED
    assert exc_info.value.retryable is False
    assert "不匹配" in exc_info.value.message
    assert "test-key" not in exc_info.value.message


@pytest.mark.asyncio
async def test_status_500_is_retryable():
    handler, _seen = _capture({"error": "down"}, status=500)
    spec = AsrLangSpec(mode="fixed", lang="zh")
    async with _asr(handler) as asr:
        with pytest.raises(ProviderError) as exc_info:
            await asr.transcribe(WAV, spec, [])

    assert exc_info.value.code == ErrorCode.ASR_FAILED
    assert exc_info.value.retryable is True
    assert "500" in exc_info.value.message


@pytest.mark.asyncio
async def test_timeout_is_retryable():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    spec = AsrLangSpec(mode="fixed", lang="en")
    async with _asr(handler) as asr:
        with pytest.raises(ProviderError) as exc_info:
            await asr.transcribe(WAV, spec, [])

    assert exc_info.value.code == ErrorCode.ASR_FAILED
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
    assert isinstance(factory.create_asr(), MockASR)
    assert loaded == []


def test_factory_builds_azure_asr_without_network():
    settings = Settings(
        provider_mode="real",
        asr_provider="azure",
        azure_speech_key="test-key",
        azure_speech_region="eastasia",
        azure_speech_endpoint="",
    )
    asr = ProviderFactory(settings).create_asr()
    assert isinstance(asr, AzureASR)
    assert asr.name == "azure_asr"
    assert asr.supports_auto_lang is True
    assert asr.supports_hints is False
    assert asr.region == "eastasia"


def test_factory_requires_key_and_region():
    settings = Settings(
        provider_mode="real",
        asr_provider="azure",
        azure_speech_key="",
        azure_speech_region="",
    )
    with pytest.raises(ProviderError) as exc_info:
        ProviderFactory(settings).create_asr()

    assert exc_info.value.code == ErrorCode.ASR_FAILED
    assert exc_info.value.retryable is False
    assert exc_info.value.message == "AZURE_SPEECH_KEY / AZURE_SPEECH_REGION 未配置"


@pytest.mark.asyncio
async def test_request_body_is_the_raw_wav():
    """The subscription key stays in the header. The body is the WAV bytes."""
    handler, seen = _capture(_success("a", 1, display_text="a"))
    spec = AsrLangSpec(mode="fixed", lang="zh")
    async with _asr(handler) as asr:
        await asr.transcribe(WAV, spec, [])

    assert seen[0].content == WAV
    with pytest.raises(json.JSONDecodeError):
        json.loads(seen[0].content)
