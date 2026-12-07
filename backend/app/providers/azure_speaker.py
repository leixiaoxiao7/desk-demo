"""Speaker embedding provider.

P3 uses a stable mock vector so the pipeline can be tested without Azure.
The real Speaker Recognition call is left as an explicit stub.
"""
from __future__ import annotations

import io
import logging
import wave

import numpy as np

logger = logging.getLogger(__name__)

_EMBEDDING_DIM = 512


def _recognition_enabled() -> bool:
    from app.config import settings

    return bool(settings.enable_speaker_recognition)


async def extract_embedding(audio_pcm16: bytes, sample_rate: int = 16000) -> np.ndarray:
    """提取 512 维 speaker embedding。

    Azure Speaker Recognition is not called yet. Both the disabled flag and
    the enabled-but-unwired path return the same mock vector so a session
    does not false-alarm. See docs/known_limits.md.
    """
    if not _recognition_enabled():
        logger.debug("[Speaker] Speaker recognition disabled, using mock")
        return _mock_embedding()

    try:
        _pcm16_to_wav(audio_pcm16, sample_rate)
        # TODO(simplified): replace with _call_azure_api once credentials
        # and the Speaker Recognition REST contract are confirmed.
        logger.warning("[Speaker] Using mock embedding (Azure API not implemented)")
        return _mock_embedding()
    except Exception as exc:
        logger.error("[Speaker] Failed to extract embedding: %s", exc)
        return _mock_embedding()


def _pcm16_to_wav(pcm16_data: bytes, sample_rate: int) -> bytes:
    """将 PCM16 数据转为 WAV 格式。"""
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(pcm16_data)
    return buffer.getvalue()


def _mock_embedding() -> np.ndarray:
    """Stable unit vector. Same session audio always looks like one speaker."""
    rng = np.random.default_rng(42)
    embedding = rng.random(_EMBEDDING_DIM)
    return embedding / np.linalg.norm(embedding)


async def _call_azure_api(wav_data: bytes) -> np.ndarray:
    """调用 Azure Speaker Recognition API。未接入。"""
    raise NotImplementedError("Azure Speaker Recognition API not implemented yet")
