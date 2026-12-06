"""Azure Speech ASR over REST.

Fixed language uses the short-audio endpoint on the regional STT host.
Auto language uses Fast Transcription when the region supports it; otherwise
it scores three short-audio passes (zh-HK, zh-CN, en-HK). Phrase hints are
not sent.
"""
from __future__ import annotations

import asyncio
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
# Every auto turn submits all three. Order is not a prior from the last turn.
AUTO_LOCALES: tuple[str, ...] = ("zh-HK", "zh-CN", "en-HK")
AUTO_SHORT: tuple[tuple[str, Lang], ...] = (
    ("zh-HK", "yue"),
    ("zh-CN", "zh"),
    (EN_LOCALE, "en"),
)
FAST_API_VERSION = "2024-11-15"
# Short-audio REST accepts at most 60 seconds of audio.
DEFAULT_TIMEOUT_S = 15.0
# httpx drops idle connections after 5 s, so every turn paid a fresh TLS
# handshake (measured 0.9-4.5 s to eastasia). Azure kept idle connections
# open for at least 90 s.
KEEPALIVE_EXPIRY_S = 90.0
# F0 throttles concurrent short-audio requests with 429. Dropping a throttled
# locale lets the survivor decide the language (Mandarin heard as zh-HK).
THROTTLE_RETRIES = 2
THROTTLE_RETRY_DELAY_S = 0.4
_EMPTY_STATUSES = {"NoMatch", "InitialSilenceTimeout", "BabbleTimeout"}
_NO_LANGUAGE_CODES = {"NoLanguageIdentified", "MultipleLanguagesIdentified"}


class AzureASR:
    """Transcribe one clip. Auto mode identifies yue, zh, or en per request."""

    name = "azure_asr"
    supports_auto_lang = True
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
        self._owned_client: httpx.AsyncClient | None = None
        self._owned_loop: asyncio.AbstractEventLoop | None = None
        self._fast_unsupported = False

    async def transcribe(self, wav: bytes, spec: Any, hints: list[str]) -> AsrResult:
        """Transcribe a 16 kHz mono WAV. hints are ignored and not sent."""
        del hints  # callers keep them on the trace; neither endpoint receives them
        started = time.perf_counter()
        if getattr(spec, "mode", None) == "auto":
            text, lang, confidence = await self._transcribe_auto(wav)
        else:
            text, lang, confidence = await self._transcribe_fixed(wav, spec)
        provider_ms = int((time.perf_counter() - started) * 1000)
        return AsrResult(
            text=text,
            lang=lang,
            confidence=confidence,
            provider_ms=provider_ms,
        )

    async def _transcribe_fixed(self, wav: bytes, spec: Any) -> tuple[str, Lang, float | None]:
        lang = _select_lang(spec)
        locale = LOCALES[lang]
        response = await self._post(wav, locale)

        # Fallback: if en-HK is rejected, retry with en-US
        if lang == "en" and locale == "en-HK" and response.status_code == 400:
            try:
                payload = response.json()
                if isinstance(payload, dict) and "error" in payload:
                    locale = "en-US"
                    response = await self._post(wav, locale)
            except Exception:
                pass  # Use original response if fallback fails

        _raise_for_status(response, ErrorCode.ASR_FAILED)
        text, confidence = _parse_transcript(response)
        return text, lang, confidence

    async def _transcribe_auto(self, wav: bytes) -> tuple[str, Lang, float | None]:
        """Identify one locale among zh-HK, zh-CN, and en-HK, then transcribe."""
        if self._fast_unsupported:
            return await self._transcribe_auto_short_multilocale(wav)
        response = await self._post_auto(wav)
        if _fast_transcription_unsupported(response):
            self._fast_unsupported = True
            return await self._transcribe_auto_short_multilocale(wav)
        _raise_for_status(response, ErrorCode.ASR_FAILED)
        return _parse_fast_transcript(response)

    async def _transcribe_auto_short_multilocale(
        self, wav: bytes
    ) -> tuple[str, Lang, float | None]:
        """eastasia and some regions lack Fast Transcription; pick best confidence."""
        outcomes = await asyncio.gather(
            *(self._short_locale_candidate(wav, locale, lang) for locale, lang in AUTO_SHORT)
        )
        candidates = [item for item in outcomes if item is not None]
        if not candidates:
            return "", "en", None
        text, lang, confidence = max(
            candidates,
            key=lambda item: (item[2] if item[2] is not None else 0.0, len(item[0])),
        )
        return text, lang, confidence

    async def _short_locale_candidate(
        self, wav: bytes, locale: str, lang: Lang
    ) -> tuple[str, Lang, float] | None:
        response = await self._post(wav, locale)
        for attempt in range(THROTTLE_RETRIES):
            if response.status_code != 429:
                break
            await asyncio.sleep(THROTTLE_RETRY_DELAY_S * (attempt + 1))
            response = await self._post(wav, locale)
        if lang == "en" and locale == EN_LOCALE and response.status_code == 400:
            try:
                payload = response.json()
                if isinstance(payload, dict) and "error" in payload:
                    response = await self._post(wav, "en-US")
            except Exception:
                pass
        if response.status_code >= 400:
            return None
        text, confidence = _parse_transcript(response)
        if not text.strip():
            return None
        return text, lang, confidence if confidence is not None else 0.0

    def _base_url(self) -> str:
        if self.endpoint:
            return self.endpoint.rstrip("/")
        return f"https://{self.region}.stt.speech.microsoft.com"

    def _cognitive_base_url(self) -> str:
        """Fast Transcription host. The custom STT endpoint is only for fixed mode."""
        return f"https://{self.region}.api.cognitive.microsoft.com"

    async def _post(self, wav: bytes, locale: str) -> httpx.Response:
        url = f"{self._base_url()}/speech/recognition/conversation/cognitiveservices/v1"
        headers = {
            "Ocp-Apim-Subscription-Key": self._api_key,
            "Content-Type": "audio/wav; codecs=audio/pcm; samplerate=16000",
            "Accept": "application/json",
        }
        params = {"language": locale, "format": "detailed"}
        return await self._send(url, params=params, headers=headers, content=wav)

    async def _post_auto(self, wav: bytes) -> httpx.Response:
        url = f"{self._cognitive_base_url()}/speechtotext/transcriptions:transcribe"
        headers = {
            "Ocp-Apim-Subscription-Key": self._api_key,
            "Accept": "application/json",
        }
        params = {"api-version": FAST_API_VERSION}
        definition = json.dumps({"locales": list(AUTO_LOCALES)})
        files = {"audio": ("audio.wav", wav, "audio/wav")}
        data = {"definition": definition}
        return await self._send(url, params=params, headers=headers, data=data, files=files)

    async def _send(self, url: str, **kwargs: Any) -> httpx.Response:
        kwargs["timeout"] = self.timeout_s
        try:
            return await self._http().post(url, **kwargs)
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


