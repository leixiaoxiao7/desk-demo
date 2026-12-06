"""Azure Speech TTS over REST.

One request per sentence, authenticated with the subscription key. The TTS
REST reference requires a User-Agent header, so every call sends one.
"""
from __future__ import annotations

import asyncio
from xml.sax.saxutils import escape

import httpx

from app.protocol.errors import ErrorCode, ProviderError
from app.protocol.events import Lang

from .asr_azure import KEEPALIVE_EXPIRY_S

# Hong Kong English. Change to "en-US" if the Speech resource rejects en-HK.
EN_LOCALE = "en-HK"
LOCALES: dict[str, str] = {
    "yue": "zh-HK",
    "en": EN_LOCALE,
    "zh": "zh-CN",
}
DEFAULT_TIMEOUT_S = 8.0
USER_AGENT = "voice-desk"
OUTPUT_FORMAT = "audio-24khz-48kbitrate-mono-mp3"


class AzureTTS:
    """Synthesize one sentence to mono MP3."""

    name = "azure_tts"
    audio_mime = "audio/mpeg"

    def __init__(
        self,
        *,
        api_key: str,
        region: str,
        voice_yue: str,
        voice_en: str,
        voice_zh: str,
        client: httpx.AsyncClient | None = None,
        timeout_s: float = DEFAULT_TIMEOUT_S,
    ) -> None:
        self.region = region.strip()
        self.voice_yue = voice_yue
        self.voice_en = voice_en
        self.voice_zh = voice_zh
        self.timeout_s = timeout_s
        self._api_key = api_key
        self._client = client
        self._owned_client: httpx.AsyncClient | None = None
        self._owned_loop: asyncio.AbstractEventLoop | None = None
        self._voices: dict[str, str] = {
            "yue": voice_yue,
            "en": voice_en,
            "zh": voice_zh,
        }

    async def synthesize(self, text: str, lang: Lang, voice: str) -> bytes:
        """Return MP3 bytes. Empty voice selects the language default."""
        if lang not in LOCALES:
            raise ProviderError(
                ErrorCode.TTS_FAILED,
                f"Unsupported TTS language: {lang}",
                retryable=False,
            )
        chosen = voice.strip() if voice else ""
        if not chosen:
            chosen = self._voices[lang]
        ssml = _ssml(text, LOCALES[lang], chosen)
        try:
            response = await self._post(ssml)
        except httpx.TimeoutException:
            raise ProviderError(
                ErrorCode.TTS_FAILED,
                "Azure Speech request timed out",
                retryable=True,
            ) from None
        except httpx.HTTPError:
            raise ProviderError(
                ErrorCode.TTS_FAILED,
                "Azure Speech request failed",
                retryable=True,
            ) from None
        if response.status_code in (401, 403):
            raise ProviderError(
                ErrorCode.TTS_FAILED,
                "Azure Speech key/region 不匹配",
                retryable=False,
            )
        if response.status_code != 200:
            raise ProviderError(
                ErrorCode.TTS_FAILED,
                f"Azure Speech request failed ({response.status_code})",
                retryable=True,
            )
        return response.content

    async def _post(self, ssml: str) -> httpx.Response:
        url = f"https://{self.region}.tts.speech.microsoft.com/cognitiveservices/v1"
        headers = {
            "Ocp-Apim-Subscription-Key": self._api_key,
            "Content-Type": "application/ssml+xml",
            "X-Microsoft-OutputFormat": OUTPUT_FORMAT,
            "User-Agent": USER_AGENT,
        }
        body = ssml.encode("utf-8")
        return await self._http().post(
            url,
            headers=headers,
            content=body,
            timeout=self.timeout_s,
        )

    def _http(self) -> httpx.AsyncClient:
        """Injected client, else one pooled client per event loop."""
        if self._client is not None:
            return self._client
        loop = asyncio.get_running_loop()
        if self._owned_client is None or self._owned_loop is not loop:
            self._owned_client = httpx.AsyncClient(
                timeout=self.timeout_s,
                limits=httpx.Limits(keepalive_expiry=KEEPALIVE_EXPIRY_S),
            )
            self._owned_loop = loop
        return self._owned_client


def _ssml(text: str, locale: str, voice: str) -> str:
    safe = escape(text)
    return (
        f"<speak version='1.0' xml:lang='{locale}'>"
        f"<voice name='{voice}'>{safe}</voice>"
        f"</speak>"
    )
