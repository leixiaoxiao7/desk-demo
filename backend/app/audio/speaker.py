"""Per-session speaker consistency (L4).

Compares a 512-d embedding to the first voice in the session. A low cosine
similarity is reported; P3 does not stop the turn.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Optional

import numpy as np

logger = logging.getLogger(__name__)

EMBEDDING_DIM = 512
SPEAKER_SAMPLE_RATE = 16000
# 3 s of PCM16 mono. Streaming checks fire once the buffer reaches this.
SPEAKER_CHECK_BYTES = SPEAKER_SAMPLE_RATE * 3 * 2
# Utterance-end flush. Shorter than one second is not worth an embedding.
SPEAKER_MIN_BYTES = SPEAKER_SAMPLE_RATE * 1 * 2
SPEAKER_ACTIONS = ("log_only", "warn_user", "block")


@dataclass
class SpeakerProfile:
    """说话人档案，每会话一个。"""

    reference_embedding: Optional[np.ndarray] = None
    similarity_history: list[float] = field(default_factory=list)

    def set_reference(self, embedding: np.ndarray) -> None:
        """设置参考 embedding（首次语音）。"""
        self.reference_embedding = np.array(embedding, dtype=np.float64, copy=True)
        logger.info("[Speaker] Reference embedding set")

    def check_similarity(self, embedding: np.ndarray) -> float:
        """计算与参考 embedding 的余弦相似度。

        首次语音没有参考时返回 1.0，且不写入历史。
        """
        if self.reference_embedding is None:
            return 1.0

        ref = self.reference_embedding
        emb = np.asarray(embedding, dtype=np.float64)
        norm_ref = float(np.linalg.norm(ref))
        norm_emb = float(np.linalg.norm(emb))
        if norm_ref == 0.0 or norm_emb == 0.0:
            logger.warning("[Speaker] Zero norm detected in embedding")
            return 0.0

        cos_sim = float(np.dot(ref, emb) / (norm_ref * norm_emb))
        if not np.isfinite(cos_sim):
            logger.warning("[Speaker] Non-finite similarity")
            return 0.0

        self.similarity_history.append(cos_sim)
        logger.debug("[Speaker] Similarity: %.3f", cos_sim)
        return cos_sim

    def get_stats(self) -> dict:
        """返回相似度统计信息。"""
        if not self.similarity_history:
            return {"mean": 1.0, "min": 1.0, "max": 1.0, "count": 0}
        history = self.similarity_history
        return {
            "mean": float(np.mean(history)),
            "min": float(np.min(history)),
            "max": float(np.max(history)),
            "count": len(history),
        }

    def reset(self) -> None:
        """重置参考 embedding（用户确认身份后）。"""
        self.reference_embedding = None
        self.similarity_history = []
        logger.info("[Speaker] Profile reset")


def blocks_turn(action: str) -> bool:
    """P3 never stops the dialogue, including action=block."""
    return False


def build_mismatch_payload(
    similarity: float,
    turn_no: int | None,
    threshold: float,
    action: str,
) -> dict | None:
    """Payload for speaker_mismatch, or None when the voice still matches."""
    if action not in SPEAKER_ACTIONS:
        logger.warning("[Speaker] Unknown action %s; using log_only", action)
        action = "log_only"
    if similarity >= threshold:
        return None
    return {
        "turn_no": turn_no,
        "similarity": round(float(similarity), 3),
        "action": action,
    }


def consume_speaker_audio(
    buffer: bytearray,
    incoming: bytes | None,
    *,
    flush: bool,
) -> bytes | None:
    """Append PCM16 and return a chunk when it is time to embed.

    Streaming uses SPEAKER_CHECK_BYTES (3 s). Flush at utterance end uses
    SPEAKER_MIN_BYTES and discards a shorter tail.
    """
    if incoming:
        buffer.extend(incoming)
    threshold = SPEAKER_MIN_BYTES if flush else SPEAKER_CHECK_BYTES
    if len(buffer) < threshold:
        if flush:
            buffer.clear()
        return None
    chunk = bytes(buffer)
    buffer.clear()
    return chunk