def _select_lang(spec: Any) -> Lang:
    mode = spec.mode
    if mode != "fixed":
        raise ProviderError(
            ErrorCode.ASR_FAILED,
            f"Unsupported ASR mode: {mode}",
            retryable=False,
        )
    lang = spec.lang
    if lang not in LOCALES:
        raise ProviderError(
            ErrorCode.ASR_FAILED,
            f"Unsupported ASR language: {lang}",
            retryable=False,
        )
    return lang


def _read_json(response: httpx.Response) -> dict:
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
    return payload


def _parse_transcript(response: httpx.Response) -> tuple[str, float | None]:
    payload = _read_json(response)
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


def _parse_fast_transcript(response: httpx.Response) -> tuple[str, Lang, float | None]:
    """Map the longest phrase locale onto yue, zh, or en.

    Locales outside those three, and clips with no identified language,
    both reply in English. An unidentified clip has no transcript.
    """
    payload = _read_json(response)
    if _is_no_language(payload):
        return "", "en", None

    phrases = payload.get("phrases") or []
    winner: dict | None = None
    winner_ms = -1
    if isinstance(phrases, list):
        for phrase in phrases:
            if not isinstance(phrase, dict):
                continue
            locale = phrase.get("locale")
            if not isinstance(locale, str) or not locale.strip():
                continue
            duration = phrase.get("durationMilliseconds")
            duration_ms = int(duration) if isinstance(duration, (int, float)) else 0
            if winner is None or duration_ms > winner_ms:
                winner = phrase
                winner_ms = duration_ms
    if winner is None:
        return "", "en", None

    text = ""
    combined = payload.get("combinedPhrases") or []
    if isinstance(combined, list) and combined and isinstance(combined[0], dict):
        raw = combined[0].get("text")
        if isinstance(raw, str):
            text = raw
    if not text:
        raw = winner.get("text")
        text = raw if isinstance(raw, str) else ""
    if not text.strip():
        return "", "en", None

    raw_confidence = winner.get("confidence")
    confidence = float(raw_confidence) if isinstance(raw_confidence, (int, float)) else None
    return text, _locale_to_lang(str(winner.get("locale"))), confidence


def _is_no_language(payload: dict) -> bool:
    status = payload.get("RecognitionStatus") or payload.get("recognitionStatus")
    if status in _NO_LANGUAGE_CODES:
        return True
    error = payload.get("error")
    if isinstance(error, dict) and error.get("code") in _NO_LANGUAGE_CODES:
        return True
    return payload.get("code") in _NO_LANGUAGE_CODES


def _fast_transcription_unsupported(response: httpx.Response) -> bool:
    if response.status_code != 400:
        return False
    try:
        payload = response.json()
    except json.JSONDecodeError:
        return False
    if not isinstance(payload, dict):
        return False
    message = str(payload.get("message", "")).lower()
    return "fast transcription is not supported" in message


def _locale_to_lang(locale: str) -> Lang:
    """zh-HK and yue-* are Cantonese. Other zh-* is Mandarin. Everything else is English."""
    normalized = locale.strip().lower().replace("_", "-")
    if normalized.startswith("zh-hk") or normalized.startswith("yue"):
        return "yue"
    if normalized.startswith("zh"):
        return "zh"
    return "en"


def _raise_for_status(response: httpx.Response, code: str) -> None:
    if response.status_code in (401, 403):
        raise ProviderError(code, "Azure Speech key/region 不匹配", retryable=False)
    if response.status_code >= 400:
        raise ProviderError(
            code,
            f"Azure Speech request failed ({response.status_code})",
            retryable=True,
        )
