"""Azure Speech short-audio ASR over REST.

Uses httpx against the regional STT host. Phrase hints are not sent: the
short-audio REST API does not accept them.
"""
from __future__ import annotations

import json
import time
from typing import Any

import httpx

from app.protocol.errors import ErrorCode, ProviderError
from app.protocol.events import Lang

from .base import AsrResult

# Hong Kong English. Change to "en-US" if the Speech resource rejects en-HK.
EN_LOCALE = "en-HK"
LOCALES: dict[str, str] = {
    "yue": "zh-HK",
    "en": EN_LOCALE,
    "zh": "zh-CN",
}
# Short-audio REST accepts at most 60 seconds of audio.
DEFAULT_TIMEOUT_S = 15.0
_EMPTY_STATUSES = {"NoMatch", "InitialSilenceTimeout", "BabbleTimeout"}


class AzureASR:
    """Short-audio transcription. Auto language falls back to the first candidate."""

    name = "azure_asr"
    supports_auto_lang = False
    supports_hints = False

    def __init__(
        self,
        *,
        api_key: str,
        region: str,
        endpoint: str = "",
        client: httpx.AsyncClient | None = None,
        timeout_s: float = DEFAULT_TIMEOUT_S,
    ) -> None:
        self.region = region.strip()
        self.endpoint = endpoint.strip()
        self.timeout_s = timeout_s
        self._api_key = api_key
        self._client = client

    async def transcribe(self, wav: bytes, spec: Any, hints: list[str]) -> AsrResult:
        """Transcribe a 16 kHz mono WAV. hints are ignored and not sent."""
        del hints  # short-audio REST has no phrase list; callers keep them on the trace
        lang = _select_lang(spec)
        locale = LOCALES[lang]
        started = time.perf_counter()
        try:
            response = await self._post(wav, locale)
        except httpx.TimeoutException:
            raise ProviderError(
                ErrorCode.ASR_FAILED,
                "Azure Speech request timed out",
                retryable=True,
            ) from None
        except httpx.HTTPError:
            raise ProviderError(
                ErrorCode.ASR_FAILED,
                "Azure Speech request failed",
                retryable=True,
            ) from None

        # Fallback: if en-HK is rejected, retry with en-US
        if lang == "en" and locale == "en-HK" and response.status_code == 400:
            try:
                payload = response.json()
                if isinstance(payload, dict) and "error" in payload:
                    # Azure rejected en-HK; try en-US
                    locale = "en-US"
                    response = await self._post(wav, locale)
            except Exception:
                pass  # Use original response if fallback fails

        _raise_for_status(response, ErrorCode.ASR_FAILED)
        text, confidence = _parse_transcript(response)
        provider_ms = int((time.perf_counter() - started) * 1000)
        return AsrResult(
            text=text,
            lang=lang,
            confidence=confidence,
            provider_ms=provider_ms,
        )

    def _base_url(self) -> str:
        if self.endpoint:
            return self.endpoint.rstrip("/")
        return f"https://{self.region}.stt.speech.microsoft.com"

    async def _post(self, wav: bytes, locale: str) -> httpx.Response:
        url = f"{self._base_url()}/speech/recognition/conversation/cognitiveservices/v1"
        headers = {
            "Ocp-Apim-Subscription-Key": self._api_key,
            "Content-Type": "audio/wav; codecs=audio/pcm; samplerate=16000",
            "Accept": "application/json",
        }
        params = {"language": locale, "format": "detailed"}
        if self._client is not None:
            return await self._client.post(
                url,
                params=params,
                headers=headers,
                content=wav,
                timeout=self.timeout_s,
            )
        async with httpx.AsyncClient(timeout=self.timeout_s) as client:
            return await client.post(
                url,
                params=params,
                headers=headers,
                content=wav,
                timeout=self.timeout_s,
            )


def _select_lang(spec: Any) -> Lang:
    mode = spec.mode
    if mode == "fixed":
        lang = spec.lang
    elif mode == "auto":
        candidates = spec.candidates
        lang = candidates[0] if candidates else "yue"
    else:
        raise ProviderError(
            ErrorCode.ASR_FAILED,
            f"Unsupported ASR mode: {mode}",
            retryable=False,
        )
    if lang not in LOCALES:
        raise ProviderError(
            ErrorCode.ASR_FAILED,
            f"Unsupported ASR language: {lang}",
            retryable=False,
        )
    return lang


def _parse_transcript(response: httpx.Response) -> tuple[str, float | None]:
    try:
        payload = response.json()
    except json.JSONDecodeError:
        raise ProviderError(
            ErrorCode.ASR_FAILED,
            "Azure Speech response was not JSON",
            retryable=True,
        ) from None
    if not isinstance(payload, dict):
        raise ProviderError(
            ErrorCode.ASR_FAILED,
            "Azure Speech response was not JSON",
            retryable=True,
        )
    status = payload.get("RecognitionStatus")
    if status == "Error":
        raise ProviderError(
            ErrorCode.ASR_FAILED,
            "Azure Speech recognition failed",
            retryable=True,
        )
    if status in _EMPTY_STATUSES:
        return "", None
    nbest = payload.get("NBest") or []
    first = nbest[0] if nbest and isinstance(nbest[0], dict) else {}
    display_text = payload.get("DisplayText")
    if isinstance(display_text, str) and display_text:
        text = display_text
    else:
        display = first.get("Display") if isinstance(first, dict) else None
        text = display if isinstance(display, str) else (display_text or "")
    raw_confidence = first.get("Confidence") if isinstance(first, dict) else None
    confidence = float(raw_confidence) if raw_confidence is not None else None
    return text, confidence


def _raise_for_status(response: httpx.Response, code: str) -> None:
    if response.status_code in (401, 403):
        raise ProviderError(code, "Azure Speech key/region 不匹配", retryable=False)
    if response.status_code >= 400:
        raise ProviderError(
            code,
            f"Azure Speech request failed ({response.status_code})",
            retryable=True,
        )
